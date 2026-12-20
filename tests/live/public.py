#!/usr/bin/env python3
"""Installed-root rows against the public package site. Linux/KVM, in a container
whose only network use is DNS and TCP 443 to pkg.lupp.us.

The guest uses the image's own trust anchor and CA bundle, the host's clock and
QEMU's user network; the test signs nothing and serves nothing. Both the guest
and the host make GET requests only. The host first checks that the site is
usable: an unexpired timestamp, the needed versions in the signed targets, a
chain that verifies against the pinned CA bundle and a clock within five
minutes of the server's. If not, it exits 75 before any guest boots; that is
not a verdict. A network failure during a guest command exits 75 too.

Rows run in order on one disk: ENROLL, INSTALL, BYSTANDER and NAMED-EXACT in an
online boot, OFFLINE in a second boot of the same disk with no network device.
A failed ENROLL or INSTALL blocks the later rows.
"""
import argparse
import calendar
import hashlib
import http.client
import importlib.util
import json
import os
from contextlib import contextmanager
from pathlib import Path
import re
import runpy
import secrets
import shutil
import ssl
import struct
import subprocess
import sys
import time
from types import SimpleNamespace
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
G = runpy.run_path(str(HERE / 'guest.py'))
F = G['FX']
need = G['need']
SITE = 'pkg.lupp.us'
BASE = F['OFFICIAL']
PIN = '/usr/share/paxage/pax.root.json'
ANCHOR = 'c770e228533144c436ae8e5ee8d62de0a74f56c5bf9e7aade0259701b7b2b0f3'
ROOTS = '7a713f238d42397d0360c7f8523d45bedee6824f583372d6afd96a129ea5c1f1'
INIT = 'init --repo ' + BASE + ' --pinned-root ' + PIN + ' --arch x86_64 --slot default'
NEEDED = ['molt-0.1.0-1', 'molt-0.1.1-1', 'huddle-0.1.0-1', 'huddle-0.1.1-1']
ROWS = ['enroll', 'install', 'bystander', 'named-exact', 'offline']
EXPLICIT = 'explicit'
# Each online row: command, exit, receipt, generation, packages afterwards.
ONLINE = {
    'install': ('install molt=0.1.0-1', 0, 'install ok generation=1', 1, {'molt': ('0.1.0-1', EXPLICIT)}),
    'bystander': ('install huddle=0.1.0-1', 0, 'install ok generation=2', 2,
                  {'molt': ('0.1.0-1', EXPLICIT), 'huddle': ('0.1.0-1', EXPLICIT)}),
    'named-exact': ('install molt=0.1.1-1', 0, 'install ok generation=3', 3,
                    {'molt': ('0.1.1-1', EXPLICIT), 'huddle': ('0.1.0-1', EXPLICIT)}),
}
OFFLINE_INSTALL = 'install huddle=0.1.1-1'
OFFLINE_REFUSAL = 'paxage: update: root: fetch: connect'
NET = re.compile(r'fetch: (connect|reset|stalled|refused)|http-status 5\d\d')
# The second boot has no network device.
OFFLINE_NIC = False
HOST_REQUESTS = []


class SiteUnusable(Exception):
    pass


# ------------------------------------------------------------------ the site, from the host

def get(ctx, path):
    conn = http.client.HTTPSConnection(SITE, 443, timeout=30, context=ctx)
    try:
        conn.request('GET', '/pax/' + path, headers={'User-Agent': 'paxage-live-rows'})
        HOST_REQUESTS.append(path)
        leaf = conn.sock.getpeercert(binary_form=True)
        response = conn.getresponse()
        body = response.read()
        if response.status != 200:
            raise ValueError(f'HTTP {response.status} for {path}')
        return body, response.getheader('Date', ''), leaf
    finally:
        conn.close()


