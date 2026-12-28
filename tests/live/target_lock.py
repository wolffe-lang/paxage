#!/usr/bin/env python3
"""The update lock on real disks: the shipped client in PAX guests, on partitions its own proof has to accept. Linux/KVM.

    target_lock.py --stick STICK --out OUT [--group NAME]... [--session installed,rescue] [--fs ext3,ext4]
                   [--leg bios,uefi] [--accel kvm] [--pax PAX --bin BIN --elf ELF]

STICK is a PAX live stick's image; its kernel boots every guest, and only a copy's menu is changed. Every group boots
fresh disks, so one failure cannot spoil another group. In `installed`, `/` is the first disk's root partition; in
`rescue`, `/` is memory. The second disk is mounted beside it. target-lock.c is the guest's first program. The group
`boot` runs PAX's own init and maintenance prompt instead, and needs --pax, --bin and --elf as guest.py does.

The client under test is target/static/paxage; target/static/paxage-failpoint is stopped at named points and gets no
stand-in for the disk here. Nothing is signed or kept in the guest except a throwaway public repository.
"""
import argparse
import hashlib
import importlib.machinery
import importlib.util
import os
from pathlib import Path
import re
import runpy
import secrets
import shutil
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
G = runpy.run_path(str(HERE / 'guest.py'))
FX = G['FX']
IDS = {n: f'{n * 8}-1234-4321-abcd-0123456789ab' for n in 'abcdef'}
MIB = 96
INODES = ()  # more words for mke2fs, for a disk with many files
TOTAL = 20480 + MIB * 2048 + 2048  # sectors; the table helper puts the root partition at 20480
RTC = '2026-12-13T01:00:00'
RECORD = 'etc/pax-install/package-state'
WARNINGS = ('warning: package-state-invalid etc/pax-install/package-state',
            'warning: package and boot updates are refused until it is repaired')
B, C = '/mnt/b', '/mnt/c'
FREE = 'lock=free/free claim=free/free own=free/free'
failed = 0


def need(ok, why):
    if not ok:
        raise ValueError(why)


def run(*args, timeout=300, codes=(0,)):
    p = subprocess.run([str(a) for a in args], stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout)
    need(p.returncode in codes, f'{args[0]} exit {p.returncode}: {p.stderr[-400:]!r}')
    return p.stdout


def say(row, ok, why=''):
    global failed
    failed += not ok
    print(f'{"PASS" if ok else "FAIL"} TLG {row}{"" if ok else ": " + why}', flush=True)


def digest(data):
    h = 14695981039346656037
    for b in data:
        h = (h ^ b) * 1099511628211 % 2 ** 64
    return f'{h:016x}'


# ------------------------------------------------------------------ disks

def tables():
    loader = importlib.machinery.SourceFileLoader('lock_cases', str(ROOT / 'tools/check-target-lock-cases'))
    m = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(m)
    m.TOTAL, m.LAST = TOTAL, TOTAL - 1
    return m


def volume(tree, img, fs):
    kind = ['-t', 'ext3'] if fs == 'ext3' else ['-t', 'ext4', '-O', 'none,has_journal,extent,filetype,sparse_super,large_file']
    run('mke2fs', '-q', '-F', *kind, '-b', '4096', '-I', '256', '-J', 'size=4', *INODES, '-d', tree, img, f'{MIB}M')
    run('e2fsck', '-fn', img)


def disk(v, img, name, tree, fs, damage='', larger=0):
    """A disk as PAX's installer partitions one, its root partition holding the tree."""
    v.ID = IDS[name]
    d = v.Image()
    if damage:
        d.after.append((512 + 57 if damage == 'primary' else (TOTAL - 1) * 512 + 57, b'\xa5'))
    part = img.with_suffix('.part')
    volume(tree, part, fs)
    with open(img, 'wb') as f:
        for at, data in d.bytes().items():
            f.seek(at)
            f.write(data)
        f.truncate((TOTAL + larger) * 512)
    into(part, img, new=True)
    part.unlink()


def into(part, img, new=False):
    # Holes may be skipped only on a new disk: on a used one they would leave old blocks behind.
    run('dd', f'if={part}', f'of={img}', 'bs=1M', 'seek=10', 'conv=notrunc' + (',sparse' if new else ''), 'status=none')


def out_of(img, part):
    run('dd', f'if={img}', f'of={part}', 'bs=1M', 'skip=10', f'count={MIB}', 'conv=sparse', 'status=none')


