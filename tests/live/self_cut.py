#!/usr/bin/env python3
"""The power fails while the client replaces itself: every flush of the disk is a cut that is read. Linux/KVM, loopback only.

    self_cut.py --stick STICK --pax PAX --bin BIN --elf ELF --out OUT [--case NAME]... [--fs ext3,ext4] [--leg bios]
    self_cut.py --image OUT --base BASE.img.gz --log LOG --cut N

    pass     install pxg, exit, retry: the new client passes its trial
    fail     the same with a client whose trial ends with 3
    repair   an accepted client whose bin/pxg was overwritten, at an ordinary start
    control  install of an ordinary package on the same disk: what e2fsck says of any cut of this file system

One start of the machine writes through tools/nbd-recorder. A flush makes everything written before it durable, so the disk
before the start with the writes up to one flush is what a power cut right after that flush leaves. The cuts are numbered
from 0 in the order of the flushes that brought something new. At every cut, with the journal replayed and nothing else repaired:

    1  bin/pxg and the recovery copy are each one whole client (in `repair`, bin/pxg may still be the damaged one)
    2  the copies and the record are one of the states below, and the states come in their order
    3  no file that was one of the programs is in use without a name
    4  e2fsck finds nothing that it does not also find in the control

PAX is then started from the first and the last cut of every state, twice: it reaches login, says what that state calls for, ends
with nothing open, and the second start is quiet. Nothing is random. When a cut is red, the disk before the start and the
recorder's log are kept in OUT, and the second form makes that one disk from them again. Another start of the machine has
other flushes, so a number means something only with its own files.
"""
import argparse
import gzip
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys
import time
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
U = runpy.run_path(str(HERE / 'self_upgrade.py'))
T, G, FX, need, run, say = (U[n] for n in ('T', 'G', 'FX', 'need', 'run', 'say'))
OLD, MADE, IDLE, ENTERED, LOGIN = (U[n] for n in ('OLD', 'MADE', 'IDLE', 'ENTERED', 'LOGIN'))
SECTOR = 512
# What the start after a cut says of the client, in each state of a case, and which client both copies are then.
KIND = {'pass': 'new', 'fail': 'exit', 'repair': 'new', 'control': 'new'}
ORDER = {'pass': ('P0', 'P1', 'P2', 'P3', 'P4', 'P5'), 'fail': ('P0', 'P1', 'P2', 'P3', 'F4', 'F5'), 'repair': ('D0', 'P5'),
         'control': ('P0',)}


def after(state, kind):
    version = MADE[kind][0] + '-1'
    failed = f'client: {version} failed its trial (%s); {OLD} is back'
    good = kind == 'new'
    return {'P0': ([], 'shipped'), 'P1': ([f'client: {version} was not put in place; {OLD} stays'], 'shipped'),
            'P2': ([U['passed'](MADE[kind][0])] if good else [failed % 'exit-3'], kind if good else 'shipped'),
            'P3': ([failed % 'no-result'], 'shipped'), 'P4': ([U['passed'](MADE[kind][0])], kind), 'P5': ([], kind),
            'F4': ([failed % 'no-result'], 'shipped'), 'F5': ([], 'shipped'),
            'D0': ([f'client: bin/pxg was missing or damaged; {version} is back from the recovery copy'], kind)}[state]


def state_of(client, recovery, record, kind):
    """The state's name, or what does not fit."""
    word = {x.split()[0]: x.split()[1:] for x in record}
    trial, attempt, failed, active = (word.get(w, ['-']) for w in ('trial', 'attempt', 'failed', 'active'))
    version = MADE[kind][0] + '-1'
    still = active == [OLD, 'shipped']
    if (client, recovery) == ('shipped', 'shipped'):
        if trial == ['-']:
            return ('P0' if failed == ['-'] else 'F5' if still and failed == [version, kind, 'exit-3'] else 'strange')
        return ('P1' if attempt == ['0'] else 'F4') if still and trial == [version, kind] else 'strange'
    if (client, recovery) == (kind, 'shipped'):
        return ('P2' if attempt == ['0'] else 'P3') if still and trial == [version, kind] else 'strange'
    accepted = active == [version, kind] and trial == ['-'] and failed == ['-']
    if (client, recovery) == (kind, kind):
        return 'P5' if accepted else 'P4' if still and trial == [version, kind] and attempt == ['1'] else 'strange'
    if (client, recovery) == ('other', kind) and accepted:
        return 'D0'
    return 'strange'


# ------------------------------------------------------------------ the disk

