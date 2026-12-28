#!/usr/bin/env python3
"""The client replaces itself in PAX guests: two real clients, PAX's own init, a real disk. Linux/KVM, loopback only.

    self_upgrade.py --stick STICK --pax PAX --bin BIN --elf ELF --out OUT [--case NAME]... [--fs ext3,ext4]
                    [--leg bios,uefi] [--accel kvm]

The client in place is target/static/paxage as shipped. The newer ones are this same source tree with another release in
src/version/version.lu, and for four of them one line more in `trial`; they are built here and never leave OUT. The guest
reaches the official address through a private certificate authority and test keys, as in https.py, on a partitioned disk
that carries PAX's update lock, as in target_lock.py.

    self          install pxg, exit, retry: accepted; then a package, a quiet start, and back to an older one by its version
    restart       the machine is restarted instead: accepted before login
    indexed       as restart, from a repository that has a package index and lists the new client in it alone
    exit, crash, hang   a signed client whose trial ends with 3, by a trap or never: login is reached with the old one
    group         a signed client that kills its own process group in its trial: that is itself alone, and login is reached
    key           Ctrl-C at the console while a client hangs in its trial: it changes nothing
    bad-client    bin/pxg is overwritten on the stopped disk: put back from the recovery copy before login
    bad-recovery  the recovery copy is overwritten: no login, and nothing changes
    small         a guest with 768 MB and 10,000 installed files: a program that starts another is copied whole there, and
                  `install` fits once and not twice
    time          only when named: how long after `rescue` the client's line comes with 3, 100 and 254 packages installed

Every row reads the console and then the stopped disk; the disk decides.
"""
import argparse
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
import time
import traceback
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
T = runpy.run_path(str(HERE / 'target_lock.py'))
H = runpy.run_path(str(HERE / 'https.py'))
FX, G, run, need, IDS = (T[n] for n in ('FX', 'G', 'run', 'need', 'IDS'))
BASE, TLS = H['BASE'], H['TLS']
CLIENT, RECOVERY, BROUGHT = 'bin/pxg', 'usr/lib/pax-recovery/pxg', 'usr/lib/paxage/pxg'
TRIAL = 'fn trial(opts: Opts, fp: failpoint.Fail, place: admission.Place) -> int {\n'
# The release of each client that is built, and what its `trial` does first on the running system.
MADE = {'new': ('0.9.1', ''), 'older': ('0.9.0', ''),
        'exit': ('0.9.2', '    if opts.root == "/" { return 3 }\n'),
        'crash': ('0.9.2', '    if opts.root == "/" { assert(false, "a client that crashes") }\n'),
        'hang': ('0.9.2', '    while opts.root == "/" { time_sleep_ms(1000) }\n'),
        'group': ('0.9.2', '    if opts.root == "/" { os_signal_send_group(os_pgid() else 0, 1048576) else |_| {} }\n')}
WHY = {'exit': 'exit-3', 'crash': 'exit-134', 'hang': 'time', 'group': 'signal-9'}
CASES = ('self', 'restart', 'indexed', *WHY, 'key', 'bad-client', 'bad-recovery', 'small')
# Packages installed before the new client, files in each, MiB of the root partition, its inodes, and the guest's memory. A root holds
# 256 packages, and one publish takes as many. An install needs some 50 KiB for each installed file, and PAX copies all of it to start
# another program.
SIZES = ((3, 10, 96, (), 768), (100, 100, 192, ('-N', '20000'), 2048), (254, 200, 640, ('-N', '80000'), 8192))
STARTS = 5
IDLE, ENTERED, LOGIN = 'rescue: nothing to do', 'init: package recovery complete', 'pax login:'
failed = 0


def say(row, ok, why=''):
    global failed
    failed += not ok
    print(f'{"PASS" if ok else "FAIL"} SELF {row}{"" if ok else ": " + why}', flush=True)


# ------------------------------------------------------------------ the clients

