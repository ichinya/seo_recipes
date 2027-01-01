"""Two ephemeral Linux network namespaces, synthetic IPv4 UDP only. No VPN credentials."""
import json
from pathlib import Path
import socket
import subprocess
import sys
from time import monotonic, sleep
import uuid

IMAGE = 'python@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016'
SIZES = (270, 1176, 1252, 1253)


def counters():
    lines = Path('/proc/net/snmp').read_text().splitlines()
    headers, values = (line.split()[1:] for line in lines if line.startswith('Ip:'))
    return dict(zip(headers, map(int, values), strict=True))


def peer(receiver=None):
    if Path('/sys/class/net/eth0/mtu').read_text().strip() != '1280':
        raise RuntimeError('Unexpected MTU')
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.settimeout(8)
        if receiver:
            # Linux IP_MTU_DISCOVER=10, IP_PMTUDISC_DONT=0. Allow fragmentation.
            sock.setsockopt(socket.IPPROTO_IP, 10, 0)
            sock.connect((receiver, 40000))
            before = counters()
            for size in SIZES:
                sock.send(b'x' * size)
                if sock.recv(32) != str(size).encode():
                    raise RuntimeError('Missing length receipt')
            end = counters()
            print(json.dumps({k: end[k] - before[k] for k in ('FragOKs', 'FragCreates')}))
        else:
            sock.bind(('0.0.0.0', 40000))
            before = counters()
            print('ready', flush=True)
            for size in SIZES:
                data, address = sock.recvfrom(65535)
                if data != b'x' * size:
                    raise RuntimeError('Wrong datagram')
                sock.sendto(str(size).encode(), address)
            print(json.dumps({'ReasmOKs': counters()['ReasmOKs'] - before['ReasmOKs']}))


def lab():
    network = 'recipe-mtu-' + uuid.uuid4().hex[:12]
    name = network + '-sink'

    def docker(*args):
        return subprocess.check_output(['docker', *args], text=True, timeout=30).strip()

    # Supply this fixture as code instead of mounting the host project.
    options = ['--pull=never', '--network', network, '--read-only', '--cap-drop=ALL',
               '--security-opt=no-new-privileges', '--user=65534:65534']
    program = [IMAGE, 'python', '-B', '-c', Path(__file__).read_text(encoding='utf-8')]
    docker('network', 'create', '--internal', '--opt', 'com.docker.network.driver.mtu=1280', network)
    try:
        container = docker('run', '-d', '--name', name, *options, *program, 'receive')
        try:
            deadline = monotonic() + 5
            while docker('logs', container) != 'ready':
                if monotonic() >= deadline:
                    raise RuntimeError('Receiver not ready')
                sleep(.1)
            sent = json.loads(docker('run', '--rm', *options, *program, 'send', name))
            if docker('wait', container) != '0':
                raise RuntimeError('Receiver failed')
            received = json.loads(docker('logs', container).splitlines()[-1])
            if sent != {'FragOKs': 1, 'FragCreates': 2} or received != {'ReasmOKs': 1}:
                raise RuntimeError('Unexpected fragmentation counters')
            print(json.dumps(dict(mtu=1280, udp=SIZES, **sent, **received, nebula_tun='NOTRUN')))
        finally:
            docker('rm', '-f', container)
    finally:
        docker('network', 'rm', network)


if __name__ == '__main__':
    if len(sys.argv) == 1:
        lab()
    elif sys.argv[1] == 'receive':
        peer()
    elif sys.argv[1] == 'send':
        peer(sys.argv[2])
