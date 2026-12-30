"""Two disposable Nebula processes. Run only in the networkless recipe container."""
import json
import os
from pathlib import Path
import resource
import socket
import subprocess
import sys
import tempfile
import time

HOST = '127.0.0.1'
PROFILES = {'stable': '25519', 'nightly': 'Ed25519-MLKEM768-MLDSA65'}


def prepare(curve):
    command = ['/lab/nebula-cert']
    subprocess.run(command + ['ca', '-name', 'lab', '-version', '2', '-curve', curve],
                   check=True)
    for i, peer in enumerate(('a', 'b'), start=1):
        subprocess.run(command + ['sign', '-name', peer, '-networks', f'192.0.2.{i}/24'],
                       check=True)
        config = dict(pki=dict(ca='ca.crt', cert=peer+'.crt', key=peer+'.key'),
                      local_api=dict(control=dict(socket=str(Path.cwd() / (peer+'.sock')))),
                      tun=dict(disabled=True), listen=dict(host=HOST, port=4100+i),
                      lighthouse=dict(am_lighthouse=i == 1, interval=1,
                                      hosts=[] if i == 1 else ['192.0.2.1']),
                      static_host_map={} if i == 1 else {'192.0.2.1': [HOST+':4100']},
                      logging=dict(level='info', format='json'),
                      firewall=dict(inbound=[], outbound=[]))
        Path(peer+'.yml').write_text(json.dumps(config))
        subprocess.run(['/lab/nebula', '-test', '-config', peer+'.yml'],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)


def exchange(delay_ms=0, drop_first=False, payload_limit=65507):
    """Count both directions on the relay. Do not retain datagrams or secret material."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as relay:
        relay.bind((HOST, 4100))
        relay.settimeout(.02)
        peers = {}
        try:
            for name in ('a', 'b'):
                with open(name+'.log', 'wb') as log:
                    peers[name] = subprocess.Popen(['/lab/nebula', '-config', name+'.yml'],
                                                    stdout=log, stderr=subprocess.STDOUT)
            results = []
            for cycle in ('start', 'restart-b'):
                if cycle == 'restart-b':
                    peers['b'].terminate()
                    peers['b'].wait(3)
                    # Discard shutdown traffic before fault injection for the new process.
                    while True:
                        try:
                            relay.recvfrom(65535)
                        except socket.timeout:
                            break
                    with open('b.log', 'wb') as log:
                        peers['b'] = subprocess.Popen(['/lab/nebula', '-config', 'b.yml'],
                                                       stdout=log, stderr=subprocess.STDOUT)
                start = time.monotonic()
                sizes = []
                dropped = 0
                while time.monotonic() - start < 10:
                    if any(p.poll() is not None for p in peers.values()):
                        raise RuntimeError('peer stopped')
                    try:
                        packet, (_, port) = relay.recvfrom(65535)
                        if port not in (4101, 4102):
                            raise RuntimeError('unexpected sender')
                        sizes.append(len(packet))
                        if (drop_first and len(sizes) == 1) or len(packet) > payload_limit:
                            dropped += 1
                            continue
                        if delay_ms:
                            time.sleep(delay_ms / 1000)
                        relay.sendto(packet, (HOST, 4102 if port == 4101 else 4101))
                    except socket.timeout:
                        pass
                    logs = [json.loads(line) for line in Path('b.log').read_bytes().split(b'\n')[:-1]
                            if line.startswith(b'{')]
                    done = next((r for r in logs if r['msg'] == 'Handshake message received'
                                 and r.get('certName') == 'a'), None)
                    if done and sizes:
                        joined = True
                        for name, addr in [('b', '192.0.2.1'), ('a', '192.0.2.2')]:
                            result = subprocess.run(['/lab/nebula', 'ctl', '-config', name+'.yml',
                                                     'list-hostmap'], capture_output=True, timeout=1)
                            if result.returncode or addr.encode() not in result.stdout:
                                joined = False
                                break
                        if not joined:
                            continue
                        if drop_first and dropped < 1:
                            raise RuntimeError('missing injected loss')
                        results.append(dict(cycle=cycle, ms=round((time.monotonic()-start)*1000, 1),
                                            packets=len(sizes), bytes=sum(sizes),
                                            max_datagram=max(sizes), dropped=dropped,
                                            style=done.get('handshake', {}).get('style', 'unknown')))
                        break
                else:
                    raise RuntimeError('missing completion event')
            return results
        except Exception:
            for name in peers:
                lines = Path(name+'.log').read_bytes().split(b'\n')[:-1]
                for line in lines[-4:]:
                    if line.startswith(b'{'):
                        row = json.loads(line)
                        print(name, row.get('msg'), row.get('error'), file=sys.stderr)
            raise
        finally:
            for proc in peers.values():
                if proc.poll() is None:
                    proc.kill()
                proc.wait(3)


if __name__ == '__main__':
    if {name for _, name in socket.if_nameindex()} != {'lo'} or not Path('/lab/nebula').is_file():
        raise SystemExit('Expected isolated container and read-only /lab')
    os.umask(0o077)
    curve = PROFILES[sys.argv[1]]
    with tempfile.TemporaryDirectory() as tmp:
        os.chdir(tmp)
        prepare(curve)
        for delay, loss, limit in [(0, False, 65507), (10, False, 65507),
                                    (0, True, 65507), (0, False, 1200)]:
            before = resource.getrusage(resource.RUSAGE_CHILDREN)
            events = exchange(delay, loss, limit)
            after = resource.getrusage(resource.RUSAGE_CHILDREN)
            print(json.dumps(dict(profile=curve, delay_ms=delay, drop_first=loss,
                                  udp_limit=limit, events=events,
                                  child_cpu_s=round(after.ru_utime+after.ru_stime-before.ru_utime-before.ru_stime, 3),
                                  child_maxrss_kib=after.ru_maxrss)), flush=True)
        os.chdir('/tmp')