def build(kind, work):
    """This source tree with one release changed, and at most one line added, built as tools/build --static builds it."""
    release, line = MADE[kind]
    tree = work / f'tree-{kind}'
    # Left out at the top only: a module may have any of these names.
    shutil.copytree(ROOT, tree, ignore=lambda at, names: {'target', '.git', '.wolf-bin'} & set(names) if Path(at) == ROOT else ())
    os.symlink((ROOT / '.wolf-bin').resolve(), tree / '.wolf-bin')
    for path, old, new in (('src/version/version.lu', f'    "{shipped()}"\n', f'    "{release}"\n'),
                           ('src/root_cli/root_cli.lu', TRIAL, TRIAL + line)):
        text = (tree / path).read_text()
        need(text.count(old) == 1, f'{path} has no single place to change')
        (tree / path).write_text(text.replace(old, new))
    p = subprocess.run(['tools/build', '--static'], cwd=tree, capture_output=True, text=True, timeout=900)
    need(p.returncode == 0, f'the client {kind} was not built: {(p.stdout + p.stderr)[-600:]}')
    out = work / f'client-{kind}'
    shutil.copyfile(tree / 'target/static/paxage', out)
    out.chmod(0o755)
    shutil.rmtree(tree)
    said = subprocess.run([out, 'version'], capture_output=True, text=True, timeout=60).stdout.split()
    need(said[:2] == ['paxage', release], f'the client {kind} says {said[:2]}')
    return out


def shipped():
    return re.search(r'release\(\) -> str \{\n    "([0-9.]+)"\n', (ROOT / 'src/version/version.lu').read_text())[1]


class Clients:
    """Each client built when it is first asked for, and the name of each by its digest."""

    def __init__(self, work, shipped_client):
        self.work, self.made, self.names = work, {}, {FX['sha'](shipped_client.read_bytes()): 'shipped'}

    def body(self, kind):
        if kind not in self.made:
            data = build(kind, self.work).read_bytes()
            need(FX['sha'](data) not in self.names, f'the client {kind} is a client there is already')
            self.made[kind] = data
            self.names[FX['sha'](data)] = kind
        return self.made[kind]

    def name(self, data):
        return 'absent' if data is None else self.names.get(FX['sha'](data), 'other')

    def digest(self, name):
        return next(k for k, v in self.names.items() if v == name)

    def package(self, ct, kind):
        return ct.Package('pxg', MADE[kind][0] + '-1', {'usr': ('dir', 0o755), 'usr/lib': ('dir', 0o755),
                          'usr/lib/paxage': ('dir', 0o755), BROUGHT: ('file', 0o755, self.body(kind))})


# ------------------------------------------------------------------ the repositories

def plain(ct, work, packages):
    """A signed repository with a plain list, and the state of a client that trusts it under the official address."""
    ct.fixture_dir(work)
    ct.fixture_dir(work / 'packages')
    repo = ct.Repo(work)
    repo.setup()
    repo.publish(packages)
    return SimpleNamespace(repo=repo.repo, trust=trusted(ct, repo.pinned, work / 'trust'), url=repo.url, pinned=repo.pinned)


def indexed(ct, work, listed, only):
    """The same with an index: every package is in it, and only `listed` are in the plain list too."""
    def make():
        loader = importlib.machinery.SourceFileLoader('package_index_root', str(ROOT / 'tools/check-package-index-root'))
        m = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        loader.exec_module(m)
        for part in (m, m.pub, m.oc, m.ct):
            part.WORK, part.BIN = work, ct.BIN
        m.oc.TOOL = TLS['openssl_binary']()[0]
        shelf = m.Shelf('self')
        shelf.put(*listed, *only)
        shelf.publish(plain=[p.name for p in listed])
        need((shelf.doc, shelf.site.root) == (doc, pinned) and any((doc / 'index').iterdir()), 'no repository with an index was made')
    doc, pinned = work / 'docroot-self', work / 'out-self/1.root.json'
    ct.fixture_dir(work)
    as_user(ct, make)
    return SimpleNamespace(repo=doc, trust=trusted(ct, pinned, work / 'trust'))