# ------------------------------------------------------------------ trees

class Trees:
    def __init__(self, ct, repo, work):
        self.ct, self.repo, self.work, self.n = ct, repo, work, 0
        self.idle = self.made('idle')
        self.pending = self.fresh(self.idle)
        p = ct.pxg('install', '--root', self.pending, 'ordinary-config', '--now', ct.NOW, binary=ct.FPBIN,
                   env={'PAXAGE_FAILPOINT': 'commit-renamed:crash'})
        need(p.returncode == ct.CRASH_EXIT, 'interrupted install: ' + ct.describe(p))

    def made(self, name):
        root, ct, repo = self.work / f'tree-{name}', self.ct, self.repo
        root.mkdir(mode=0o755)
        for args in (('init', '--repo', repo.url, '--pinned-root', repo.pinned, '--arch', ct.ARCH, '--slot', ct.SLOT),
                     ('install', 'paper=1-1')):
            p = ct.pxg(args[0], '--root', root, *args[1:], '--now', ct.NOW)
            need(p.returncode == 0, f'{args[0]}: {ct.describe(p)}')
        return root

    def fresh(self, source=None):
        self.n += 1
        root = self.work / f'tree-{self.n:03d}'
        if source:
            run('cp', '-a', source, root)
        else:
            root.mkdir(mode=0o755)
        return root

    def mounted(self, name, source=None, record=False):
        root = self.ct.mark(self.fresh(source or self.idle), IDS[name])
        if record:
            self.ct.recorded(root)
        return root

    def system(self, name, guest, script):
        """An installed PAX that has its lock and no packages yet, whose first program is ours."""
        root = self.fresh()
        for d in ('bin', 'dev', 'proc', 'sys', 'tmp', 'run', 'mnt', 'root', 'checks', 'etc', 'usr/lib/pax-recovery', 'var/lib',
                  'var/log'):
            (root / d).mkdir(parents=True, exist_ok=True)
        for dest in ('bin/pxg', 'usr/lib/pax-recovery/pxg'):
            shutil.copyfile(self.ct.BIN, root / dest)
            (root / dest).chmod(0o755)
        shutil.copytree(self.repo.repo, root / self.repo.repo.relative_to('/'))
        shutil.copyfile(self.repo.pinned, root / 'checks/root.json')
        need(not list(root.rglob('*.key')), 'non-public fixture')
        if guest:
            programs(self.ct, root, guest, script)
        return self.ct.mark(root, IDS[name])


def programs(ct, root, guest, script):
    for src, dest in ((guest, 'guest'), (ct.FPBIN, 'bin/test-pxg'), (ct.BIN, 'bin/pxg')):
        shutil.copyfile(src, root / dest)
        (root / dest).chmod(0o755)
    (root / 'script').write_text(script)
    (root / 'etc/pax-run').write_text('/guest\n')


def archive(root, to):
    """The memory root of the rescue session, as a newc archive."""
    out, n = bytearray(), 0
    entries = [(p.relative_to(root).as_posix(), p) for p in sorted(root.rglob('*'))] + [('TRAILER!!!', None)]
    for name, p in entries:
        n += 1
        data = p.read_bytes() if p and p.is_file() else b''
        mode = 0 if not p else p.stat().st_mode
        fields = (n if p else 0, mode, 0, 0, 2 if p and p.is_dir() else 1, 0, len(data), 0, 0, 0, 0, len(name) + 1, 0)
        out += b'070701' + b''.join(b'%08x' % f for f in fields) + name.encode() + b'\0'
        out += bytes(-len(out) % 4) + data
        out += bytes(-len(out) % 4)
    to.write_bytes(out)


# ------------------------------------------------------------------ scripts and what they must answer