def site(roots):
    """Facts about the site now; SiteUnusable when a row could not be a verdict."""
    der = roots.read_bytes()
    need(F['sha'](der) == ROOTS, 'CA bundle differs from the image pin')
    ctx = ssl.create_default_context(cadata=der)
    try:
        body, date, leaf = get(ctx, 'metadata/timestamp.json')
        stamp = json.loads(body)['signed']
        snap_version = stamp['meta']['snapshot.json']['version']
        snapshot = json.loads(get(ctx, f'metadata/{snap_version}.snapshot.json')[0])['signed']
        targets_version = snapshot['meta']['targets.json']['version']
        targets = json.loads(get(ctx, f'metadata/{targets_version}.targets.json')[0])['signed']['targets']
    except (OSError, ssl.SSLError, ValueError, KeyError) as exc:
        raise SiteUnusable(f'cannot read the site: {type(exc).__name__}: {exc}') from exc
    server = calendar.timegm(time.strptime(date, '%a, %d %b %Y %H:%M:%S GMT')) if date else None
    expires = calendar.timegm(time.strptime(stamp['expires'], '%Y-%m-%dT%H:%M:%SZ'))
    facts = {'timestamp_version': stamp['version'], 'timestamp_expires': stamp['expires'],
             'snapshot_version': snap_version, 'targets_version': targets_version, 'targets': len(targets),
             'server_date': date, 'clock_skew_s': None if server is None else round(time.time() - server),
             'leaf_sha256': hashlib.sha256(leaf).hexdigest(),
             'payloads': {n: targets.get(n + '.payload.tar', {}).get('length') for n in NEEDED}}
    missing = [n for n in NEEDED for kind in ('manifest', 'buildinfo', 'payload.tar') if f'{n}.{kind}' not in targets]
    if missing:
        raise SiteUnusable(f'signed targets lack {missing}')
    if expires - time.time() < 6 * 3600:
        raise SiteUnusable(f'timestamp expires {stamp["expires"]}, less than 6 h away')
    if facts['clock_skew_s'] is None or abs(facts['clock_skew_s']) > 300:
        raise SiteUnusable(f'host clock differs from the server by {facts["clock_skew_s"]} s')
    return facts


# ------------------------------------------------------------------ the guest's traffic, from QEMU's pcap

def capture(path):
    """Summary of a QEMU filter-dump pcap: DNS questions, TCP connections with their
    bytes, TLS server names, and an estimate of requests per connection (client
    application records less the one carrying the TLS 1.3 Finished)."""
    out = {'packets': 0, 'dns': [], 'connections': [], 'other': 0}
    if not path.exists():
        return out
    data = path.read_bytes()
    need(len(data) >= 24, 'short pcap')
    magic = struct.unpack('<I', data[:4])[0]
    endian = '<' if magic in (0xa1b2c3d4, 0xa1b23c4d) else '>'
    need(struct.unpack(endian + 'I', data[20:24])[0] == 1, 'pcap is not Ethernet')
    streams, pos = {}, 24
    while pos + 16 <= len(data):
        incl = struct.unpack(endian + 'I', data[pos + 8:pos + 12])[0]
        frame, pos = data[pos + 16:pos + 16 + incl], pos + 16 + incl
        out['packets'] += 1
        if len(frame) < 34 or frame[12:14] != b'\x08\x00':
            out['other'] += frame[12:14] != b'\x08\x06'
            continue
        # Ethernet pads short frames to 60 bytes: read only the IP datagram, or a pure ACK's
        # padding passes for data at the sequence number the next real segment uses.
        frame = frame[:14 + struct.unpack('>H', frame[16:18])[0]]
        ihl = (frame[14] & 15) * 4
        proto, src, dst = frame[23], frame[26:30], frame[30:34]
        body = frame[14 + ihl:]
        if proto == 17 and len(body) >= 8:
            sport, dport = struct.unpack('>HH', body[:4])
            if dport == 53:
                out['dns'].append(qname(body[8:]))
            elif sport != 53:
                out['other'] += 1
            continue
        if proto != 6 or len(body) < 20:
            out['other'] += 1
            continue
        sport, dport, seq = struct.unpack('>HHI', body[:8])
        flags, payload = body[13], body[(body[12] >> 4) * 4:]
        outbound = dport == 443
        if not outbound and sport != 443:
            out['other'] += 1
            continue
        key = (src, sport, dst, dport) if outbound else (dst, dport, src, sport)
        s = streams.setdefault(key, {'syn': 0, 'out': {}, 'in': 0})
        if outbound and flags & 0x02 and not flags & 0x10:
            s['syn'] += 1
        if outbound and payload:
            s['out'].setdefault(seq, payload)
        elif payload:
            s['in'] += len(payload)
    for (src, sport, dst, dport), s in streams.items():
        stream = b''.join(p for _, p in sorted(s['out'].items()))
        records, names, i = [], [], 0
        while i + 5 <= len(stream):
            kind, length = stream[i], struct.unpack('>H', stream[i + 3:i + 5])[0]
            if kind == 22 and not names:
                names = sni(stream[i + 5:i + 5 + length])
            records.append(kind)
            i += 5 + length
        out['connections'].append({'to': '.'.join(map(str, dst)) + f':{dport}', 'syn': s['syn'], 'sni': names,
                                   'bytes_out': len(stream), 'bytes_in': s['in'],
                                   'requests_est': max(0, records.count(23) - 1)})
    return out