def as_user(ct, do):
    """DO as the user that owns the fixtures, in a child: the client signs and commits nothing for root."""
    if not ct.PRIVILEGED:
        return do()
    sys.stdout.flush()
    child = os.fork()
    if child == 0:
        end = 1
        try:
            os.setgroups([])
            os.setgid(ct.FIXTURE_GID)
            os.setuid(ct.FIXTURE_UID)
            ct.PRIVILEGED = False
            do()
            end = 0
        except BaseException:
            traceback.print_exc()
        finally:
            sys.stdout.flush()
            sys.stderr.flush()
            os._exit(end)
    need(os.waitpid(child, 0)[1] == 0, 'the repository was not made, for the reason above')


def trusted(ct, pinned, state):
    p = ct.pxg('bootstrap', '--repo', BASE, '--root', pinned, '--state', state, '--now', FX['NOW'], fixture=True)
    need(p.returncode == 0 and 'bootstrap ok' in p.stdout, ct.describe(p))
    return state


# ------------------------------------------------------------------ one PAX system

def told(text):
    """What a start said about packages, to the prompt it came to."""
    return [x.rstrip() for x in text.splitlines() if x.startswith(
        ('rescue: ', 'client: ', 'paxage: ', 'warning: ', 'init: package', 'Recovery blocked', 'Package rescue: ', LOGIN))]