class Script:
    """The guest's commands, and beside each one the answer it must give."""

    def __init__(self, repo, ct, fs):
        self.lines, self.checks, self.fs = [], [], fs
        self.init = ['--repo', repo.url, '--pinned-root', '/checks/root.json', '--arch', ct.ARCH, '--slot', ct.SLOT]

    def do(self, *words):
        self.lines.append(' '.join(map(str, words)))

    def mount(self, device, where):
        self.do('mount', device, where, self.fs)

    def answer(self, row, code, words, absent):
        def check(said):
            got = '\n'.join(said.lines.get(row, []))
            ok = said.exits.get(row) == code and all(w in got for w in words) and not any(w in got for w in absent)
            return ok, f'exit {said.exits.get(row)}, wanted {code} with {words}: {got[-500:]!r}'
        self.checks.append((row, check))

    def ask(self, row, root, verb, code, *words, args=(), absent=(), program='/bin/pxg', how='ask'):
        self.do(how, row, program, verb, '--root', root, *args)
        self.answer(row, code, words, absent)

    def stop(self, row, point, root, verb, *args, program='/bin/test-pxg'):
        self.do('stop', row, point, program, verb, '--root', root, *args)
        self.line(f'{row}-stopped', f'STOP {row}: yes')

    def resume(self, row, word, code, *words):
        self.do('resume', row, word)
        self.answer(row, code, words, ())

    def line(self, row, want):
        head = want.split(':')[0] + ':'
        self.checks.append((row, lambda said: (want in said.all, f'wanted {want!r}, got '
                                               f'{[x for x in said.all if x.startswith(head)]}')))

    def hold(self, row, root, which, how):
        self.do('hold', row, root, which, how)
        self.line(row, f'HELD {row}: free')

    def probe(self, row, root, want):
        self.do('probe', row, root)
        self.line(row, f'PROBE {row}: {want}')

    def show(self, row, path, want):
        self.do('show', row, path)
        self.line(row, f'SHOW {row}: {want}')

    def same(self, row, first, second):
        def check(said):
            a, b = (next((x.split(': ')[1] for x in said.all if x.startswith(f'SUM {n}: ')), None) for n in (first, second))
            return bool(a) and a == b and 'unread' not in a, f'{a} then {b}'
        self.checks.append((row, check))


ANSWERS = r'(SAID|EXIT|STOP|HELD|PROBE|SUM|SHOW|RESUME|CAUGHT|ORPHAN|LETGO|RACE|SCRIPT|TROUBLE) '


class Said:
    def __init__(self, text):
        self.all = [x for x in text.splitlines() if re.match(ANSWERS, x)]
        self.lines, self.exits = {}, {}
        for x in self.all:
            if m := re.match(r'SAID ([a-z0-9-]+): (.*)', x):
                self.lines.setdefault(m[1], []).append(m[2])
            elif m := re.match(r'EXIT ([a-z0-9-]+): (\d+)$', x):
                self.exits[m[1]] = int(m[2])
        self.trouble = [x for x in self.all if x.startswith(('TROUBLE', 'RESUME'))]


GOOD = f'file 0644 0:0 1 32 {digest(b"pax-package-state 1" + bytes([10]) + b"initialized" + bytes([10]))}'
LOCK, CLAIM = 'locked: target lock', 'locked: root claim'


def proof(s, t):
    """The real proof: the disk its lock names, and nothing that only looks like it."""
    s.mount('/dev/vdb2', B)
    s.do('sum', 'before', B)
    s.ask('disk-status', B, 'status', 0, 'installed paper 1-1')
    s.ask('disk-verify', B, 'verify', 0, 'verify ok')
    s.ask('nested-status', B + '/nested', 'status', 1, 'target-disk-unproven: root-not-mount-point')
    s.ask('nested-rescue', B + '/nested', 'rescue', 1, 'target-disk-unproven: root-not-mount-point')
    s.ask('offline-install', B, 'install', 1, 'offline-target install', args=['paper=2-1'])
    s.ask('offline-remove', B, 'remove', 1, 'offline-target remove', args=['paper'])
    s.ask('offline-init', B, 'init', 1, 'offline-target init', args=s.init)
    s.do('sum', 'after', B)
    s.same('disk-unchanged', 'before', 'after')
    for row, device, code, word in (
            ('foreign', '/dev/vdc2', 1, 'target-lock-foreign'), ('enlarged', '/dev/vdd2', 0, 'installed paper 1-1'),
            ('second-table-damaged', '/dev/sdb2', 1, 'target-disk-unproven: partition table of /dev/sdb: backup'),
            ('first-table-damaged', '/dev/sdc2', 1, 'target-disk-unproven: partition table of /dev/sdc: primary')):
        s.mount(device, C)
        s.do('sum', row + '-before', C)
        s.ask(row + '-status', C, 'status', code, word)
        if code:
            s.ask(row + '-rescue', C, 'rescue', code, word)
        s.do('sum', row + '-after', C)
        s.same(row + '-unchanged', row + '-before', row + '-after')
        s.do('umount', C)
    b = t.mounted('b')
    nested = t.mounted('b')
    shutil.move(nested, b / 'nested')
    return [('b', b, {}), ('c', t.mounted('b'), {}), ('d', t.mounted('d'), {'larger': 65536}),
            ('e', t.mounted('e'), {'damage': 'backup', 'larger': 65536}), ('f', t.mounted('f'), {'damage': 'primary'})]