def qname(msg):
    labels, i = [], 12
    while i < len(msg) and msg[i]:
        labels.append(msg[i + 1:i + 1 + msg[i]].decode(errors='replace'))
        i += 1 + msg[i]
    return '.'.join(labels)


def sni(hello):
    """Server names in a ClientHello handshake body, or [] if it does not parse."""
    try:
        i = 4 + 2 + 32
        i += 1 + hello[i]
        i += 2 + struct.unpack('>H', hello[i:i + 2])[0]
        i += 1 + hello[i]
        end = i + 2 + struct.unpack('>H', hello[i:i + 2])[0]
        i += 2
        while i + 4 <= end:
            kind, length = struct.unpack('>HH', hello[i:i + 4])
            if kind == 0:
                return [hello[i + 9:i + 9 + struct.unpack('>H', hello[i + 7:i + 9])[0]].decode(errors='replace')]
            i += 4 + length
    except (IndexError, struct.error):
        pass
    return []


def counts(path):
    c = capture(path)
    return {'syn': sum(x['syn'] for x in c['connections']), 'bytes_in': sum(x['bytes_in'] for x in c['connections']),
            'requests_est': sum(x['requests_est'] for x in c['connections']), 'dns': len(c['dns'])}


def self_test(work):
    """Exercise the pcap reader on a capture built here: one DNS question, one TLS
    connection with a ClientHello naming the site and three application records, every
    frame padded to the Ethernet minimum."""
    def frame(proto, sport, dport, payload, seq=1, flags=0x18):
        if proto == 6:
            l4 = struct.pack('>HHIIBBHHH', sport, dport, seq, 0, 5 << 4, flags, 65535, 0, 0) + payload
        else:
            l4 = struct.pack('>HHHH', sport, dport, 8 + len(payload), 0) + payload
        ip = struct.pack('>BBHHHBBH4s4s', 0x45, 0, 20 + len(l4), 0, 0, 64, proto, 0, bytes([10, 0, 2, 15]),
                         bytes([10, 0, 2, 3]) if proto == 17 else bytes([192, 0, 2, 7]))
        f = b'\0' * 12 + b'\x08\x00' + ip + l4
        return f + b'\0' * max(0, 60 - len(f))  # as the guest sends them: padded to 60 bytes
    name = SITE.encode()
    ext = struct.pack('>HHHBH', 0, len(name) + 5, len(name) + 3, 0, len(name)) + name
    hello = b'\x01\0\0\0' + b'\x03\x03' + b'\0' * 32 + b'\0' + b'\0\x02\x13\x01' + b'\x01\0' + struct.pack('>H', len(ext)) + ext
    tls = b'\x16\x03\x01' + struct.pack('>H', len(hello)) + hello + b''.join(b'\x17\x03\x03\0\x02ab' for _ in range(3))
    dns = b'\0' * 12 + b''.join(bytes([len(p)]) + p.encode() for p in SITE.split('.')) + b'\0\0\x01\0\x01'
    # A pure ACK at the sequence number the ClientHello then uses, as after every handshake.
    frames = [frame(17, 40000, 53, dns), frame(6, 40001, 443, b'', 0, 0x02), frame(6, 40001, 443, b'', 1, 0x10),
              frame(6, 40001, 443, tls)]
    pcap = work / 'self-test.pcap'
    pcap.write_bytes(struct.pack('<IHHiIII', 0xa1b2c3d4, 2, 4, 0, 0, 65535, 1) +
                     b''.join(struct.pack('<IIII', 0, 0, len(f), len(f)) + f for f in frames))
    c = capture(pcap)
    got = (c['dns'], [(x['sni'], x['syn'], x['requests_est']) for x in c['connections']])
    need(got == ([SITE], [([SITE], 1, 2)]), f'pcap reader self-test {got}')
    print('SELF-TEST pcap reader ok', flush=True)