class System:
    """An installed PAX whose package state is generation 0 of `site`, and its starts."""

    def __init__(self, o, k, site, name, fs, leg):
        self.o, self.k, self.fs, self.leg, self.n = o, k, fs, leg, 0
        self.memory, self.patience = 768, 300
        self.tag, self.top = f'{fs}-{leg} {name}', o.out / f'{name}-{fs}-{leg}'
        self.top.mkdir()
        self.password, self.img, self.waited = secrets.token_hex(16), self.top / 'a.img', None
        docroot = self.top / 'www/pax'
        shutil.copytree(site.repo, docroot)
        need(not list(docroot.rglob('*.key')) and not list(site.trust.rglob('*.key')), 'private input in the web root or the state')
        self.server, self.port = TLS['serve'](self.top / 'www', *k.leaf)
        self.disk(site)

    def disk(self, site):
        o, k, root = self.o, self.k, self.top / 'tree'
        for d in ('run', 'dev', 'proc', 'sys', 'root', 'tmp', 'var/lib', 'var/log', 'var/run', 'etc/pax-boot.d',
                  'usr/lib/pax-recovery', 'bin'):
            (root / d).mkdir(parents=True)
        (root / 'etc/pax-run').write_text('/bin/login\n')
        (root / 'etc/passwd').write_text('root:x:0:0:root:/root:/bin/sh\n')
        (root / 'etc/group').write_text('root:x:0:\n')
        FX['put'](root / 'etc/shadow', f'root:{T["hashed"](self.password)}:20000:0:99999:7:::\n'.encode())
        for src, dest in ((o.bin / 'login', 'bin/login'), (o.bin / 'init', 'bin/init'), (k.ct.BIN, CLIENT), (k.ct.BIN, RECOVERY)):
            shutil.copyfile(src, root / dest)
            (root / dest).chmod(0o755)
        # A system that has packages already comes with its own state; the others start at generation 0.
        held = getattr(site, 'root', None)
        H['prepare'](root, o, SimpleNamespace(pinned=None), 'enroll' if held else 'install', k.ca, site.trust)
        if held:
            run('cp', '-a', f'{held}/.', root)
        k.ct.recorded(k.ct.mark(root, IDS['a']))
        T['disk'](k.v, self.img, 'a', root, self.fs)
        shutil.rmtree(root)

    def start(self, session, maintenance=True, more=()):
        """One start of the machine, its power cut at the end of `session`; what the session answered and the console. With `more`,
        those words give QEMU its disk."""
        self.n += 1
        out = self.top / f'start-{self.n}'
        out.mkdir()
        conf = out / 'boot.conf'
        conf.write_text('timeout: 0\nquiet: yes\n/PAX\n    protocol: limine\n    path: boot():/boot/pax\n'
                        f'    cmdline: quiet root=/dev/vda2 rootfstype={self.fs} rw{" pax.maintenance=pxg" if maintenance else ""}\n')
        run(self.o.pax / 'tools/mkimage', '--conf', conf, self.o.elf, out / 'boot.iso')
        self.k.rows.ARGS = SimpleNamespace(leg=self.leg, accel=self.o.accel)
        # Each start is ten minutes after the one before: the client refuses a clock that is behind what it has seen.
        minutes = 60 + 10 * self.n
        need(minutes < 1440, 'more starts than the day has room for')
        with H['machine'](out, 'install', self.port, more=[*more, '-m', f'{self.memory}M'], time=f'T{minutes // 60:02}:{minutes % 60:02}:00'):
            con = self.k.rows.Console(out, out / 'boot.iso', None if more else self.img)
        try:
            answer = session(con)
        finally:
            con.quit()
            log = out / 'serial.log'
            data = log.read_bytes()
            log.write_bytes(data.replace(self.password.encode(), b'[removed]'))
            (out / 'boot.iso').unlink()
        need(self.password.encode() not in data, 'the console echoed the password')
        text = G['normalized'](data)
        need('PANIC' not in text and re.search(rf'^root: .* on /: {self.fs}, read-write', text, re.M), f'start {self.n}: wrong root')
        for x in told(text):
            print(f'CONSOLE {self.tag} start-{self.n}: {x}', flush=True)
        return answer, text

    def ordinary(self):
        """A start without maintenance, to login or to the rescue prompt: what it said, and how long after `rescue` the
        client's line came, which is at least the trial."""
        def session(con):
            need(con.wait(G['LOGIN'] + '|' + G['RESCUE'], self.patience), 'no login and no rescue prompt')
        return told(self.timed(session, False)[1])

    def timed(self, session, maintenance=True):
        def inner(con):
            seen = {}
            pump = con.pump

            def watched(wait=0.1):
                pump(wait)
                for name, word in (('rescue', b'\nrescue: '), ('client', b'\nclient: ')):
                    if name not in seen and word in con.seen:
                        seen[name] = time.monotonic()
            con.pump = watched
            answer = session(con)
            self.waited = seen['client'] - seen['rescue'] if len(seen) == 2 and not maintenance else None
            if self.waited is not None:
                print(f'FOUND {self.tag} start-{self.n}: the client\'s line came {self.waited:.2f} s after rescue\'s', flush=True)
            return answer
        return self.start(inner, maintenance)

    def enter(self, con):
        need(con.wait('Maintenance root password: ', self.patience), 'no maintenance authentication')
        con.type(self.password)
        need(con.wait(G['MAINT'], 60), 'authentication did not open maintenance')

    def ask(self, con, row, line, code, *words, absent=()):
        """A command at the maintenance prompt: its exit, and lines that must be there whole or, ending in …, by their start."""
        got, lines = G['command'](con, line, timeout=self.patience)
        lines = [x.rstrip() for x in lines]
        missing = [w for w in words if not any(x.startswith(w[:-1]) if w.endswith('…') else x == w for x in lines)]
        extra = [x for x in lines if any(x.startswith(a) for a in absent)]
        say(f'{self.tag} {row}', got == code and not missing and not extra, f'exit {got}, wanted {code}; lines MISSING: {missing}; lines that should not be there: {extra}; the console said: {lines[-8:]}')
        return got == code and not missing

    def retry(self, con):
        """What the client's own line tells a person to do. PAX runs the recovery copy again, and then asks for the password."""
        con.type('exit')
        need(con.wait(G['RESCUE'], 60), 'exit did not end maintenance')
        at = con.cursor
        con.type('retry')
        self.enter(con)
        return told(G['normalized'](con.seen[at:con.cursor]))

    def offline(self, change=None):
        """The stopped disk's root partition with its journal replayed: what the client left there. CHANGE may alter it."""
        part, to = self.top / 'a.part', self.top / 'read'
        T['out_of'](self.img, part)
        run('e2fsck', '-fy', part, codes=(0, 1))
        if change:
            change(part)
            run('e2fsck', '-fn', part)
            T['into'](part, self.img)
        to.mkdir()
        for i, d in enumerate(('/bin', '/usr/lib/pax-recovery', '/usr/lib/paxage', '/var/lib/paxage')):
            (to / str(i)).mkdir()
            run('debugfs', '-R', f'rdump {d} {to / str(i)}', part)

        def data(path):
            return (to / path).read_bytes() if (to / path).is_file() else None
        name, record = self.k.clients.name, data('3/paxage/client')
        need(data('3/paxage/current') is not None, 'the package state was not read')
        out = SimpleNamespace(client=name(data('0/bin/pxg')), recovery=name(data('1/pax-recovery/pxg')), brought=name(data('2/paxage/pxg')),
                              record=[re.sub(r'[0-9a-f]{64}', lambda m: self.k.clients.names.get(m[0], m[0]), x)
                                      for x in (record or b'').decode().splitlines()[1:]],
                              left=sorted(p.name for p in to.rglob('*') if p.name.endswith(('.outgoing', '-next')) or p.name == 'client.new'),
                              open=sorted(p.name for p in (to / '3/paxage/transactions').iterdir()))
        shutil.rmtree(to)
        part.unlink()
        return out

    def holds(self, row, client, recovery, *record, left=True):
        """The disk decides: both copies, the record without its first line, nothing pending, and with left=False no leftover."""
        d = self.offline()
        ok = (d.client, d.recovery, d.record, d.open) == (client, recovery, list(record), []) and (left or not d.left)
        say(f'{self.tag} {row}-disk', ok, f'{vars(d)}, wanted {client} {recovery} {record}')
        return ok

    def says(self, row, got, *want):
        say(f'{self.tag} {row}', got == list(want), f'{got}, wanted {list(want)}')

    def close(self):
        TLS['stop'](self.server)
        (self.top / 'requests.log').write_text('\n'.join(self.server.log) + '\n')
        for p in (self.img, self.img.with_suffix('.part'), self.top / 'www'):
            shutil.rmtree(p) if p.is_dir() else p.unlink(missing_ok=True)