def busy(s, t):
    """A holder of one lock alone, and the client's answer to it."""
    s.mount('/dev/vdb2', B)
    s.do('sum', 'before', B)
    s.hold('lock-held', B, 'lock', 'exclusive')
    s.probe('lock-alone', B, 'lock=busy/busy claim=free/free own=free/free')
    for verb in ('status', 'verify', 'rescue'):
        s.ask(f'lock-{verb}', B, verb, 7, LOCK)
    s.do('drop')
    s.hold('lock-shared', B, 'lock', 'shared')
    s.ask('lock-shared-status', B, 'status', 0, 'installed paper 1-1')
    s.ask('lock-shared-verify', B, 'verify', 0, 'verify ok')
    s.ask('lock-shared-rescue', B, 'rescue', 7, LOCK)
    s.do('drop')
    s.hold('claim-held', B, 'claim', 'exclusive')
    s.probe('claim-alone', B, 'lock=free/free claim=busy/busy own=free/free')
    for verb in ('status', 'verify', 'rescue'):
        s.ask(f'claim-{verb}', B, verb, 7, CLAIM)
    s.do('drop')
    s.hold('claim-shared', B, 'claim', 'shared')
    s.ask('claim-shared-status', B, 'status', 0, 'installed paper 1-1')
    s.ask('claim-shared-rescue', B, 'rescue', 7, CLAIM)
    s.do('drop')
    s.do('sum', 'after', B)
    s.same('unchanged', 'before', 'after')
    s.ask('then-rescue', B, 'rescue', 0, 'rescue: nothing to do')
    return [('b', t.mounted('b'), {})]


def reverse(s, t):
    """The client stopped while it holds its locks, and what others can have then."""
    s.mount('/dev/vdb2', B)
    s.do('sum', 'before', B)
    s.stop('reader', 'read', B, 'status')
    s.probe('reader-holds', B, 'lock=busy/free claim=busy/free own=busy/free')
    # The interrupted install had already committed: it moved paper to 2-1 as well.
    s.ask('reader-beside-reader', B, 'status', 1, 'installed paper 2-1', 'recovery-needed t2', how='beside')
    s.ask('writer-beside-reader', B, 'rescue', 7, CLAIM, how='beside')
    s.resume('reader', 'go', 1, 'recovery-needed t2')
    s.stop('killed', 'read', B, 'rescue')
    s.probe('writer-holds', B, 'lock=busy/busy claim=busy/busy own=busy/busy')
    s.ask('reader-beside-writer', B, 'status', 7, CLAIM, how='beside')
    s.resume('killed', 'crash', 134)
    s.probe('killed-lets-go', B, FREE)
    s.do('sum', 'after', B)
    s.same('unchanged', 'before', 'after')
    s.stop('writer', 'evidence-made', B, 'rescue')
    s.probe('writer-still-holds', B, 'lock=busy/busy claim=busy/busy own=busy/busy')
    s.ask('writer-beside-writer', B, 'rescue', 7, CLAIM, how='beside')
    s.resume('writer', 'go', 0, 'rescue: finished t2')
    s.probe('writer-lets-go', B, FREE)
    s.show('record', f'{B}/{RECORD}', GOOD)
    s.ask('then-verify', B, 'verify', 0, 'verify ok')
    return [('b', t.mounted('b', t.pending), {})]


def evidence(s, t):
    """The record of package set-up: added when missing, named when damaged, and proof of a lost database."""
    record = f'{B}/{RECORD}'
    s.mount('/dev/vdb2', B)
    s.show('none-yet', record, 'absent')
    s.do('write', record)
    s.do('sum', 'before', B)
    s.ask('damaged-status', B, 'status', 1, 'installed paper 1-1', *WARNINGS)
    s.ask('damaged-verify', B, 'verify', 1, 'package-state-invalid')
    s.ask('damaged-rescue', B, 'rescue', 0, 'rescue: nothing to do', *WARNINGS)
    s.do('sum', 'after', B)
    s.same('damaged-unchanged', 'before', 'after')
    s.do('remove', record)
    s.ask('missing-status', B, 'status', 0, 'installed paper 1-1', absent=['warning'])
    s.ask('missing-rescue', B, 'rescue', 0, 'rescue: nothing to do', absent=['warning'])
    s.show('added', record, GOOD)
    s.ask('good-verify', B, 'verify', 0, 'verify ok')
    s.mount('/dev/vdc2', C)
    s.do('sum', 'lost-before', C)
    for verb in ('status', 'verify', 'rescue'):
        s.ask(f'lost-{verb}', C, verb, 1, 'state-lost')
    s.do('sum', 'lost-after', C)
    s.same('lost-unchanged', 'lost-before', 'lost-after')
    lost = t.mounted('c', record=True)
    shutil.rmtree(lost / 'var/lib/paxage')
    return [('b', t.mounted('b'), {}), ('c', lost, {})]