# ------------------------------------------------------------------ the disk, from the host after a boot

def debugfs(disk, command):
    return subprocess.run(['debugfs', '-R', command, str(disk)], capture_output=True, check=True, timeout=120).stdout


def inspect(disk, work, label):
    """Read a replayed copy, never the disk the next boot uses."""
    copy = work / f'{label}.img'
    shutil.copyfile(disk, copy)
    fsck = subprocess.run(['e2fsck', '-fy', str(copy)], capture_output=True, timeout=300).returncode
    state = 'var/lib/paxage'
    pointer = debugfs(copy, f'cat /{state}/current').decode(errors='replace')
    generation = int(re.search(r'generation: (\d+)', pointer)[1]) if 'generation:' in pointer else None
    db = debugfs(copy, f'cat /{state}/generations/{generation}/db.pxg').decode(errors='replace') if generation else ''
    packages, files = {}, {}
    for name, version, manifest in re.findall(r'installed \{ name: "([^"]+)", version: "([^"]+)".*?manifest: "([0-9a-f]+)"', db):
        packages[name] = version
        text = debugfs(copy, f'cat /{state}/generations/{generation}/manifests/{manifest}').decode(errors='replace')
        signed = re.search(r'path: "bin/' + re.escape(name) + r'", type: "file".*?sha256: "([0-9a-f]{64})"', text)
        files[name] = {'manifest': manifest, 'signed': signed[1] if signed else None,
                       'disk': hashlib.sha256(debugfs(copy, f'cat /bin/{name}')).hexdigest()}
    trust = debugfs(copy, f'cat /{state}/trust/current').decode(errors='replace')
    tgen = json.loads(trust)['generation'] if trust.startswith('{') else None
    versions = json.loads(debugfs(copy, f'cat /{state}/trust/g{tgen}/state.json')) if tgen is not None else {}
    listing = debugfs(copy, 'ls -p /var/cache/paxage/objects/sha256').decode(errors='replace').splitlines()
    objects = sum(1 for line in listing if line.count('/') >= 6 and line.split('/')[5] not in ('.', '..'))
    copy.unlink()
    return {'e2fsck': fsck, 'generation': generation, 'packages': packages, 'files': files, 'cached_objects': objects,
            'trust': {k: versions.get(k) for k in ('timestamp_version', 'snapshot_version', 'targets_version',
                                                   'timestamp_hash', 'snapshot_hash', 'targets_hash', 'root_hash')}}


# ------------------------------------------------------------------ the guest

def prepare(root, args, case):
    pin = root / PIN[1:]
    pin.parent.mkdir(parents=True)
    data = (args.pax / 'user/paxage-root/1.root.json').read_bytes()
    need(len(data) == 2305 and F['sha'](data) == ANCHOR, 'image pin mismatch')
    F['put'](pin, data[:-1] + b' ', 0o644)
    der = args.roots.read_bytes()
    need(F['sha'](der) == ROOTS, 'CA bundle mismatch')
    (root / 'etc/ssl/certs').mkdir(parents=True)
    F['put'](root / 'etc/ssl/certs/ca-roots.der', der, 0o644)
    (root / 'etc/pax-net').write_text('static 10.0.2.15/24 gateway 10.0.2.2 dns 10.0.2.3\n')


@contextmanager
def machine(top, pcap):
    """The host's clock; with pcap, QEMU's user network and a capture of every guest frame."""
    extra = ['-rtc', 'base=utc,clock=host']
    if pcap is not None:
        extra += ['-netdev', 'user,id=pub', '-device', 'virtio-net-pci,netdev=pub',
                  '-object', f'filter-dump,id=dump,netdev=pub,file={pcap}']
    shim = top / 'qemu'
    shim.write_text('#!/usr/bin/env python3\nimport os,sys\na=sys.argv[1:]\n'
                    f'if "-machine" in a: a.extend({extra!r})\n'
                    'os.execvp("qemu-system-x86_64", ["qemu-system-x86_64", *a])\n')
    shim.chmod(0o700)
    with patch.dict(os.environ, PAX_QEMU=str(shim)):
        yield


def status(con):
    code, lines = G['command'](con, 'status --json')
    reports = [json.loads(s) for s in lines if s.startswith('{')]
    need(code == 0 and len(reports) == 1 and reports[0].get('pending') == '', 'unexpected status')
    return reports[0].get('generation'), {p['name']: (p['version'], p['reason']) for p in reports[0].get('packages', [])}


