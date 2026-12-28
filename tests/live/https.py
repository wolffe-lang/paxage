#!/usr/bin/env python3
"""Installed-root HTTPS tests. Linux/KVM in a loopback-only network namespace.

Only the public image pin enters the enrollment tests. Successful transfers
start from separately constructed state bound to a private test repository;
no runtime or build-time switch can substitute a test pin for the real one.
"""
import argparse
from contextlib import contextmanager
import importlib.util
import json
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
G = runpy.run_path(str(HERE / 'guest.py'))
F = G['FX']
TLS = runpy.run_path(str(HERE.parents[1] / 'tools/fetch-fixture'))
BASE = F['OFFICIAL']
PIN = '/usr/share/paxage/pax.root.json'
DIGEST = 'c770e228533144c436ae8e5ee8d62de0a74f56c5bf9e7aade0259701b7b2b0f3'
INIT = 'init --repo ' + BASE + ' --pinned-root ' + PIN + ' --arch x86_64 --slot default'
INSTALL = 'install paper=1-1'
REFUSALS = {'bad-pin': 'live-root-anchor', 'linked-pin': 'live-root-anchor',
            'writable-pin': 'live-root-anchor', 'other-pin': 'live-root-anchor',
            'expired-pin': 'expired-root', 'wrong-clock': 'clock-before-build',
            'override-clock': 'live-root-clock', 'override-ca': 'live-root-repository',
            'other-origin': 'live-root-repository'}
CASES = ['enroll', *REFUSALS, 'install', 'drop', 'stale', 'replay', 'wrong-peer', 'altered', 'policy', 'pinned-override', 'unsafe-ca',
         'bystander', 'held', 'new-dep', 'named-bare', 'named-exact', 'reason',
         'u-all-explicit', 'u-named-explicit', 'u-named-replace', 'u-held-whole-refuses',
         'u-one', 'u-new-dep', 'u-held', 'u-noop', 'u-not-installed', 'u-provided', 'u-reason',
         'u-no-downgrade', 'u-all', 'u-all-atomic', 'u-all-dry', 'u-all-idle', 'u-bare', 'u-reboot',
         'u-several', 'u-mixed', 'u-all-replace', 'k-upgrade', 'k-all', 'k-first', 'k-remove', 'k-other']
RTC = {'expired-pin': '2027-11-25', 'wrong-clock': '2026-01-01', 'stale': '2026-12-16'}
# A live install changes only what it was asked to. A real install from the first
# snapshot makes generation 1; the case's command then runs against a second
# snapshot with newer versions and new packages. Each entry: command, exit,
# receipt, generation, packages afterwards (name: version, reason), payloads fetched.
PAPER_FIRST = ('install paper=1-1', {'paper': ('1-1', 'explicit')}, ['paper-1-1'])
FIRST = {'reason': ('install pad', {'felt': ('1-1', 'dependency'), 'pad': ('1-1', 'explicit')}, ['felt-1-1', 'pad-1-1'])}
HOLD = {
    'bystander': ('install ink=1-1', 0, 'install ok generation=2', 2,
                  {'ink': ('1-1', 'explicit'), 'paper': ('1-1', 'explicit')}, ['ink-1-1']),
    'held': ('install ink=1-2', 1, 'paxage: live-root-held paper', 1, {'paper': ('1-1', 'explicit')}, []),
    'new-dep': ('install quill', 0, 'install ok generation=2', 2,
                {'nib': ('1-1', 'dependency'), 'paper': ('1-1', 'explicit'), 'quill': ('1-1', 'explicit')},
                ['nib-1-1', 'quill-1-1']),
    'named-bare': ('install paper', 0, 'install ok nothing to do', 1, {'paper': ('1-1', 'explicit')}, []),
    'named-exact': ('install paper=1-2', 0, 'install ok generation=2', 2, {'paper': ('1-2', 'explicit')},
                    ['paper-1-2']),
    'reason': ('install felt', 0, 'install ok generation=2', 2,
               {'felt': ('1-1', 'explicit'), 'pad': ('1-1', 'explicit')}, []),
}
# Not run by default: the row for a client that refuses every version change of an
# installed name under install.
ALTERNATE = {'named-exact-refused': ('install paper=1-2', 1, 'paxage: live-root-held paper', 1,
                                     {'paper': ('1-1', 'explicit')}, [])}