PLACES = ('/var', '/etc', '/usr', '/bin')


def live(s, t):
    """The running root: nothing in an ordinary boot, and in maintenance every command under the lock."""
    s.do('sum', 'before', *PLACES)
    for phase in ('ordinary', 'online-v1'):
        s.do('nophase') if phase == 'ordinary' else s.do('phase', phase)
        for verb, args in (('status', []), ('verify', []), ('rescue', []), ('init', s.init), ('install', ['paper=1-1'])):
            s.ask(f'{phase}-{verb}', '/', verb, 1, 'live-root-unsupported', args=args)
    s.do('phase', 'maintenance-v1')
    s.hold('empty-held', '/', 'lock', 'exclusive')
    s.ask('held-init', '/', 'init', 7, LOCK, args=s.init)
    s.do('drop')
    s.do('sum', 'after', *PLACES)
    s.same('unchanged', 'before', 'after')
    s.hold('directory-held', '/', 'claim', 'exclusive')
    s.ask('init', '/', 'init', 0, 'init ok', args=s.init)
    s.do('drop')
    s.show('record', f'/{RECORD}', GOOD)
    s.hold('held', '/', 'lock', 'exclusive')
    s.probe('held-alone', '/', 'lock=busy/busy claim=free/free own=free/free')
    for verb, args in (('status', []), ('verify', []), ('rescue', []), ('install', ['paper=1-1'])):
        s.ask(f'held-{verb}', '/', verb, 7, LOCK, args=args)
    s.do('drop')
    s.hold('shared', '/', 'lock', 'shared')
    s.ask('shared-status', '/', 'status', 0, 'generation 0')
    s.ask('shared-install', '/', 'install', 7, LOCK, args=['paper=1-1'])
    s.do('drop')
    s.ask('install', '/', 'install', 0, 'install ok generation=1', args=['paper=1-1'])
    s.ask('verify', '/', 'verify', 0, 'verify ok')
    s.ask('replace', '/', 'install', 0, 'install ok generation=2', args=['paper=2-1'])
    s.ask('remove', '/', 'remove', 0, 'remove ok generation=3', args=['paper'])
    s.do('remove', f'/{RECORD}')
    s.do('write', f'/{RECORD}')
    s.ask('damaged-status', '/', 'status', 1, 'generation 3', *WARNINGS)
    s.ask('damaged-install', '/', 'install', 1, 'package-state-invalid', args=['paper=1-1'])
    helper = '/usr/lib/pax-recovery/pxg'
    s.do('phase', 'recovering-v1')
    s.ask('recovering-status', '/', 'status', 1, 'live-root-unsupported')
    s.hold('recovering-held', '/', 'lock', 'exclusive')
    s.ask('recovering-busy', '/', 'rescue', 7, LOCK, program=helper)
    s.do('drop')
    s.ask('recovering-damaged', '/', 'rescue', 0, 'rescue: nothing to do', *WARNINGS, program=helper)
    s.do('remove', f'/{RECORD}')
    s.ask('recovering', '/', 'rescue', 0, 'rescue: nothing to do', program=helper, absent=['warning'])
    s.show('record-again', f'/{RECORD}', GOOD)
    return []