# ------------------------------------------------------------------ the rows

OLD = shipped()


def waiting(version):
    return f'client: {version}-1 is on trial, and {OLD} stays as the recovery copy. To finish: exit, then retry, or restart'


def passed(version):
    return f'client: {version}-1 passed its trial and is the recovery copy too'


def place(s, kind, more=None, generation=1):
    """`install pxg` in maintenance: the new client in place and on trial, and no other change until it has been tried."""
    version = MADE[kind][0]

    def session(con):
        s.enter(con)
        if not s.ask(con, 'install', 'install pxg', 0, f'install ok generation={generation}', waiting(version)):
            raise ValueError('the new client was not put in place')
        s.ask(con, 'on-trial', 'status', 1, f'client {OLD}; {version}-1 is on trial: exit, then retry, or restart')
        s.ask(con, 'closed', 'install paper', 1, 'paxage: client-trial: …')
        return more(con) if more else None
    return s.start(session)[0]


def accepted(s, kind='new'):
    return f'active {MADE[kind][0]}-1 {kind}', 'trial -', 'attempt 0', 'failed -'


def on_trial(s, kind):
    return f'active {OLD} shipped', f'trial {MADE[kind][0]}-1 {kind}', 'attempt 0', 'failed -'


def upgraded(s):
    """install, exit, retry, and what a person does next."""
    def more(con):
        s.says('accept', s.retry(con)[:3], IDLE, passed('0.9.1'), ENTERED)
        s.ask(con, 'accepted-status', 'status', 0, 'client 0.9.1-1')
        s.ask(con, 'then-install', 'install paper', 0, 'install ok generation=2', absent=['client'])
        s.ask(con, 'then-verify', 'verify', 0, 'verify ok')
    place(s, 'new', more)
    s.holds('accept', 'new', 'new', *accepted(s))


def self_(s):
    upgraded(s)
    s.says('quiet', s.ordinary(), IDLE, ENTERED, LOGIN)
    s.holds('quiet', 'new', 'new', *accepted(s), left=False)

    def back(con):
        s.enter(con)
        s.ask(con, 'back', 'install pxg=0.9.0-1', 0, 'install ok generation=3',
              waiting('0.9.0').replace(f'and {OLD} ', 'and 0.9.1-1 '))
        s.says('back-accept', s.retry(con)[:3], IDLE, passed('0.9.0'), ENTERED)
        s.ask(con, 'back-status', 'status', 0, 'client 0.9.0-1')
        s.ask(con, 'back-verify', 'verify', 0, 'verify ok')
    s.start(back)
    s.holds('back', 'older', 'older', *accepted(s, 'older'))


