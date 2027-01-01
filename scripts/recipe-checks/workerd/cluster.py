"""Run a synthetic workerd cluster against a disposable, loopback-only Moto service."""
from contextlib import ExitStack, closing
from http.client import HTTPConnection
from hashlib import sha256
import json
import logging
import os
from pathlib import Path
import secrets
import socket
from subprocess import Popen
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, sleep
import sys

import boto3
import moto
from botocore.exceptions import ClientError
from moto.server import create_backend_app
from werkzeug.serving import make_server

HOST = '127.0.0.1'
BUCKET = 'fixture-bucket'
BASE = Path(__file__).resolve().parent


def request(port, path, method='GET'):
    with closing(HTTPConnection(HOST, port, timeout=3)) as conn:
        conn.request(method, path, body=b'')
        response = conn.getresponse()
        data = response.read()
        if response.status != 200:
            raise RuntimeError(f'{path} HTTP {response.status}')
        return data


def stop(proc):
    if proc.poll() is None:
        proc.kill()
    proc.wait(timeout=5)


def run(binary, tmp, stack):
    logging.getLogger('werkzeug').setLevel(logging.ERROR)
    app = create_backend_app('s3')
    state = {'requests': 0, 'unavailable':set(), 'rejected':[0,0,0]}

    def storage(index, env, start_response):
        state['requests'] += 1
        if index in state['unavailable']:
            state['rejected'][index] += 1
            start_response('503 Service Unavailable', [('Content-Type','application/xml')])
            return [b'<Error><Code>ServiceUnavailable</Code></Error>']
        return app(env, start_response)

    def endpoint(index):
        server = make_server(HOST, 0, lambda environ, respond: storage(index, environ, respond))
        stack.callback(server.server_close)
        Thread(target=server.serve_forever, daemon=True).start()
        stack.callback(server.shutdown)
        return f'http://{HOST}:{server.server_port}'

    # One shared store. Separate listeners let us fail only one node's path to it.
    endpoints = [endpoint(i) for i in range(3)] if '--owner-outage' in sys.argv else [endpoint(0)] * 3
    s3 = boto3.client('s3', region_name='us-east-1', endpoint_url=endpoints[0],
                      aws_access_key_id='example', aws_secret_access_key='example')
    stack.callback(s3.close)
    s3.create_bucket(Bucket=BUCKET)
    first = s3.put_object(Bucket=BUCKET, Key='probe', Body=b'first')
    s3.put_object(Bucket=BUCKET, Key='probe', Body=b'second', IfMatch=first['ETag'])
    try:
        s3.put_object(Bucket=BUCKET, Key='probe', Body=b'third', IfMatch=first['ETag'])
    except ClientError as error:
        if error.response['ResponseMetadata']['HTTPStatusCode'] != 412:
            raise
    else:
        raise RuntimeError('Storage allowed a stale conditional write')
    env = {k:v for k,v in os.environ.items() if k.upper() in
           ('PATH', 'SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP', 'SYSTEMDRIVE', 'LANG')}
    env.update(AWS_REGION='us-east-1', AWS_ACCESS_KEY_ID='example',
               AWS_SECRET_ACCESS_KEY='example',
               AWS_VIRTUAL_HOSTED_STYLE_REQUEST='false', AWS_EC2_METADATA_DISABLED='true',
               WORKERD_CLUSTER_KEY=secrets.token_hex(32),
               WORKERD_CLUSTER_BUCKET=f's3://{BUCKET}/demo')
    with ExitStack() as ports:
        addresses = [ports.enter_context(socket.socket()) for _ in range(6)]
        for sock in addresses:
            sock.bind((HOST,0))
        http, cluster = [[s.getsockname()[1] for s in group]
                         for group in (addresses[:3],addresses[3:])]

    namespace = 'demo'
    config = json.loads((BASE / 'wrangler.jsonc').read_text(encoding='utf-8'))
    def start(index):
        # Label the process executing the DO method independently from HTTP ingress.
        folder = tmp / namespace / str(index)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / 'journal.js').write_bytes((BASE / 'journal.js').read_bytes())
        (folder / 'wrangler.jsonc').write_text(json.dumps(config | {
            'vars': {'LAB_NODE': str(index)}
        }), encoding='utf-8')
        cmd = [binary, 'serve', '--experimental', 'wrangler.jsonc',
               '--socket-addr', f'http={HOST}:{http[index]}',
               '--cluster-addr', f'{HOST}:{cluster[index]}',
               '--data-dir', str(folder / 'data')]
        proc = Popen(cmd, cwd=folder, env=env | {'AWS_ENDPOINT_URL_S3': endpoints[index]})
        stack.callback(stop, proc)
        deadline = monotonic() + 12
        while monotonic() < deadline and proc.poll() is None:
            try:
                request(cluster[index], '/ready')
                return proc
            except (OSError, RuntimeError):
                sleep(.15)
        raise RuntimeError(f'Node {index} did not become ready')

    nodes = [start(i) for i in range(3)]
    def write(i, key):
        return json.loads(request(http[i], '/event/'+key, 'POST'))

    def receipts(i):
        return json.loads(request(http[i], '/receipts'))

    def executor(indices):
        labels = {json.loads(request(http[i], '/executor')) for i in indices}
        if len(labels) != 1 or next(iter(labels)) not in {str(i) for i in indices}:
            raise RuntimeError('No single observed executor')
        return int(labels.pop())

    # The first client deliberately ignores the receipt and repeats the same key.
    write(0, 'first')
    assert write(1, 'first') == 1
    assert write(2, 'second') == 2
    expected = [{'seq':1,'event':'first'}, {'seq':2,'event':'second'}]
    for i in range(3):
        assert receipts(i) == expected
    owner = executor(range(3))
    peers = [i for i in range(3) if i != owner]
    stop(nodes[owner])
    started = monotonic()
    while True:
        try:
            if write(peers[0],'first') != 1 or receipts(peers[0]) != expected:
                raise AssertionError('history mismatch')
            successor = executor(peers)
            break
        except (OSError, RuntimeError):
            if monotonic()-started > 35:
                raise
            sleep(.4)
    recovery = monotonic()-started
    nodes[owner] = start(owner)
    assert receipts(owner) == expected
    assert write(2,'third') == 3
    expected.append({'seq':3,'event':'third'})
    samples = []
    for i in range(30):
        start_time = monotonic()
        assert receipts(i % 3) == expected
        samples.append((monotonic()-start_time)*1000)
    outage = None
    if '--storage-outage' in sys.argv or '--owner-outage' in sys.argv:
        target = executor(range(3)) if '--owner-outage' in sys.argv else None
        state['unavailable'] = {target} if target is not None else set(range(3))
        try:
            ack = write(2 if target is None else target,'fourth')
        except (OSError, RuntimeError):
            ack = None
        finally:
            state['unavailable'].clear()
        if not sum(state['rejected']):
            raise RuntimeError('No failed storage request observed')
        restored = monotonic()
        deadline = restored + 35
        restarted = {}
        rows_before_retry = None
        while True:
            # A node can exit after losing its storage lease. Record that separately
            # from automatic recovery and only restart a confirmed stopped child.
            for index, proc in enumerate(nodes):
                code = proc.poll()
                if code is None:
                    continue
                if '--restart-exited' not in sys.argv or index in restarted:
                    raise RuntimeError(f'Node {index} exited after storage outage (code {code})')
                restarted[index] = code
                nodes[index] = start(index)
            try:
                before = receipts(1)
                if before not in (expected, expected + [{'seq':4,'event':'fourth'}]):
                    raise AssertionError('unexpected journal before retry')
                if ack is not None and (ack != 4 or len(before) != 4):
                    raise AssertionError('acknowledged event missing after outage')
                if rows_before_retry is None:
                    rows_before_retry = len(before)
                if write(0,'fourth') != 4:
                    raise AssertionError('duplicate effect after storage interruption')
                final = expected + [{'seq':4,'event':'fourth'}]
                for index in range(len(nodes)):
                    if receipts(index) != final:
                        raise AssertionError('receipts after outage')
                expected = final
                break
            except (OSError, RuntimeError):
                if monotonic()>deadline:
                    raise
                sleep(.4)
        outage = dict(target='all' if target is None else target, rejected=sum(state['rejected']),
                      ack=ack, rows_before_retry=rows_before_retry,
                      restarted_exit_codes=restarted, seconds_to_verify=round(monotonic()-restored, 3))
    restore = None
    if '--restore' in sys.argv:
        # Only this client can write. Quiesce it before exporting the logical journal.
        snapshot = tmp / 'receipts.json'
        snapshot.write_bytes(request(http[0], '/receipts'))
        digest = sha256(snapshot.read_bytes()).hexdigest()
        for proc in nodes:
            stop(proc)
        namespace = 'restore'
        env.update(WORKERD_CLUSTER_BUCKET=f's3://{BUCKET}/{namespace}',
                   WORKERD_CLUSTER_KEY=secrets.token_hex(32))
        data = snapshot.read_bytes()
        if sha256(data).hexdigest() != digest or json.loads(data) != expected:
            raise RuntimeError('Snapshot does not match acknowledged receipts')
        nodes = [start(i) for i in range(3)]
        if receipts(0) != []:
            raise RuntimeError('Restore target is not empty')
        for item in json.loads(data):
            if write(0, item['event']) != item['seq']:
                raise RuntimeError('Restore changed receipt numbers')
        if write(1, 'first') != 1 or any(receipts(i) != expected for i in range(3)):
            raise RuntimeError('Restored history mismatch')
        restore = dict(sha256=digest, rows=len(expected), verified_nodes=3)
    return dict(moto=moto.__version__, boto3=boto3.__version__, nodes=3, outage=outage,
                stale_put=412, receipts=expected, stopped_node=owner, successor=successor,
                restore=restore, binary_sha256=sha256(Path(binary).read_bytes()).hexdigest(),
                read_p95_ms=round(sorted(samples)[28],2), reads=len(samples),
                seconds_to_success=round(recovery,3), storage_calls_including_probe=state['requests'])


if __name__ == '__main__':
    if '--storage-outage' in sys.argv and '--owner-outage' in sys.argv:
        raise SystemExit('Choose either --storage-outage or --owner-outage')
    with TemporaryDirectory() as temp, ExitStack() as cleanup:
        print(json.dumps(run(str(Path(sys.argv[1]).resolve()), Path(temp), cleanup)))