def live_reverse(s, t):
    """The running root's own commands stopped under their locks. Both copies are the test-only build here."""
    for path in ('/bin/pxg', '/usr/lib/pax-recovery/pxg'):
        s.do('copy', '/bin/test-pxg', path)
    s.do('phase', 'maintenance-v1')
    s.stop('init', 'init-before-publish', '/', 'init', *s.init, program='/bin/pxg')
    s.probe('init-holds', '/', 'lock=busy/busy claim=free/free own=none/none')
    s.ask('beside-init', '/', 'status', 7, LOCK, how='beside')
    s.resume('init', 'crash', 134)
    s.probe('init-lets-go', '/', 'lock=free/free claim=free/free own=none/none')
    s.show('no-state', '/var/lib/paxage', 'absent')
    s.show('no-record', f'/{RECORD}', 'absent')
    s.ask('init-again', '/', 'init', 0, 'init ok', args=s.init)
    s.stop('install', 'lock', '/', 'install', 'paper=1-1', program='/bin/pxg')
    s.probe('install-holds', '/', 'lock=busy/busy claim=free/free own=busy/busy')
    s.ask('beside-install', '/', 'status', 7, LOCK, how='beside')
    s.resume('install', 'go', 0, 'install ok generation=1')
    s.stop('reader', 'read', '/', 'status', program='/bin/pxg')
    s.probe('reader-holds', '/', 'lock=busy/free claim=free/free own=busy/free')
    s.ask('reader-beside-reader', '/', 'verify', 0, 'verify ok', how='beside')
    s.resume('reader', 'go', 0, 'installed paper 1-1')
    s.probe('all-free', '/', FREE)
    return []


GROUPS = {'proof': proof, 'busy': busy, 'reverse': reverse, 'evidence': evidence, 'live': live, 'live-reverse': live_reverse}
RUNNING = ('live', 'live-reverse', 'boot')


def firmware():
    for s in ('_4M', ''):
        pair = [Path(f'/usr/share/OVMF/OVMF_{x}{s}.fd') for x in ('CODE', 'VARS')]
        if all(p.is_file() for p in pair):
            return pair
    raise ValueError('no OVMF')


def qemu(o, stick, disks, leg, top):
    cmd = ['qemu-system-x86_64', '-machine', 'q35', '-accel', o.accel, '-m', '512M', '-smp', '4', '-no-reboot', '-display',
           'none', '-nic', 'none', '-monitor', 'none', '-serial', f'file:{top / "serial.log"}', '-rtc',
           f'base={RTC},clock=vm', '-device', 'ahci,id=ahci', '-drive', f'file={stick},if=none,id=stick,format=raw,snapshot=on',
           '-device', 'ide-hd,bus=ahci.0,drive=stick,bootindex=0']
    if o.accel == 'kvm':
        cmd += ['-cpu', 'host']
    for i, d in enumerate(disks):
        device = 'virtio-blk-pci' if i < 4 else f'ide-hd,bus=ahci.{i - 3}'
        cmd += ['-drive', f'file={d},if=none,id=d{i},format=raw', '-device', f'{device},drive=d{i}']
    if leg == 'uefi':
        code, plain = firmware()
        shutil.copyfile(plain, top / 'vars.fd')
        cmd += ['-drive', f'if=pflash,format=raw,unit=0,readonly=on,file={code}',
                '-drive', f'if=pflash,format=raw,unit=1,file={top / "vars.fd"}']
    try:
        p = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, timeout=300 if o.accel == 'kvm' else 3000)
        late = p.returncode != 0 and f'qemu exit {p.returncode}: {p.stderr[-300:]!r}'
    except subprocess.TimeoutExpired:
        late = 'the guest did not end'
    log = top / 'serial.log'
    return log.read_text(errors='replace').replace('\r', '') if log.exists() else '', late


def stick_copy(o):
    """One copy for all guests, without the live system's archive: each guest gets its own menu, and writes nothing."""
    stick = o.out / 'stick.img'
    if not stick.exists():
        run('cp', '--sparse=always', o.stick, stick)
        stick.chmod(0o600)
        run('mdel', '-i', f'{stick}@@2097152', '::/boot/initramfs.cpio')
    return stick