def restart(s):
    place(s, 'new')
    s.holds('install', 'new', 'shipped', *on_trial(s, 'new'))
    s.says('restart', s.ordinary(), IDLE, passed('0.9.1'), ENTERED, LOGIN)
    s.holds('restart', 'new', 'new', *accepted(s))
    s.says('quiet', s.ordinary(), IDLE, ENTERED, LOGIN)
    s.holds('quiet', 'new', 'new', *accepted(s), left=False)


def from_index(s):
    restart(s)

    def session(con):
        s.enter(con)
        s.ask(con, 'then-install', 'install paper', 0, 'install ok generation=2', absent=['client'])
    s.start(session)
    asked = [x for x in s.server.log if '/index/' in x]
    say(f'{s.tag} index-was-read', bool(asked), 'no page of the index was asked for')


def refused(kind):
    def case(s):
        place(s, kind)
        s.holds('install', kind, 'shipped', *on_trial(s, kind))
        gone = f'client: 0.9.2-1 failed its trial ({WHY[kind]}); {OLD} is back'
        after = f'active {OLD} shipped', 'trial -', 'attempt 0', f'failed 0.9.2-1 {kind} {WHY[kind]}'
        s.says('start', s.ordinary(), IDLE, gone, ENTERED, LOGIN)
        s.holds('start', 'shipped', 'shipped', *after)

        def session(con):
            s.enter(con)
            s.ask(con, 'says-why', 'status', 0, f'client {OLD}; 0.9.2-1 failed its trial: {WHY[kind]}')
            s.ask(con, 'not-again', 'install pxg', 0, f'client: {OLD} stays; 0.9.2-1 failed its trial ({WHY[kind]}). '
                  'To try it again: install pxg=0.9.2-1')
            s.ask(con, 'then-install', 'install paper', 0, 'install ok generation=2')
        text = s.start(session)[1]
        s.says('quiet', told(text)[:2], IDLE, ENTERED)
        s.holds('quiet', 'shipped', 'shipped', *after, left=False)
    return case


def key(s):
    """PAX gives `rescue` a process group that does not have the console, and `rescue` gives the new client one more."""
    place(s, 'hang')

    def session(con):
        need(con.wait(IDLE, s.patience), 'rescue did not come')
        time.sleep(5)
        con.raw(b'\x03')
        need(con.wait(G['LOGIN'] + '|' + G['RESCUE'], s.patience), 'no login and no rescue prompt')
    text = s.start(session, False)[1]
    say(f'{s.tag} came', '^C' in text, 'the console did not echo the key')
    s.says('start', told(text.replace('^C', '')), IDLE, f'client: 0.9.2-1 failed its trial (time); {OLD} is back', ENTERED, LOGIN)
    s.holds('start', 'shipped', 'shipped', f'active {OLD} shipped', 'trial -', 'attempt 0', 'failed 0.9.2-1 hang time')


def damaged(path, how):
    """Overwrites a program on the stopped disk with HOW's result, under its own name and mode."""
    def change(part):
        out = part.with_name('damaged')
        run('debugfs', '-R', f'dump /{path} {out}', part)
        out.write_bytes(how(out.read_bytes()))
        for request in (f'rm /{path}', f'write {out} /{path}', f'set_inode_field /{path} mode 0100755'):
            run('debugfs', '-w', '-R', request, part)
        out.unlink()
    return change


def bad_client(s):
    upgraded(s)
    need(s.offline(damaged(CLIENT, lambda b: b'damaged\n' * 4096)).client == 'other', 'the client was not damaged')
    s.says('repair', s.ordinary(), IDLE, 'client: bin/pxg was missing or damaged; 0.9.1-1 is back from the recovery copy', ENTERED, LOGIN)
    s.holds('repair', 'new', 'new', *accepted(s))
    s.says('quiet', s.ordinary(), IDLE, ENTERED, LOGIN)