# Upgrade on the live root. A real install from the first upgrade snapshot makes
# generation 1; the case's steps then run against the second. Each step: command,
# exit, receipt (a pattern when it starts with ^), generation, packages afterwards,
# payloads fetched (None: not pinned), lines that must also appear, and flags:
# quiet (no request at all), alter (the paper-1-2 payload is served altered).
WHOLE = 'upgrade all'
USAGE = 'paxage: live-root-upgrade-usage: upgrade NAME... or upgrade all'
OLD = {'ink': ('1-1', 'explicit'), 'paper': ('1-1', 'explicit')}
NEW = {'ink': ('1-2', 'explicit'), 'paper': ('1-2', 'explicit')}
UFIRST = {'u-new-dep': ('install brush=1-1', {'brush': ('1-1', 'explicit')}, ['brush-1-1']),
          'u-held': ('install easel=1-1 pad', {'easel': ('1-1', 'explicit'), 'felt': ('1-1', 'dependency'),
                                               'pad': ('1-1', 'explicit')}, ['easel-1-1', 'felt-1-1', 'pad-1-1']),
          'u-noop': ('install lamp', {'lamp': ('1-1', 'explicit')}, ['lamp-1-1']),
          'u-provided': ('install slate', {'slate': ('1-1', 'explicit')}, ['slate-1-1']),
          'u-reason': ('install pad', {'felt': ('1-1', 'dependency'), 'pad': ('1-1', 'explicit')}, ['felt-1-1', 'pad-1-1']),
          'u-no-downgrade': ('install chart=1-1', {'chart': ('1-1', 'explicit')}, ['chart-1-1']),
          'u-all-replace': ('install loom=1-1', {'loom': ('1-1', 'explicit'), 'spool': ('1-1', 'dependency')},
                            ['loom-1-1', 'spool-1-1']),
          'u-all-explicit': ('install loom=1-1 spool', {'loom': ('1-1', 'explicit'), 'spool': ('1-1', 'explicit')},
                             ['loom-1-1', 'spool-1-1']),
          'u-held-whole-refuses': ('install easel=1-1 pad loom=1-1 spool',
                                   {'easel': ('1-1', 'explicit'), 'felt': ('1-1', 'dependency'),
                                    'loom': ('1-1', 'explicit'), 'pad': ('1-1', 'explicit'),
                                    'spool': ('1-1', 'explicit')},
                                   ['easel-1-1', 'felt-1-1', 'loom-1-1', 'pad-1-1', 'spool-1-1'])}
UFIRST['u-named-explicit'] = UFIRST['u-all-explicit']
UFIRST['u-named-replace'] = UFIRST['u-all-replace']
U_FIRST = ('install paper=1-1 ink=1-1', OLD, ['ink-1-1', 'paper-1-1'])


def step(command, code, receipt, generation, packages, fetched=None, also=(), quiet=False, alter=False, never=()):
    return SimpleNamespace(command=command, code=code, receipt=receipt, generation=generation, packages=packages,
                           fetched=fetched, also=also, quiet=quiet, alter=alter, never=never)