def scripted(o, ct, repo, v, trees, guest, group, session, fs, leg):
    tag = f'{session}-{fs}-{leg} {group}'
    top = o.out / f'{group}-{session}-{fs}-{leg}'
    top.mkdir()
    s = Script(repo, ct, fs)
    others = GROUPS[group](s, trees)
    script = '\n'.join(s.lines) + '\n'
    system = trees.system('a', guest, script)
    disks = []
    for name, tree, more in [('a', system, {}), *others]:
        disks.append(top / f'{name}.img')
        disk(v, disks[-1], name, tree, fs, **more)
        shutil.rmtree(tree)
    stick, conf, module = stick_copy(o), top / 'limine.conf', ''
    fat = f'{stick}@@2097152'
    line = f'root=/dev/vda2 rootfstype={fs} rw quiet init=/guest pax.maintenance=pxg'
    if session == 'rescue':
        memory = trees.fresh()
        for d in ('bin', 'dev', 'proc', 'sys', 'tmp', 'mnt', 'run', 'etc', 'checks'):
            (memory / d).mkdir()
        programs(ct, memory, guest, script)
        archive(memory, top / 'rows.cpio')
        shutil.rmtree(memory)
        run('mcopy', '-o', '-i', fat, top / 'rows.cpio', '::/boot/rows.cpio')
        module, line = '    module_path: boot():/boot/rows.cpio\n', 'quiet'
    conf.write_text(f'timeout: 0\n\n/Rows\n    protocol: limine\n    path: boot():/boot/pax\n{module}    cmdline: {line}\n')
    run('mcopy', '-o', '-i', fat, conf, '::/boot/limine/limine.conf')
    text, late = qemu(o, stick, disks, leg, top)
    said = Said(text)
    for row, check in s.checks:
        say(f'{tag} {row}', *check(said))
    whole = 'SCRIPT end' in said.all and not late and not said.trouble and 'PANIC' not in text
    say(f'{tag} whole-run', whole, f'{late or ""} {said.trouble} {text[-300:]!r}')
    for p in (*disks, top / 'rows.cpio', top / 'vars.fd'):
        p.unlink(missing_ok=True)


# ------------------------------------------------------------------ PAX's own init

ITOA = './0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz'


def hashed(password):
    """crypt(5)'s $7$ form at N = 2^14, r = 8, p = 1."""
    salt = ''.join(secrets.choice(ITOA) for _ in range(22))
    raw = hashlib.scrypt(password.encode(), salt=salt.encode(), n=2 ** 14, r=8, p=1, dklen=32)
    out = ''
    for i in range(0, 32, 3):
        chunk = raw[i:i + 3]
        value = int.from_bytes(chunk, 'little')
        out += ''.join(ITOA[value >> 6 * k & 63] for k in range(len(chunk) + 1))
    return f'$7$C6..../....{salt}${out}'