def bad_recovery(s):
    upgraded(s)
    before = s.offline(damaged(RECOVERY, lambda b: bytes(4096) + b[4096:]))
    need((before.client, before.recovery) == ('new', 'other'), 'the recovery copy was not damaged')
    got = s.ordinary()
    say(f'{s.tag} no-login', got[:1] != [] and got[0].startswith('Recovery blocked: ') and LOGIN not in got, f'{got}')
    after = s.offline()
    say(f'{s.tag} no-login-disk', vars(after) == vars(before), f'{vars(before)} then {vars(after)}')


def many(ct, work, packages, count, files):
    """A repository of `count` packages beside `packages`, and a root that has them, as this client installed them here. What it
    holds is then said to come from the official address, for which `plain` has made the trust."""
    lots = [ct.Package(f'lot{i:03d}', '1-1', {'usr': ('dir', 0o755), 'usr/share': ('dir', 0o755), f'usr/share/lot{i:03d}': ('dir', 0o755),
                       **{f'usr/share/lot{i:03d}/{n:03d}': ('file', 0o644, f'{i} {n}\n'.encode()) for n in range(files)}}) for i in range(count)]
    site = plain(ct, work, [*packages, *lots])
    root, state = work / 'held', work / 'held' / FX['STATE']
    root.mkdir(mode=0o755)
    names = [p.name for p in lots]
    steps = [('init', '--repo', site.url, '--pinned-root', site.pinned, '--arch', ct.ARCH, '--slot', ct.SLOT),
             *(('install', *names[i:i + 25]) for i in range(0, count, 25))]
    for verb, *args in steps:
        p = ct.pxg(verb, '--root', root, *args, '--now', ct.NOW, timeout=600)
        need(p.returncode == 0, f'{verb}: {ct.describe(p)}')
    pointer = (state / 'current').read_bytes()
    for db in (state / 'generations').glob('*/db.pxg'):
        data = db.read_bytes()
        new, n = re.subn(rb'repository: "[^"]*"', b'repository: "' + BASE.encode() + b'"', data)
        need(n == 1, f'no single repository in {db}')
        pointer = pointer.replace(FX['sha'](data).encode(), FX['sha'](new).encode())
        db.write_bytes(new)
    (state / 'current').write_bytes(pointer)
    shutil.rmtree(state / 'trust')
    shutil.copytree(site.trust, state / 'trust')
    (state / 'trust').chmod(0o700)
    for p in (root / FX['CACHE'] / 'objects/sha256').iterdir():
        p.unlink()
    site.root, site.generation = root, len(steps)
    return site


def sized(k, mib, inodes):
    """Disks from here on have a root partition of this size."""
    at = T['disk'].__globals__
    at.update(MIB=mib, TOTAL=20480 + mib * 2048 + 2048, INODES=inodes)
    k.v = T['tables']()


def timed(s, count):
    """The same new client tried STARTS times, each from a copy of one disk. It is a measurement: nothing here says what is too long."""
    place(s, 'new', generation=s.generation)
    keep, times = s.top / 'keep.img', []
    run('cp', '--sparse=always', s.img, keep)
    for i in range(STARTS):
        run('cp', '--sparse=always', keep, s.img)
        s.says(f'time-{count}-{i + 1}', s.ordinary(), IDLE, passed('0.9.1'), ENTERED, LOGIN)
        times.append(s.waited)
    keep.unlink()
    s.holds(f'time-{count}', 'new', 'new', *accepted(s))
    need(None not in times, f'a start had no client line: {times}')
    print(f'FOUND trial with {count} packages: longest {max(times):.2f} s of {[f"{t:.2f}" for t in times]}', flush=True)


ROWS = {'self': self_, 'restart': restart, 'indexed': from_index, **{k: refused(k) for k in WHY},
        'key': key, 'bad-client': bad_client, 'bad-recovery': bad_recovery}


def site_of(k, case, work):
    """The repository a case needs. The two versions of the new client are together only where a row goes back."""
    ct = k.ct
    paper = ct.Package('paper', '1-1', {'paper.txt': ('file', 0o644, FX['PAPER'])})
    if case == 'indexed':
        return indexed(ct, work, [paper], [k.clients.package(ct, 'new')])
    kinds = {'self': ('new', 'older'), 'key': ('hang',)}.get(case, (case if case in WHY else 'new',))
    return plain(ct, work, [paper, *(k.clients.package(ct, kind) for kind in kinds)])