ALL_OK = step(WHOLE, 0, 'upgrade ok generation=2', 2, NEW, ['ink-1-2', 'paper-1-2'])
# The kernel package over HTTPS (R-1221-kernel-https). K1 refuses a first kernel install over HTTPS, so every case
# but k-first starts from a generation 1 the host writes, holding pax-kernel 1-1 (and quill 1-1 for k-all). Each
# entry: command, exit, receipt, generation and packages afterwards, payloads fetched, packages already installed.
KERNEL_ONE = {'pax-kernel': ('1-1', 'explicit')}
KERNEL = {
    'k-upgrade': ('upgrade pax-kernel', 0, 'upgrade ok generation=2', 2, {'pax-kernel': ('2-1', 'explicit')},
                  ['pax-kernel-2-1'], ['pax-kernel']),
    'k-all': ('upgrade all', 0, 'upgrade ok generation=2', 2,
              {'pax-kernel': ('2-1', 'explicit'), 'quill': ('1-2', 'explicit')}, ['pax-kernel-2-1', 'quill-1-2'],
              ['pax-kernel', 'quill']),
    'k-first': ('install pax-kernel', 1, 'paxage: live-root-policy usr/lib/pax', 0, {}, [], []),
    'k-remove': ('remove pax-kernel', 1, 'paxage: live-root-policy usr/lib/pax/kernel/1-1/pax', 1, KERNEL_ONE, [],
                 ['pax-kernel']),
    'k-other': ('install rogue', 1, 'paxage: live-root-policy usr/lib/pax/kernel/9-9', 1, KERNEL_ONE, [],
                ['pax-kernel']),
}
UPGRADE = {
    'u-one': [step('upgrade paper', 0, 'upgrade ok generation=2', 2,
                   {'ink': ('1-1', 'explicit'), 'paper': ('1-2', 'explicit')}, ['paper-1-2'])],
    'u-new-dep': [step('upgrade brush', 0, 'upgrade ok generation=2', 2,
                       {'brush': ('1-2', 'explicit'), 'glue': ('1-1', 'dependency')}, ['brush-1-2', 'glue-1-1'])],
    'u-held': [step('upgrade easel', 1, 'paxage: live-root-held felt', 1, UFIRST['u-held'][1], [],
                    also=('upgrade all would move felt too',))],
    'u-noop': [step('upgrade lamp', 0, 'upgrade ok nothing to do', 1, UFIRST['u-noop'][1], [])],
    'u-not-installed': [step('upgrade lamp', 1, 'paxage: not-installed lamp', 1, OLD, [], quiet=True)],
    'u-provided': [step('upgrade chalk', 1, 'paxage: not-installed chalk', 1, UFIRST['u-provided'][1], [], quiet=True)],
    'u-reason': [step('upgrade felt', 0, 'upgrade ok generation=2', 2,
                      {'felt': ('1-2', 'dependency'), 'pad': ('1-1', 'explicit')}, ['felt-1-2'])],
    'u-no-downgrade': [step('upgrade chart', 0, 'upgrade ok nothing to do', 1, UFIRST['u-no-downgrade'][1], [])],
    'u-all': [ALL_OK],
    'u-all-atomic': [step(WHOLE, 1, 'paxage: target-hash', 1, OLD, alter=True), step(WHOLE, 0, 'upgrade ok generation=2', 2, NEW)],
    'u-all-dry': [step(WHOLE + ' --dry-run', 0, r'^upgrade dry-run: \d+ operations, generation 2 not written$', 1, OLD, []),
                  ALL_OK],
    'u-all-idle': [ALL_OK, step(WHOLE, 0, 'upgrade ok nothing to do', 2, NEW, [])],
    'u-bare': [step('upgrade', 2, USAGE, 1, OLD, [], quiet=True)],
    'u-several': [step('upgrade paper ink', 0, 'upgrade ok generation=2', 2, NEW, ['ink-1-2', 'paper-1-2'])],
    'u-mixed': [step(WHOLE + ' paper', 2, USAGE, 1, OLD, [], quiet=True)],
    'u-all-replace': [step(WHOLE, 1, 'paxage: live-root-held spool', 1, UFIRST['u-all-replace'][1], [],
                           also=('reel replaces spool',))],
    # spool installed explicitly: the plan keeps it, and a second solve finds the replacement to name.
    'u-all-explicit': [step(WHOLE, 1, 'paxage: live-root-held spool', 1, UFIRST['u-all-explicit'][1], [],
                            also=('reel replaces spool',))],
    'u-named-explicit': [step('upgrade loom', 1, 'paxage: live-root-held spool', 1, UFIRST['u-named-explicit'][1],
                              [], also=('reel replaces spool',))],
    # No advice that points at upgrade all, which would refuse the replacement too.
    'u-named-replace': [step('upgrade loom', 1, 'paxage: live-root-held spool', 1, UFIRST['u-named-replace'][1], [],
                             also=('reel replaces spool',), never=('upgrade all would move',))],
    'u-held-whole-refuses': [step('upgrade easel', 1, 'paxage: live-root-held felt', 1,
                                  UFIRST['u-held-whole-refuses'][1], [], never=('upgrade all would move',))],
    'u-reboot': [ALL_OK],
}
# `all` is reserved on the live root: a package named all is reached by install all=VERSION.
need = G['need']


def empty_state(repo, root, trust):
    """Publish a fixture DB and test-only public trust, never sign in the guest."""
    state, cache = root / F['STATE'], root / F['CACHE']
    for path in (state, state / 'generations', state / 'generations/0', state / 'generations/0/manifests',
                 state / 'transactions', cache, cache / '.part', cache / 'objects', cache / 'objects/sha256'):
        path.mkdir(mode=0o700, parents=True)
    db = F['database'](repo, 0, 'privileged', BASE)
    F['put'](state / 'lock', b'')
    F['put'](state / 'current', F['pointer'](0, db))
    F['put'](state / 'generations/0/db.pxg', db, 0o644)
    shutil.copytree(trust, state / 'trust')
    need(not list(root.rglob('*.key')), 'non-public fixture input')