def run(con, line, pcap, log, timeout=600):
    before, start = counts(pcap) if pcap else {}, time.time()
    code, lines = G['command'](con, line, timeout=timeout)
    after = counts(pcap) if pcap else {}
    log.append({'command': line, 'exit': code, 'seconds': round(time.time() - start, 1),
                'lines': [s for s in lines if s.startswith(('paxage: ', 'install ', 'upgrade ', 'mark '))][-8:],
                **{k: after[k] - before[k] for k in after}})
    if pcap and any(NET.search(s) for s in lines):
        raise SiteUnusable(f'network failure during {line!r}: {lines[-4:]}')
    return code, lines


def authenticate(con, password):
    need(con.wait('Maintenance root password: ', 120), 'no authentication')
    con.type(password)
    need(con.wait(G['MAINT'], 60), 'no maintenance prompt')


def diagnostic(lines):
    return next((s for s in lines if s.startswith('paxage: ')), 'no diagnostic')


def mismatch(code, want, lines, receipt, got, expected, verify):
    """What differs, in a fixed order, or '' when nothing does."""
    why = []
    if code != want:
        why.append(f'exit {code} not {want}: {diagnostic(lines)}')
    if receipt not in lines:
        why.append(f'no receipt {receipt!r}')
    if got[0] != expected[0]:
        why.append(f'status generation {got[0]} not {expected[0]}')
    for name in sorted(set(got[1]) | set(expected[1])):
        have, wanted = got[1].get(name), expected[1].get(name)
        if have != wanted:
            why.append(f'moved {name} {wanted[0] if wanted else "absent"} to {have[0] if have else "absent"}'
                       if have and wanted and have[1] == wanted[1] else f'{name} {wanted} became {have}')
    if 'verify ok' not in verify:
        why.append('verify not ok')
    return ('mismatch: ' + '; '.join(why)) if why else ''


def online(con, password, pcap, log, verdicts):
    authenticate(con, password)
    code, lines = run(con, INIT, pcap, log)
    syn = log[-1].get('syn', 0)
    if code != 0 or 'init ok' not in lines or syn != 0:
        verdicts['enroll'] = f'exit {code}: {diagnostic(lines)}; {syn} connections'
        return None
    verdicts['enroll'] = ''
    for row in ('install', 'bystander', 'named-exact'):
        command, want, receipt, generation, packages = ONLINE[row]
        code, lines = run(con, command, pcap, log)
        got = status(con)
        _, verify = G['command'](con, 'verify')
        verdicts[row] = mismatch(code, want, lines, receipt, got, (generation, packages), verify)
        if row == 'install' and verdicts[row]:
            return None
    return status(con)


def offline(con, password, pcap, log, verdicts, before):
    authenticate(con, password)
    recovered = 'rescue: nothing to do' in G['normalized'](con.seen)
    first = status(con)
    code, lines = run(con, OFFLINE_INSTALL, pcap, log)
    refused = code == 1 and any(s.startswith(OFFLINE_REFUSAL) for s in lines)
    after = status(con)
    _, verify = G['command'](con, 'verify')
    ok = recovered and refused and first == before and after == before and 'verify ok' in verify
    verdicts['offline'] = '' if ok else (f'recovered {recovered}, before {before}, at boot {first}, '
                                         f'after {after}; {OFFLINE_INSTALL} exit {code}: {diagnostic(lines)}; '
                                         f'{[s for s in lines if s.startswith("install ")]}')