def small(s):
    """The new client is asked and tried by programs that have read what is installed, in a guest without room for two of them."""
    place(s, 'new', generation=s.generation)
    s.says('start', s.ordinary(), IDLE, passed('0.9.1'), ENTERED, LOGIN)
    s.holds('start', 'new', 'new', *accepted(s))


def measure(o, k, case):
    """The two cases on roots with many packages, on one firmware and on ext3. Such an install puts more than 56 names into the
    cache's directory, which is one block; mke2fs gives an ext4 disk directories that PAX cannot grow, and PAX's formatter does not."""
    fs, leg = 'ext3', o.leg.split(',')[0]
    for count, files, mib, inodes, memory in SIZES if case == 'time' else ((100, 100, 192, ('-N', '20000'), 768),):
        name = f'time-{count}' if case == 'time' else case
        s, work = None, o.out / f'site-{name}'
        sized(k, mib, inodes)
        try:
            paper = k.ct.Package('paper', '1-1', {'paper.txt': ('file', 0o644, FX['PAPER'])})
            site = many(k.ct, work, [paper, k.clients.package(k.ct, 'new')], count, files)
            s = System(o, k, site, name, fs, leg)
            s.generation, s.memory, s.patience = site.generation, memory, 800
            timed(s, count) if case == 'time' else small(s)
        except (OSError, ValueError, SystemExit, subprocess.SubprocessError) as e:
            say(f'{fs}-{leg} {name} setup', False, f'{type(e).__name__} {e}')
        finally:
            if s:
                s.close()
        shutil.rmtree(work, ignore_errors=True)
    sized(k, 96, ())


def ready(o):
    """What every case shares: the shipped client, a certificate for the official name, the disks' tables and the new clients."""
    need(os.geteuid() == 0, 'requires an isolated container and its root')
    need(set(os.listdir('/sys/class/net')) == {'lo'}, 'refuse a networked host')
    o.out.mkdir(parents=True)
    os.umask(0o022)
    ct = FX['transactions']()
    ct.BIN = ROOT / 'target/static/paxage'
    ct.WORK = o.out
    spec = importlib.util.spec_from_file_location('pax_init', o.pax / 'tests/mpx5-init.d/rows.py')
    rows = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rows)
    ca = TLS['Authority'](TLS['openssl_binary']()[0], o.out / 'ca', 'private-test')
    return SimpleNamespace(ct=ct, rows=rows, ca=ca, leaf=ca.leaf('test', ['DNS:pkg.lupp.us']), v=T['tables'](),
                           clients=Clients(o.out, ct.BIN))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ('stick', 'out', 'pax', 'bin', 'elf'):
        p.add_argument('--' + name, type=lambda x: Path(x).resolve(), required=True)
    p.add_argument('--case', action='append', choices=[*CASES, 'time'])
    p.add_argument('--fs', default='ext3,ext4')
    p.add_argument('--leg', default='bios,uefi')
    p.add_argument('--accel', default='kvm')
    o = p.parse_args()
    k = ready(o)
    for case in o.case or CASES:
        if case in ('time', 'small'):
            measure(o, k, case)
            continue
        try:
            site = site_of(k, case, o.out / f'site-{case}')
        except (OSError, ValueError, SystemExit, subprocess.SubprocessError) as e:
            say(f'{case} site', False, f'{type(e).__name__} {e}')
            continue
        for fs in o.fs.split(','):
            for leg in o.leg.split(','):
                s = None
                try:
                    s = System(o, k, site, case, fs, leg)
                    ROWS[case](s)
                except (OSError, ValueError, subprocess.SubprocessError) as e:
                    say(f'{fs}-{leg} {case} setup', False, f'{type(e).__name__} {e}')
                finally:
                    if s:
                        s.close()
        shutil.rmtree(o.out / f'site-{case}')
    print(f'self-upgrade guest rows: {failed} failed', flush=True)
    return int(bool(failed))


if __name__ == '__main__':
    sys.exit(main())