def prepare(root, args, repo, case, ca, trust):
    pin = root / PIN[1:]
    pin.parent.mkdir(parents=True)
    data = (args.pax / 'user/paxage-root/1.root.json').read_bytes()
    need(len(data) == 2305 and F['sha'](data) == DIGEST, 'image pin mismatch')
    F['put'](pin, data, 0o644)
    if case == 'bad-pin':
        # A structurally valid self-signed root is not the image anchor.
        F['put'](pin, repo.pinned.read_bytes(), 0o644)
    if case == 'linked-pin':
        os.link(pin, root / 'checks/alias')
    if case == 'writable-pin':
        pin.chmod(0o666)
    if case == 'other-pin':
        F['put'](root / 'checks/other', data, 0o644)
    if case not in REFUSALS:
        (root / 'etc/ssl/certs').mkdir(parents=True)
        F['put'](root / 'etc/ssl/certs/ca-roots.der', ca.der.read_bytes(), 0o644)
        if case == 'unsafe-ca':
            (root / 'etc/ssl/certs/ca-roots.der').chmod(0o666)
        (root / 'etc/hosts').write_text('10.0.2.100 pkg.lupp.us\n')
        (root / 'etc/pax-net').write_text('static 10.0.2.15/24 gateway 10.0.2.2\n')
        if case in KERNEL and KERNEL[case][6]:
            kernel_state(repo, root, trust, KERNEL[case][6])
        elif case != 'enroll':
            empty_state(repo, root, trust)


@contextmanager
def machine(top, case, port, network=True, more=(), time='T01:00:00'):
    # qemu-run takes an executable through PAX_QEMU. Add the clock and a
    # restricted, single-destination forward only to the actual boot.
    relay = HERE / 'relay.py'
    need(re.fullmatch(r'[-a-zA-Z0-9_./]+', str(relay)), 'use a plain absolute test path')
    extra = ['-rtc', 'base=' + RTC.get(case, '2026-12-13') + time + ',clock=vm']
    if case not in REFUSALS and network:
        extra += ['-netdev', 'user,id=testnet,restrict=on,guestfwd=tcp:10.0.2.100:443-cmd:'
                  f'python3 -I {relay} {port}', '-device', 'virtio-net-pci,netdev=testnet']
    extra += more
    shim = top / 'qemu'
    shim.write_text('#!/usr/bin/env python3\nimport os,sys\na=sys.argv[1:]\n'
                    f'if "-machine" in a: a.extend({extra!r})\n'
                    'os.execvp("qemu-system-x86_64", ["qemu-system-x86_64", *a])\n')
    shim.chmod(0o700)
    with patch.dict(os.environ, PAX_QEMU=str(shim)):
        yield


def expect(con, line, code, receipt):
    actual, lines = G['command'](con, line, timeout=240)
    hits = [s for s in lines if s == receipt or (receipt.endswith(':') and s.startswith(receipt + ' '))]
    need(actual == code and len(hits) == 1, f'expected {code} {receipt}, got {actual} {lines[-6:]}')


def status(con, installed=False):
    code, lines = G['command'](con, 'status --json')
    reports = [json.loads(s) for s in lines if s.startswith('{')]
    packages = [{'name': 'paper', 'version': '1-1', 'arch': 'x86_64', 'slot': 'default',
                 'reason': 'explicit'}] if installed else []
    need(code == 0 and len(reports) == 1 and reports[0].get('generation') == int(installed)
         and reports[0].get('pending') == '' and reports[0].get('ownership') == 'privileged'
         and reports[0].get('packages') == packages, 'unexpected installed state')
    expect(con, 'verify', 0, 'verify ok')


def report(con):
    """The generation and the installed set as name: (version, reason)."""
    code, lines = G['command'](con, 'status --json')
    reports = [json.loads(s) for s in lines if s.startswith('{')]
    need(code == 0 and len(reports) == 1 and reports[0].get('pending') == ''
         and reports[0].get('ownership') == 'privileged', 'unexpected status')
    packages = reports[0].get('packages', [])
    need(all(p.get('arch') == 'x86_64' and p.get('slot') == 'default' for p in packages), 'unexpected identity')
    return reports[0].get('generation'), {p['name']: (p['version'], p['reason']) for p in packages}


def payloads(server, start):
    """NAME-VERSION of every payload requested since log entry start."""
    with server.lock:
        log = list(server.log[start:])
    tail = '.payload.tar'
    return sorted(p.rsplit('/', 1)[-1].split('.', 1)[1][:-len(tail)] for p in log if p.endswith(tail))