class Recorder:
    """tools/nbd-recorder with the machine's disk in it."""

    def __init__(self, img, top):
        self.log, self.sock = top / 'log', Path(f'/tmp/cut-{os.getpid()}.sock')
        ready = top / 'ready'
        self.p = subprocess.Popen([sys.executable, '-I', str(ROOT / 'tools/nbd-recorder'), '--socket', self.sock, '--log', self.log,
                                   '--export', f'data:{img.stat().st_size}:{img}', '--ready', ready, '--timeout', '1200'],
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        stop = time.monotonic() + 30
        while not ready.exists() and self.p.poll() is None and time.monotonic() < stop:
            time.sleep(0.05)
        need(ready.exists(), 'the recorder did not start')
        self.words = ['-blockdev', f'driver=nbd,node-name=held,server.type=unix,server.path={self.sock},export=data',
                      '-device', 'virtio-blk-pci,drive=held,write-cache=on']

    def end(self):
        try:
            _, err = self.p.communicate(timeout=60)
        except subprocess.TimeoutExpired:
            self.p.kill()
            _, err = self.p.communicate()
        need(self.p.returncode == 0, f'the recorder ended with {self.p.returncode}: {err[-300:]}')


def durable(log):
    """What each flush, or each write that is a flush of its own, made durable: lists of (offset, bytes) in order."""
    blobs, held, out = (log / 'blobs.bin').read_bytes(), {}, []
    for line in (log / 'log.jsonl').read_text().splitlines():
        e = json.loads(line)
        if e['export'] != 'data' or e.get('error') or e['cmd'] not in ('write', 'flush'):
            continue
        if e['cmd'] == 'flush':
            if held:
                out.append(sorted(held.items()))
                held = {}
            continue
        need(e['off'] % SECTOR == 0 and e['len'] % SECTOR == 0, 'a write that is not whole sectors')
        data = blobs[e['blob']:e['blob'] + e['len']]
        sectors = {e['off'] + i: data[i:i + SECTOR] for i in range(0, len(data), SECTOR)}
        if e['fua']:
            for at in sectors:
                held.pop(at, None)
            out.append(sorted(sectors.items()))
        else:
            held.update(sectors)
    return out


def write(img, epoch):
    with open(img, 'r+b') as f:
        for at, data in epoch:
            f.seek(at)
            f.write(data)


def debugfs(part, request):
    p = subprocess.run(['debugfs', '-R', request, str(part)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=120,
                       stdin=subprocess.DEVNULL, env={**os.environ, 'DEBUGFS_PAGER': 'cat', 'PAGER': 'cat'})
    return p.stdout.decode(errors='replace')


def replay(part):
    """What a mount does first, and no more: e2fsck also lets go of the files without a name that are looked for here."""
    def wanted():
        return b'needs_recovery' in re.search(rb'^Filesystem features:(.*)$', run('dumpe2fs', '-h', part), re.M)[1]
    if wanted():
        run('debugfs', '-w', '-R', 'journal_run', part)
        need(not wanted(), 'the journal was not replayed')


def inode(part, path):
    m = re.search(r'^Inode: (\d+)', debugfs(part, f'stat {path}'), re.M)
    return int(m[1]) if m else 0


def nameless(part, ino):
    links = re.search(r'Links: (\d+)', debugfs(part, f'stat <{ino}>'))
    return bool('is marked in use' in debugfs(part, f'testi <{ino}>') and links and links[1] == '0'
                and not re.search(rf'^{ino}\s+/', debugfs(part, f'ncheck {ino}'), re.M))


def complaints(part):
    """What e2fsck says without repairing, its numbers left out."""
    p = subprocess.run(['e2fsck', '-fn', str(part)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=300, stdin=subprocess.DEVNULL)
    text = p.stdout.decode(errors='replace')
    return p.returncode, sorted({re.sub(r'\d+', 'N', x.strip()) for x in text.splitlines()
                                 if re.search(r'Fix\?|Clear\?|Connect|IGNORED|wrong|differences|orphan|dtime|corrupt', x)})


def read(s, img, known):
    """One cut: the two programs, the record, files without a name, and what e2fsck says."""
    part, to = s.top / 'cut.part', s.top / 'cut'
    T['out_of'](img, part)
    replay(part)
    to.mkdir()
    for path, name in ((U['CLIENT'], 'client'), (U['RECOVERY'], 'recovery'), ('var/lib/paxage/client', 'record')):
        if inode(part, '/' + path):
            debugfs(part, f'dump /{path} {to / name}')
    names = s.k.clients
    who = {n: names.name((to / n).read_bytes() if (to / n).exists() else None) for n in ('client', 'recovery')}
    record = [re.sub(r'[0-9a-f]{64}', lambda m: names.names.get(m[0], m[0]), x)
              for x in ((to / 'record').read_text(errors='replace').splitlines()[1:] if (to / 'record').exists() else [])]
    for path in (U['CLIENT'], U['RECOVERY'], 'bin/.pxg-next', 'usr/lib/pax-recovery/.pxg-next'):
        known.add(inode(part, '/' + path))
    known.discard(0)
    out = SimpleNamespace(**who, record=record, nameless=sorted(i for i in known if nameless(part, i)))
    out.exit, out.says = complaints(part)
    shutil.rmtree(to)
    part.unlink()
    return out


# ------------------------------------------------------------------ the cases

def maintained(s, case):
    """The start that is cut, for the cases that begin at the maintenance prompt."""
    version = MADE[KIND[case]][0]

    def session(con):
        s.enter(con)
        if case == 'control':
            s.ask(con, 'install', 'install paper', 0, 'install ok generation=1')
            return
        s.ask(con, 'install', 'install pxg', 0, 'install ok generation=1', U['waiting'](version))
        got = s.retry(con)[1:2]
        s.says('trial', got, *([U['passed'](version)] if case == 'pass' else [f'client: {version}-1 failed its trial (exit-3); {OLD} is back']))
    return session


def to_login(con):
    need(con.wait(G['LOGIN'] + '|' + G['RESCUE'], 240), 'no login and no rescue prompt')


def recorded(s, case):
    """Runs the case once on the recorder: the disk before it, and what each flush made durable."""
    base = s.top / 'base.img'
    run('cp', '--sparse=always', s.img, base)
    rec = Recorder(base, s.top)
    try:
        s.start(to_login if case == 'repair' else maintained(s, case), case != 'repair', rec.words)
    finally:
        rec.end()
    return base, durable(rec.log)


def judged(s, case, base, epochs, normal):
    """Rules 1 to 4 at every cut. Returns the readings and whether all held."""
    kind, at, known, cuts, order = KIND[case], s.top / 'at.img', set(), [], ORDER[case]
    run('cp', '--sparse=always', base, at)
    whole = {'shipped', kind} | ({'other'} if case == 'repair' else set())
    red = {1: [], 2: [], 3: [], 4: []}
    furthest = 0
    for n, epoch in enumerate(epochs):
        write(at, epoch)
        r = read(s, at, known)
        r.state = state_of(r.client, r.recovery, r.record, kind)
        cuts.append(r)
        print(f'CUT {s.tag} {n}: {r.state} client={r.client} recovery={r.recovery} record={r.record} nameless={r.nameless} '
              f'e2fsck={r.exit} {r.says}', flush=True)
        if r.client not in whole or r.recovery not in whole - {'other'}:
            red[1].append(n)
        if r.state not in order or order.index(r.state) < furthest:
            red[2].append(n)
        else:
            furthest = order.index(r.state)
        if r.nameless:
            red[3].append(n)
        if normal is not None and not set(r.says) <= normal:
            red[4].append(n)
    at.unlink()
    for rule, what in ((1, 'programs-whole'), (2, 'states-in-order'), (3, 'nothing-nameless'), (4, 'as-the-control')):
        if rule != 4 or normal is not None:
            say(f'{s.tag} {what}', cuts != [] and not red[rule], f'{len(red[rule])} of {len(cuts)} cuts, the first {red[rule][:5]}')
    missing = [x for x in order if x not in {r.state for r in cuts}]
    say(f'{s.tag} every-state', not missing, f'no cut shows {missing}')
    print(f'FOUND {s.tag}: {len(cuts)} cuts, ' + ', '.join(f'{x}={sum(r.state == x for r in cuts)}' for x in order), flush=True)
    return cuts, not any(red.values()) and not missing


def started(s, case, base, epochs, cuts):
    """PAX from the first and the last cut of every state, twice each."""
    kind, good = KIND[case], True
    for state in ORDER[case]:
        shown = [n for n, r in enumerate(cuts) if r.state == state]
        for which, n in dict.fromkeys([('first', shown[0]), ('last', shown[-1])] if shown[1:] else [('only', n) for n in shown]):
            row, (lines, who) = f'{state}-{which}', after(state, kind)
            run('cp', '--sparse=always', base, s.img)
            for epoch in epochs[:n + 1]:
                write(s.img, epoch)
            got = s.ordinary()
            ok = got[-2:] == [ENTERED, LOGIN] and [x for x in got if x.startswith(('client: ', 'warning: ', 'paxage: '))] == lines
            say(f'{s.tag} {row}', ok, f'cut {n}: {got}, wanted {lines} and login')
            quiet = s.ordinary()
            say(f'{s.tag} {row}-quiet', quiet == [IDLE, ENTERED, LOGIN], f'cut {n}: {quiet}')
            d = s.offline()
            settled = (d.client, d.recovery, d.left, d.open) == (who, who, [], []) and not any(x.startswith('trial ') and x != 'trial -' for x in d.record)
            say(f'{s.tag} {row}-disk', settled, f'cut {n}: {vars(d)}, wanted both {who} and nothing open')
            good = good and ok and settled
    return good


def keep(s, base):
    """What makes a red cut again, small enough to send."""
    to = s.o.out / f'red-{s.top.name}'
    to.mkdir()
    with open(base, 'rb') as a, gzip.open(to / 'base.img.gz', 'wb', 6) as b:
        shutil.copyfileobj(a, b, 1 << 20)
    for name in ('log.jsonl', 'blobs.bin'):
        with open(s.top / 'log' / name, 'rb') as a, gzip.open(to / f'{name}.gz', 'wb', 6) as b:
            shutil.copyfileobj(a, b, 1 << 20)


def one(o, k, case, fs, leg, site, normal):
    s = U['System'](o, k, site, case, fs, leg)
    try:
        if case == 'repair':
            U['upgraded'](s)
            need(s.offline(U['damaged'](U['CLIENT'], lambda b: b'damaged\n' * 4096)).client == 'other', 'the client was not damaged')
        base, epochs = recorded(s, case)
        cuts, good = judged(s, case, base, epochs, normal)
        if case != 'control':
            good = started(s, case, base, epochs, cuts) and good
        if not good:
            keep(s, base)
        return {x for r in cuts for x in r.says}
    finally:
        s.close()
        for name in ('base.img', 'at.img', 'cut.part', 'log'):
            p = s.top / name
            shutil.rmtree(p) if p.is_dir() else p.unlink(missing_ok=True)


def again(o):
    """The one disk that a red cut names."""
    log = o.image.with_suffix('.log')
    log.mkdir()
    for name in ('log.jsonl', 'blobs.bin'):
        with gzip.open(o.log / f'{name}.gz', 'rb') as a, open(log / name, 'wb') as b:
            shutil.copyfileobj(a, b, 1 << 20)
    with gzip.open(o.base, 'rb') as a, open(o.image, 'wb') as b:
        shutil.copyfileobj(a, b, 1 << 20)
    epochs = durable(log)
    need(0 <= o.cut < len(epochs), f'there are {len(epochs)} cuts')
    for epoch in epochs[:o.cut + 1]:
        write(o.image, epoch)
    shutil.rmtree(log)
    print(f'{o.image}: cut {o.cut} of {len(epochs)}')
    return 0


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ('stick', 'out', 'pax', 'bin', 'elf', 'image', 'base', 'log'):
        p.add_argument('--' + name, type=lambda x: Path(x).resolve())
    p.add_argument('--cut', type=int)
    p.add_argument('--case', action='append', choices=('pass', 'fail', 'repair'))
    p.add_argument('--fs', default='ext3,ext4')
    p.add_argument('--leg', default='bios')
    p.add_argument('--accel', default='kvm')
    o = p.parse_args()
    if o.image:
        need(o.base and o.log and o.cut is not None, '--image needs --base, --log and --cut')
        return again(o)
    need(all((o.stick, o.out, o.pax, o.bin, o.elf)), 'the stick, PAX, its programs and OUT are needed')
    k = U['ready'](o)
    paper = k.ct.Package('paper', '1-1', {'paper.txt': ('file', 0o644, FX['PAPER'])})
    sites = {kind: U['plain'](k.ct, o.out / f'site-{kind}', [paper, k.clients.package(k.ct, kind)])
             for kind in dict.fromkeys(KIND[c] for c in o.case or ('pass', 'fail', 'repair'))}
    for fs in o.fs.split(','):
        for leg in o.leg.split(','):
            normal = None
            for case in ('control', *(o.case or ('pass', 'fail', 'repair'))):
                try:
                    said = one(o, k, case, fs, leg, sites.get(KIND[case]) or next(iter(sites.values())), normal)
                    normal = said if case == 'control' else normal
                except (OSError, ValueError, SystemExit, subprocess.SubprocessError) as e:
                    say(f'{fs}-{leg} {case} setup', False, f'{type(e).__name__} {e}')
    red = say.__globals__['failed']
    print(f'self-cut guest rows: {red} failed', flush=True)
    return int(bool(red))


if __name__ == '__main__':
    sys.exit(main())