def take(args, ct, console):
    top = args.out / 'guest'
    top.mkdir(parents=True)
    password = secrets.token_hex(16)
    iso, disk = G['image'](args, ct, None, 'public', top, password, lambda root: prepare(root, args, 'public'))
    record = {'commands': [], 'verdicts': {}}
    verdicts = record['verdicts']
    end_online = None
    pcap = top / 'online.pcap'
    with machine(top, pcap):
        con = console(top / 'online', iso, disk)
        try:
            end_online = online(con, password, pcap, record['commands'], verdicts)
        finally:
            con.quit()
    record['online_capture'] = capture(pcap)
    if end_online is not None:
        record['disk_online'] = inspect(disk, top, 'online')
        late = top / 'offline.pcap' if OFFLINE_NIC else None
        with machine(top, late):
            con = console(top / 'offline', iso, disk)
            try:
                offline(con, password, late, record['commands'], verdicts, end_online)
            finally:
                con.quit()
        record['offline_capture'] = capture(late) if late else {'network_device': False}
        record['disk_offline'] = inspect(disk, top, 'offline')
        for name in ('molt', 'huddle'):
            f = record['disk_online']['files'].get(name)
            if f and f['signed'] != f['disk'] and not verdicts.get('named-exact'):
                verdicts['named-exact'] = f'/bin/{name} on disk {f["disk"]} differs from its signed manifest {f["signed"]}'
        if record['disk_offline']['cached_objects'] != record['disk_online']['cached_objects'] and not verdicts.get('offline'):
            verdicts['offline'] = 'the refused install changed the cache'
    for serial in (top / 'online/serial.log', top / 'offline/serial.log'):
        if serial.exists():
            data = serial.read_bytes()
            if password.encode() in data:
                serial.write_bytes(data.replace(password.encode(), b'[removed]'))
                raise ValueError('unexpected input echo')
            need(b'PANIC' not in data, 'guest panic')
    return record


def outcome(verdicts, leg):
    """One PASS, FAIL or BLOCKED line per row, in order, and the number of FAIL lines."""
    lines, failed, blocked = [], 0, ''
    for row in ROWS:
        name = f'PXG-PUBLIC-{row.upper()}-{leg}'
        if blocked:
            lines.append(f'BLOCKED {name} after {blocked}')
        elif row not in verdicts:
            lines.append(f'FAIL {name} not run')
            failed += 1
        elif verdicts[row]:
            lines.append(f'FAIL {name} {verdicts[row]}')
            failed += 1
            if row in ('enroll', 'install'):
                blocked = name
        else:
            lines.append(f'PASS {name}')
    return lines, failed


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ('bin', 'pax', 'elf', 'out', 'roots'):
        ap.add_argument('--' + name, type=lambda p: Path(p).resolve(), required=name in ('out', 'roots'))
    ap.add_argument('--leg', choices=['bios', 'uefi'])
    ap.add_argument('--site-only', action='store_true', help='check the site from the host and exit 0, or 75')
    ap.add_argument('--self-test', action='store_true', help='check the pcap reader and exit')
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    if args.self_test:
        self_test(args.out)
        return 0
    try:
        facts = site(args.roots)
    except SiteUnusable as exc:
        print(f'SITE-UNUSABLE {exc}', flush=True)
        return 75
    print('SITE ' + json.dumps(facts, sort_keys=True), flush=True)
    if args.site_only:
        print(f'HOST-REQUESTS {len(HOST_REQUESTS)}', flush=True)
        return 0
    need(os.geteuid() == 0 and Path('/dev/kvm').exists() and args.leg, 'KVM container and --leg required')
    spec = importlib.util.spec_from_file_location('pax_init', args.pax / 'tests/mpx5-init.d/rows.py')
    rows = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rows)
    rows.ARGS = SimpleNamespace(leg=args.leg, accel='kvm')
    ct = F['transactions']()
    ct.BIN = HERE.parents[1] / 'target/static/paxage'
    try:
        record = take(args, ct, rows.Console)
    except SiteUnusable as exc:
        print(f'SITE-UNUSABLE {exc}', flush=True)
        return 75
    record['site_start'] = facts
    record['host_requests'] = len(HOST_REQUESTS)
    (args.out / 'record.json').write_text(json.dumps(record, indent=1, sort_keys=True) + '\n')
    lines, failed = outcome(record['verdicts'], args.leg)
    for line in lines:
        print(line, flush=True)
    seen = [record.get(k) or {} for k in ('online_capture', 'offline_capture')]
    conns = [c for cap in seen for c in cap.get('connections', [])]
    print('GUEST-REQUESTS connections={} requests_est={} bytes_in={} dns={}'.format(
        sum(c['syn'] for c in conns), sum(c['requests_est'] for c in conns),
        sum(c['bytes_in'] for c in conns), sum(len(cap.get('dns', [])) for cap in seen)), flush=True)
    print(f'HOST-REQUESTS {len(HOST_REQUESTS)}', flush=True)
    return int(bool(failed))


if __name__ == '__main__':
    sys.exit(main())