def held(con, case, server, newer):
    command, packages, fetched = FIRST.get(case, PAPER_FIRST)
    start = len(server.log)
    expect(con, command, 0, 'install ok generation=1')
    moved = payloads(server, start)
    state = report(con)
    need(state == (1, packages) and moved == fetched, f'unexpected first install {state} {moved}')
    server.docroot = newer
    command, code, receipt, generation, packages, fetched = {**HOLD, **ALTERNATE}[case]
    start = len(server.log)
    expect(con, command, code, receipt)
    moved = payloads(server, start)
    state = report(con)
    need(state == (generation, packages), f'unexpected packages {state}')
    need(moved == fetched, f'unexpected payloads {moved}')
    expect(con, 'verify', 0, 'verify ok')


def upgraded(con, case, server, newer):
    command, packages, fetched = UFIRST.get(case, U_FIRST)
    start = len(server.log)
    expect(con, command, 0, 'install ok generation=1')
    moved = payloads(server, start)
    state = report(con)
    need(state == (1, packages) and moved == fetched, f'unexpected first install {state} {moved}')
    server.docroot = newer
    altered = '/pax/targets/' + next((newer / 'pax/targets').glob('*.paper-1-2.payload.tar')).name
    for s in UPGRADE[case]:
        start, dials = len(server.log), server.connections
        if s.alter:
            server.rules[altered] = {'kind': 'altered'}
        try:
            code, lines = G['command'](con, s.command, timeout=240)
        finally:
            server.rules.clear()
        pattern = s.receipt if s.receipt.startswith('^') else '^' + re.escape(s.receipt) + '$'
        hits = [line for line in lines if re.match(pattern, line)]
        need(code == s.code and len(hits) == 1, f'{s.command}: expected {s.code} {s.receipt}, got {code} {lines[-6:]}')
        for text in s.also:
            need(any(text in line for line in lines if line != s.command), f'{s.command}: no line with {text!r}')
        for text in s.never:
            need(not any(text in line for line in lines if line != s.command), f'{s.command}: a line with {text!r}')
        state = report(con)
        need(state == (s.generation, s.packages), f'{s.command}: unexpected packages {state}')
        moved = payloads(server, start)
        need(s.fetched is None or moved == s.fetched, f'{s.command}: unexpected payloads {moved}')
        need(not s.quiet or (len(server.log) == start and server.connections == dials),
             f'{s.command}: requests before refusal')
        expect(con, 'verify', 0, 'verify ok')


def reboot(top, iso, disk, password, console, case, port, server, packages):
    """The same disk with no network device: recovery is idle, the set is kept, verify passes."""
    again = top / 'reboot'
    again.mkdir()
    start = len(server.log)
    with machine(again, case, port, network=False):
        con = console(again, iso, disk)
        try:
            need(con.wait('Maintenance root password: ', 90), 'no authentication after reboot')
            need('rescue: nothing to do' in G['normalized'](con.seen), 'recovery was not idle')
            con.type(password)
            need(con.wait(G['MAINT'], 60), 'no maintenance prompt after reboot')
            need(report(con) == packages, 'installed set changed across reboot')
            expect(con, 'verify', 0, 'verify ok')
        finally:
            con.quit()
            log = again / 'serial.log'
            data = log.read_bytes()
            if password.encode() in data:
                log.write_bytes(data.replace(password.encode(), b'[removed]'))
                raise ValueError('unexpected input echo')
    need(len(server.log) == start, 'requests during the offline reboot')


def kernel_universe(ct):
    """pax-kernel and quill at 1-1, then pax-kernel 2-1, quill 1-2 and rogue, whose one file is a second kernel."""
    def kernel(version):
        return ct.Package('pax-kernel', version,
                          {f'usr/lib/pax/kernel/{version}/pax': ('file', 0o644, f'pax kernel {version}\n'.encode())})

    def quill(version):
        return ct.Package('quill', version, {'quill.txt': ('file', 0o644, f'quill {version}\n'.encode())})
    rogue = ct.Package('rogue', '1-1', {'usr/lib/pax/kernel/9-9/pax': ('file', 0o644, b'rogue kernel\n')})
    return [kernel('1-1'), quill('1-1')], [kernel('2-1'), quill('1-2'), rogue]