def booted(o, ct, repo, v, trees, fs, leg):
    """Maintenance enrolls and changes a marked system, an ordinary start reaches login, and so does one whose record of
    package set-up was damaged in between."""
    tag, top = f'installed-{fs}-{leg} boot', o.out / f'boot-{fs}-{leg}'
    top.mkdir()
    spec = importlib.util.spec_from_file_location('pax_init', o.pax / 'tests/mpx5-init.d/rows.py')
    rows = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rows)
    rows.ARGS = SimpleNamespace(leg=leg, accel=o.accel)
    password = secrets.token_hex(16)
    root = trees.system('a', None, None)
    for name in ('init', 'login'):
        shutil.copyfile(o.bin / name, root / 'bin' / name)
        (root / 'bin' / name).chmod(0o755)
    (root / 'var/run').mkdir()
    (root / 'etc/pax-run').write_text('/bin/login\n')
    (root / 'etc/passwd').write_text('root:x:0:0:root:/root:/bin/sh\n')
    (root / 'etc/group').write_text('root:x:0:\n')
    FX['put'](root / 'etc/shadow', f'root:{hashed(password)}:20000:0:99999:7:::\n'.encode())
    img, part = top / 'a.img', top / 'a.part'
    disk(v, img, 'a', root, fs)
    shutil.rmtree(root)
    shim = top / 'qemu'
    shim.write_text('#!/usr/bin/env python3\nimport os,sys\na=sys.argv[1:]\n'
                    f'if "-machine" in a: a.extend(["-rtc", "base={RTC},clock=vm"])\n'
                    'os.execvp("qemu-system-x86_64", ["qemu-system-x86_64", *a])\n')
    shim.chmod(0o700)

    def start(name, words, session):
        out = top / name
        out.mkdir()
        conf = out / 'boot.conf'
        conf.write_text('timeout: 0\nquiet: yes\n/PAX\n    protocol: limine\n    path: boot():/boot/pax\n'
                        f'    cmdline: quiet root=/dev/vda2 rootfstype={fs} rw{words}\n')
        run(o.pax / 'tools/mkimage', '--conf', conf, o.elf, out / 'boot.iso')
        with patch.dict(os.environ, PAX_QEMU=str(shim)):
            con = rows.Console(out, out / 'boot.iso', img)
        try:
            result = session(con)
        finally:
            con.quit()
            log = out / 'serial.log'
            data = log.read_bytes()
            log.write_bytes(data.replace(password.encode(), b'[removed]'))
            (out / 'boot.iso').unlink()
        text = G['normalized'](data)
        need('PANIC' not in text and re.search(rf'^root: .* on /: {fs}, read-write', text, re.M), f'{name}: wrong root')
        return result, text

    def offline(change):
        """The stopped disk's root partition: its journal replayed, changed, checked and put back."""
        out_of(img, part)
        run('e2fsck', '-fy', part, codes=(0, 1))
        answer = change()
        run('e2fsck', '-fn', part)
        into(part, img)
        part.unlink()
        return answer

    def ordinary(con):
        con.wait(G['LOGIN'] + '|' + G['RESCUE'], 120)

    def order(text, *want):
        at = [text.find(w) for w in (*want, G['LOGIN'])]
        return min(at) >= 0 and at == sorted(at) and G['RESCUE'] not in text, \
            f'wanted {want} and then login: ' + repr([x for x in text.splitlines() if x.startswith(
                ('rescue', 'paxage', 'warning', 'init: package', 'Recovery', 'pax login'))])
    answers, _ = start('maintenance', ' pax.maintenance=pxg', lambda con: G['enroll'](con, repo, password))
    for name, ok, why in answers:
        say(f'{tag} maintenance-{name.lower()}', ok, why)
    _, text = start('ordinary', '', ordinary)
    say(f'{tag} ordinary-start', *order(text, 'rescue: nothing to do', 'init: package recovery complete'))
    say(f'{tag} ordinary-start-is-quiet', 'package-state' not in text, 'a warning about the record')
    record = offline(lambda: (run('debugfs', '-R', f'stat /{RECORD}', part), run('debugfs', '-R', f'cat /{RECORD}', part)))
    say(f'{tag} recorded', record[1] == b'pax-package-state 1\ninitialized\n' and b'Mode:  0644' in record[0], f'{record}')

    def damage():
        bad = top / 'damaged.record'
        bad.write_bytes(b'damaged\n')
        if record[1]:
            run('debugfs', '-w', '-R', f'rm /{RECORD}', part)
        run('debugfs', '-w', '-R', f'write {bad} /{RECORD}', part)
        need(run('debugfs', '-R', f'cat /{RECORD}', part) == b'damaged\n', 'the record was not replaced')
    offline(damage)
    _, text = start('damaged', '', ordinary)
    say(f'{tag} damaged-start', *order(text, *sorted(WARNINGS, key=text.find), 'init: package recovery complete'))
    img.unlink()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('stick', 'out', 'pax', 'bin', 'elf'):
        p.add_argument('--' + name, type=Path, required=name in ('stick', 'out'))
    p.add_argument('--group', action='append', choices=[*GROUPS, 'boot'])
    p.add_argument('--session', default='installed,rescue')
    p.add_argument('--fs', default='ext3,ext4')
    p.add_argument('--leg', default='bios,uefi')
    p.add_argument('--accel', default='kvm')
    o = p.parse_args()
    need(os.geteuid() == 0, 'requires an isolated container and its root')
    o.out = o.out.resolve()
    o.out.mkdir(parents=True)
    os.umask(0o022)
    ct = FX['transactions']()
    ct.BIN, ct.FPBIN = ROOT / 'target/static/paxage', ROOT / 'target/static/paxage-failpoint'
    repo = FX['publish'](ct, o.out)
    work = o.out / 'trees'
    work.mkdir()
    trees, v, guest = Trees(ct, repo, work), tables(), o.out / 'guest'
    run('cc', '-static', '-Wall', '-Wextra', '-Werror', '-Wno-format-truncation', '-O1', '-o', guest, HERE / 'target-lock.c')
    for group in o.group or [*GROUPS, 'boot']:
        for session in o.session.split(','):
            if session == 'rescue' and group in RUNNING:
                continue
            for fs in o.fs.split(','):
                for leg in o.leg.split(','):
                    try:
                        if group == 'boot':
                            booted(o, ct, repo, v, trees, fs, leg)
                        else:
                            scripted(o, ct, repo, v, trees, guest, group, session, fs, leg)
                    except (OSError, ValueError, subprocess.SubprocessError) as e:
                        say(f'{session}-{fs}-{leg} {group} setup', False, f'{type(e).__name__} {e}')
    print(f'target-lock guest rows: {failed} failed', flush=True)
    return int(bool(failed))


if __name__ == '__main__':
    sys.exit(main())