def kernel_state(repo, root, trust, names):
    """Generation 1 holding NAMES at 1-1 with their files, written as the offline rows write paper's."""
    empty_state(repo, root, trust)
    state = root / F['STATE']
    built = {n: repo.built[(n, '1-1')][0].read_bytes() for n in names}
    rows = ', '.join(f'installed {{ name: "{n}", version: "1-1", arch: "x86_64", slot: "default", '
                     f'reason: "explicit", manifest: "{F["sha"](m)}" }}' for n, m in sorted(built.items()))
    db = (f'database {{ schema: 1, features: [], generation: 1, transaction: "t1", arch: "x86_64", '
          f'slot: "default", repository: "{BASE}", ownership: "privileged", packages: [{rows}], baselines: [], '
          'residuals: [], proposals: [], accounts: [], directories: [], pending: [] }\n').encode()
    g = state / 'generations/1'
    g.mkdir(mode=0o755)
    (g / 'manifests').mkdir(mode=0o700)
    F['put'](g / 'db.pxg', db, 0o644)
    for m in built.values():
        F['put'](g / 'manifests' / F['sha'](m), m, 0o644)
    F['put'](state / 'current', F['pointer'](1, db))
    if 'pax-kernel' in names:
        for d in ('usr/lib/pax', 'usr/lib/pax/kernel', 'usr/lib/pax/kernel/1-1'):
            (root / d).mkdir(mode=0o755)
            (root / d).chmod(0o755)
        F['put'](root / 'usr/lib/pax/kernel/1-1/pax', b'pax kernel 1-1\n', 0o644)
    if 'quill' in names:
        F['put'](root / 'quill.txt', b'quill 1-1\n', 0o644)


def kernel_case(con, case, server):
    command, code, receipt, generation, packages, fetched, _first = KERNEL[case]
    start, dials = len(server.log), server.connections
    expect(con, command, code, receipt)
    state = report(con)
    need(state == (generation, packages), f'{command}: unexpected packages {state}')
    moved = payloads(server, start)
    need(moved == fetched, f'{command}: unexpected payloads {moved}')
    if case == 'k-remove':
        need(server.connections == dials, f'{command}: dialled the repository')
    expect(con, 'verify', 0, 'verify ok')


def upgrade_universe(ct):
    """The first and second snapshots of the upgrade cases. Shared name-versions are the held cases' own.

    No case here has a newer version the client cannot read: every client refuses to pack or publish a
    manifest with a feature it does not know, and only the test-only executable can forget one, which the
    live root refuses. The held-back line is covered by the U-unread rows of tools/check-transactions."""
    def pkg(name, version, *requires, **kw):
        return ct.Package(name, version, {name + '.txt': ('file', 0o644, f'{name} {version}\n'.encode())},
                          requires=list(requires), **kw)
    paper = ct.Package('paper', '1-1', {'paper.txt': ('file', 0o644, F['PAPER'])})
    first = [paper, pkg('ink', '1-1'), pkg('pad', '1-1', ct.dep('felt')), pkg('felt', '1-1'), pkg('easel', '1-1'),
             pkg('brush', '1-1'), pkg('slate', '1-1', provides=[('chalk', '1-1')]), pkg('lamp', '1-1'),
             pkg('chart', '1-1'), pkg('loom', '1-1', ct.dep('spool')), pkg('spool', '1-1')]
    second = [p for p in first if (p.name, p.version) != ('chart', '1-1')] + [
        pkg('paper', '1-2'), pkg('ink', '1-2', ct.dep('paper', '>=', '1-2')), pkg('felt', '1-2'),
        pkg('easel', '1-2', ct.dep('felt', '>=', '1-2')), pkg('brush', '1-2', ct.dep('glue')), pkg('glue', '1-1'),
        pkg('chart', '0.9-1'),
        pkg('loom', '1-2', ct.dep('reel')), pkg('reel', '1-1', replaces=[ct.dep('spool')])]
    return first, second


def held_universe(ct):
    """The first and second snapshots of the held cases, signed on the host only."""
    def pkg(name, version, *requires):
        return ct.Package(name, version, {name + '.txt': ('file', 0o644, f'{name} {version}\n'.encode())},
                          requires=list(requires))
    paper = ct.Package('paper', '1-1', {'paper.txt': ('file', 0o644, F['PAPER'])})
    first = [paper, pkg('pad', '1-1', ct.dep('felt')), pkg('felt', '1-1')]
    second = first + [pkg('paper', '1-2'), pkg('ink', '1-1'), pkg('ink', '1-2', ct.dep('paper', '>=', '1-2')),
                      pkg('quill', '1-1', ct.dep('nib')), pkg('nib', '1-1')]
    return first, second


def snapshot(repo, dest):
    shutil.copytree(repo.repo, dest)
    need(not list(dest.rglob('*.key')), 'private input in a snapshot')
    return dest


def session(con, password, case, server, payload, old_timestamp, newer=None):
    need(con.wait('Maintenance root password: ', 60), 'no authentication')
    con.type(password)
    need(con.wait(G['MAINT'], 60), 'no maintenance prompt')
    if case in REFUSALS:
        command = {'other-pin': INIT.replace(PIN, '/checks/other'),
                   'override-clock': INIT + ' --now ' + F['NOW'],
                   'override-ca': INIT + ' --tls-roots /checks/other',
                   'other-origin': INIT.replace(BASE, BASE + 'other/')}.get(case, INIT)
        expect(con, command, 1, 'paxage: ' + REFUSALS[case] + (':' if case == 'wrong-clock' else ''))
        expect(con, 'status --json', 1,
               'paxage: pending-unreadable var/lib/paxage/transactions (absent: var/lib/paxage)')
        need(server.connections == 0, 'unexpected network during refusal')
        return
    if case == 'enroll':
        expect(con, INIT, 0, 'init ok')
        status(con)
        need(server.connections == 0, 'enrollment contacted repository')
        expect(con, INSTALL, 1, 'paxage: update: timestamp: signature-threshold')
        need(server.count('/metadata/timestamp.json') == 1, 'no signed test timestamp')
        status(con)
        return
    if case in HOLD or case in ALTERNATE:
        held(con, case, server, newer)
        return
    if case in UPGRADE:
        upgraded(con, case, server, newer)
        return
    if case in KERNEL:
        kernel_case(con, case, server)
        return
    if case in ('unsafe-ca', 'pinned-override'):
        if case == 'unsafe-ca':
            expect(con, INSTALL, 1, 'paxage: live-root-state etc/ssl/certs/ca-roots.der')
        else:
            expect(con, INSTALL + ' --pinned-root ' + PIN, 1, 'paxage: live-root-repository')
        status(con)
        need(server.connections == 0, 'unexpected dial before admission')
        return
    if case == 'policy':
        expect(con, 'install net-policy', 1, 'paxage: live-root-policy etc/ssl/forbidden')
        status(con)
        need(server.count('.net-policy-1-1.manifest') == 1 and not server.count('.payload.tar'),
             'policy must reject after manifest and before payload')
        return
    if case == 'replay':
        expect(con, INSTALL + ' --dry-run', 0, 'install dry-run: 1 operations, generation 1 not written')
        status(con)
        (server.docroot / 'pax/metadata/timestamp.json').write_bytes(old_timestamp)
    if case in ('drop', 'altered'):
        server.rules[payload] = {'kind': 'short' if case == 'drop' else 'altered'}
    error = {'drop': 'target-length', 'altered': 'target-hash',
             'stale': 'update: timestamp: expired-timestamp',
             'replay': 'update: timestamp: rollback-timestamp',
             'wrong-peer': 'update: root: fetch: tls name_mismatch'}.get(case)
    if error:
        expect(con, INSTALL, 1, 'paxage: ' + error)
        status(con)
        if case == 'wrong-peer':
            need(server.connections >= 1 and not server.log, 'no refused TLS connection')
        else:
            need(server.count('/metadata/timestamp.json') == (2 if case == 'replay' else 1), 'timestamp count')
        need(server.count(payload) == {'drop': 3, 'altered': 1}.get(case, 0), 'unexpected payload attempts')
        if case not in ('drop', 'altered'):
            return
        server.rules.clear()
    before = server.count(payload)
    expect(con, INSTALL, 0, 'install ok generation=1')
    need(server.count(payload) == before + 1, 'missing authenticated transfer')
    count = len(server.log)
    status(con, True)
    expect(con, 'rescue', 0, 'rescue: nothing to do')
    expect(con, 'remove paper', 0, 'remove ok generation=2')
    need(len(server.log) == count, 'offline verb contacted repository')


def take(args, ct, repo, console, ca, cert, trust, case, old_timestamp, docroots):
    top = args.out / case
    top.mkdir()
    password = secrets.token_hex(16)
    iso, disk = G['image'](args, ct, repo, case, top, password,
                          lambda root: prepare(root, args, repo, case, ca, trust))
    public = top / 'www'
    holding = case in HOLD or case in ALTERNATE or case in UPGRADE
    series = 'u' if case in UPGRADE else 's'
    shutil.copytree(docroots['k2' if case in KERNEL else series + '1' if holding else 'base'], public / 'pax')
    newer = top / 'www2' if holding else None
    if holding:
        shutil.copytree(docroots[series + '2'], newer / 'pax')
        need(not list(newer.rglob('*.key')), 'private input in web root')
    files = list((public / 'pax/targets').glob('*.paper-1-1.payload.tar'))
    need(len(files) == 1, 'expected one paper payload')
    need(not list(public.rglob('*.key')), 'private input in web root')
    server, port = TLS['serve'](public, *cert)
    try:
        with machine(top, case, port):
            con = console(top, iso, disk)
            try:
                session(con, password, case, server, '/pax/targets/' + files[0].name, old_timestamp, newer)
            finally:
                con.quit()
                log = top / 'serial.log'
                data = log.read_bytes()
                if password.encode() in data:
                    log.write_bytes(data.replace(password.encode(), b'[removed]'))
                    raise ValueError('unexpected input echo')
        if case == 'u-reboot':
            reboot(top, iso, disk, password, console, case, port, server, (2, NEW))
        text = G['normalized'](data)
        need('PANIC' not in text and 'STATE ' not in text and G['LOGIN'] not in text and
             len(re.findall(r'^root: .* on /: ext3, read-write, data=ordered$', text, re.M)) == 1,
             'unexpected boot or service')
    finally:
        TLS['stop'](server)
        (top / 'requests.log').write_text('\n'.join(server.log) + '\n')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ('bin', 'pax', 'elf', 'out'):
        ap.add_argument('--' + name, type=lambda p: Path(p).resolve(), required=True)
    ap.add_argument('--leg', choices=['bios', 'uefi'], required=True)
    ap.add_argument('--case', choices=CASES + list(ALTERNATE), action='append')
    args = ap.parse_args()
    need(os.geteuid() == 0 and Path('/dev/kvm').exists(), 'isolated KVM container required')
    need(set(os.listdir('/sys/class/net')) == {'lo'}, 'refuse a networked host')
    need(not args.case or len(set(args.case)) == len(args.case), 'duplicate case')
    os.umask(0o022)
    args.out.mkdir(parents=True)
    spec = importlib.util.spec_from_file_location('pax_init', args.pax / 'tests/mpx5-init.d/rows.py')
    rows = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rows)
    rows.ARGS = SimpleNamespace(leg=args.leg, accel='kvm')
    ct = F['transactions']()
    ct.BIN = HERE.parents[1] / 'target/static/paxage'
    repo = F['publish'](ct, args.out)
    old = (repo.repo / 'metadata/timestamp.json').read_bytes()
    repo.publish([ct.Package('paper', '1-1', {'paper.txt': ('file', 0o644, F['PAPER'])}),
                  ct.Package('net-policy', '1-1', {'etc': ('dir', 0o755), 'etc/ssl': ('dir', 0o755),
                                                   'etc/ssl/forbidden': ('file', 0o644, b'forbidden')})])
    docroots = {'base': snapshot(repo, args.out / 'docroot-base')}
    if any(c in HOLD or c in ALTERNATE for c in args.case or CASES):
        first, second = held_universe(ct)
        repo.publish(first)
        docroots['s1'] = snapshot(repo, args.out / 'docroot-s1')
        repo.publish(second)
        docroots['s2'] = snapshot(repo, args.out / 'docroot-s2')
    if any(c in KERNEL for c in args.case or CASES):
        first, second = kernel_universe(ct)
        repo.publish(first)
        repo.publish(second)
        docroots['k2'] = snapshot(repo, args.out / 'docroot-k2')
    if any(c in UPGRADE for c in args.case or CASES):
        first, second = upgrade_universe(ct)
        repo.publish(first)
        docroots['u1'] = snapshot(repo, args.out / 'docroot-u1')
        repo.publish(second)
        docroots['u2'] = snapshot(repo, args.out / 'docroot-u2')
    trust = repo.work / 'test-trust'
    result = ct.pxg('bootstrap', '--repo', BASE, '--root', repo.pinned, '--state', trust,
                    '--now', F['NOW'], fixture=True)
    need(result.returncode == 0 and 'bootstrap ok' in result.stdout, ct.describe(result))
    ca = TLS['Authority'](TLS['openssl_binary']()[0], args.out / 'ca', 'private-test')
    right = ca.leaf('test', ['DNS:pkg.lupp.us'])
    wrong = ca.leaf('wrong', ['DNS:other.invalid'])
    failed = 0
    for case in args.case or CASES:
        name = f'PXG-HTTPS-{case.upper()}-{args.leg}'
        try:
            take(args, ct, repo, rows.Console, ca, wrong if case == 'wrong-peer' else right, trust, case, old, docroots)
            print('PASS ' + name, flush=True)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            print('FAIL ' + name + ' ' + str(exc), flush=True)
            failed += 1
    return int(bool(failed))


if __name__ == '__main__':
    sys.exit(main())
