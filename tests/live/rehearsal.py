#!/usr/bin/env python3
"""The dress rehearsal: an installed PAX, as its own installer left it, replaces its client from the public repository.
Linux/KVM, as root in a container.

    rehearsal.py (--image IMAGE [--keep DISK] | --disk DISK) --pax PAX --out OUT [--root ext3|ext4] [--leg bios|uefi]
                 [--over STICK] [--rows first,whole] [--ahead VERSION] [--stand-in [--new CLIENT]]

DISK is a whole disk that the image's own installer made, set up so that an ordinary start ends at `pax login:`, and
stopped cleanly. It is copied and never written. With --image the disk is made first: the live system of IMAGE, a whole
stick, is started and its own `pax-install` writes a new disk, in its scripted form, with the root --root names; --keep keeps that disk. Nothing of the guest is replaced: its boot loader, menu, kernel, init,
client, recovery copy, trust anchor, CA bundle and network setup are the image's. Only root's password is set, in the
copy. The disk is an NVMe one, the network QEMU's own, the clock the host's.

What it needs: an image whose client is a release with a trial (0.6.0 or later), that release and a later one as the
package `pxg` on the public site, and molt. The site is asked first; while something is missing there, or when the
network fails later, it exits 75, which is no verdict. All requests are GET.

    image     both copies are there, equal, root's, 0755, with one link; the anchor; one maintenance entry, not the default
    first     a machine that never recorded a package: an ordinary start ends at login, `status` at the maintenance prompt
              says what is missing, `init` sets packages up, and the next start leaves both copies alone: the client's record
              begins with the first `install pxg`
    before    the ordinary start after that has nothing to say
    up        install pxg, on trial, exit, retry: accepted; then another package
    quiet     the next ordinary start has nothing to say
    floor     a client from before the trial is refused by name, and nothing changes
    back      to the image's own release by name, tried by an ordinary start
    again     upgrade pxg, tried by an ordinary start
    over      with --over STICK, on a new copy: that stick's upgrade is refused while the client is on trial, and nothing is
              written; after one start it is done, and both copies are one client

Every step reads the console and then the stopped disk; the disk decides. --rows leaves out `first`, or with `first` alone the
steps from `before` to `again`. --ahead takes a named later version instead of
the newest. --stand-in tries this program itself before there is such an image or a second release. `first` is the same
there: `init` takes PAX's own anchor and asks no repository. For the rest a new copy gets a test certificate
and generation 0 of a test repository, and that repository is all the network there is. Both copies of this
tree's client, their lines in the installer's manifest and a maintenance entry are put there only when the image has not its own. Each thing put there has a line PLANTED,
each kept one a line KEPT, and what the image had before has lines AS-SHIPPED. --new takes a finished
static program as the later client, in place of one built from this tree. It says STAND-IN on every row, and it proves nothing about an image.
"""
import argparse
from contextlib import contextmanager
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import runpy
import secrets
import shutil
import socket
import ssl
import struct
import subprocess
import sys
import time
from types import SimpleNamespace
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
S = runpy.run_path(str(HERE / 'self_upgrade.py'))
P = runpy.run_path(str(HERE / 'public.py'))
G, H, FX, need, run, say = (S[n] for n in ('G', 'H', 'FX', 'need', 'run', 'say'))
CLIENT, RECOVERY, BROUGHT, ROOT = (S[n] for n in ('CLIENT', 'RECOVERY', 'BROUGHT', 'ROOT'))
IDLE, ENTERED, LOGIN = (S[n] for n in ('IDLE', 'ENTERED', 'LOGIN'))
SiteUnusable = P['SiteUnusable']
PIN, ANCHOR, INIT, NET = (P[n] for n in ('PIN', 'ANCHOR', 'INIT', 'NET'))
WORD, CA, MENU = 'pax.maintenance=pxg', 'etc/ssl/certs/ca-roots.der', '/boot/limine/limine.conf'
MANIFEST = 'etc/pax-install/manifest'
# What an installer says that knows of a client on trial.
ONCE = re.compile(r'^pax-install: upgrade refused: .*start the installed system once', re.M)
TOO_OLD, OTHER = '0.5.0-1', 'molt'
ESP = bytes.fromhex('28732ac11ff8d211ba4b00a0c93ec93b')
# The machine's NVMe disk as the installer's allow-list names it, and where a stick's boot partition begins.
TARGET, STICK_ESP = 'model=QEMU NVMe Ctrl serial=paxnvme0', 2097152
MIB = 12288
# The live system's shell prompt, after whatever the shell sends to the screen first, or its login.
SHELL = r'^(?:\x1b\[[0-9;?]*[A-Za-z])*[#$] \Z'
LIVE = SHELL + r'|^login: \Z'


def sha(data):
    return hashlib.sha256(data).hexdigest()


# ------------------------------------------------------------------ the disk

def partitions(disk):
    """Where the boot partition and the root are, in bytes, from the disk's own table: the root is the largest other one."""
    with open(disk, 'rb') as f:
        f.seek(512)
        head = f.read(92)
        need(head[:8] == b'EFI PART', 'the disk has no GPT')
        at, count, size = struct.unpack('<QII', head[72:88])
        f.seek(at * 512)
        rows = [f.read(size) for _ in range(count)]
    found = [(r[:16], *struct.unpack('<QQ', r[32:48])) for r in rows if r[:16] != bytes(16)]
    esp = [(a * 512, (b - a + 1) * 512) for kind, a, b in found if kind == ESP]
    rest = sorted(((b - a + 1) * 512, a * 512) for kind, a, b in found if kind != ESP)
    need(len(esp) == 1 and rest, 'no boot partition, or nothing beside it')
    return esp[0], (rest[-1][1], rest[-1][0])


def cut_out(disk, place, part):
    run('dd', f'if={disk}', f'of={part}', 'bs=1M', 'iflag=skip_bytes,count_bytes', f'skip={place[0]}', f'count={place[1]}',
        'conv=sparse', 'status=none')


def put_back(part, disk, place):
    run('dd', f'if={part}', f'of={disk}', 'bs=1M', 'oflag=seek_bytes', f'seek={place[0]}', 'conv=notrunc', 'status=none')
    # Every block was written; the empty ones need no room.
    subprocess.run(['fallocate', '-d', str(disk)], capture_output=True)


def debugfs(part, *commands, write=False):
    p = subprocess.run(['debugfs', *(['-w'] if write else []), '-f', '-', str(part)], input='\n'.join(commands) + '\n',
                       text=True, capture_output=True, timeout=300)
    need(p.returncode == 0, f'debugfs: {p.stderr[-300:]}')
    return p.stdout


def read(part, path):
    return subprocess.run(['debugfs', '-R', f'cat /{path}', str(part)], capture_output=True, check=True, timeout=120).stdout


def plant(part, tree):
    """Every file and directory of TREE into the stopped file system, as root's, with its mode. A directory that is there stays."""
    lines = []
    for p in sorted(tree.rglob('*')):
        at, mode = '/' + p.relative_to(tree).as_posix(), p.stat().st_mode
        there = debugfs(part, f'stat {at}')
        if p.is_dir():
            if 'Type: directory' in there:
                continue
            lines.append(f'mkdir {at}')
        else:
            lines += [f'rm {at}'] if 'Type: ' in there else []
            lines += [f'cd {os.path.dirname(at)}', f'write {p} {p.name}', 'cd /']
        lines += [f'sif {at} mode 0{mode:o}', f'sif {at} uid 0', f'sif {at} gid 0']
    debugfs(part, *lines, write=True)
    run('e2fsck', '-fn', part)
    for p in tree.rglob('*'):
        need(p.is_dir() or read(part, p.relative_to(tree).as_posix()) == p.read_bytes(), f'{p.name} was not put into the root')


def entries(text):
    """The boot menu's entries: name and kernel words."""
    out = []
    for line in text.splitlines():
        if line.startswith('/'):
            out.append([line[1:].strip(), []])
        elif out and line.strip().startswith('cmdline:'):
            out[-1][1] = line.split(':', 1)[1].split()
    return out


def with_maintenance(text):
    """The menu with one entry more, last: the first one again, in maintenance, in the words of PAX's own installer."""
    first = re.search(r'^/.*\n(?:[ \t]+.*\n?)+', text, re.M)[0].rstrip('\n')
    rest = re.sub(r'(?m)^(\s*cmdline:.*)$', rf'\1 {WORD}', first.split('\n', 1)[1])
    if 'default_entry:' not in text:
        text = re.sub(r'(?m)^(timeout: .*)$', r'\1\ndefault_entry: 1', text, count=1)
    return text.rstrip('\n') + '\n\n/PAX package maintenance\n' + rest + '\n'


# ------------------------------------------------------------------ the repository

def public(o, client):
    """What the public site has: the image's own release, the later one, and the digest each package's client must have."""
    ctx = ssl.create_default_context(cadata=o.roots)

    def get(path):
        return P['get'](ctx, path)[0]
    try:
        stamp = json.loads(get('metadata/timestamp.json'))['signed']
        snapshot = json.loads(get(f"metadata/{stamp['meta']['snapshot.json']['version']}.snapshot.json"))['signed']
        targets = json.loads(get(f"metadata/{snapshot['meta']['targets.json']['version']}.targets.json"))['signed']['targets']
        files = {}
        for name, row in targets.items():
            m = re.fullmatch(r'pxg-(.+)\.manifest', name)
            if m:
                text = get(f"targets/{row['hashes']['sha256']}.{name}")
                need(sha(text) == row['hashes']['sha256'], f'{name} is not what the list says')
                files[m[1]] = re.search(rf'path: "{BROUGHT}", type: "file".*?sha256: "([0-9a-f]{{64}})"', text.decode())[1]
    except (OSError, ssl.SSLError, ValueError, KeyError, TypeError) as e:
        raise SiteUnusable(f'cannot read the site: {type(e).__name__}: {e}') from e
    return chosen(client, files, any(n.startswith(OTHER + '-') for n in targets), o.ahead)


def chosen(client, files, other, ahead):
    own = client.release + '-1'
    later = [v for v in files if client.compare(v, own) > 0]
    new = ahead or next((v for v in later if all(client.compare(v, w) >= 0 for w in later)), '')
    lost = [f'pxg {v}' for v in (own, TOO_OLD) if v not in files] + ([] if new in later else [f'pxg {new or "after " + own}'])
    lost += [] if other else [OTHER]
    if lost:
        raise SiteUnusable(f'the public list has no {", no ".join(lost)}')
    return SimpleNamespace(own=own, new=new, other=OTHER, files=files, floor=True)


def private(o, ct, release):
    """The same from a test repository made here: this tree's client, a later one, and paper."""
    clients = S['Clients'](o.out, ct.BIN)
    if o.new:
        said = subprocess.run([o.new, 'version'], capture_output=True, text=True, timeout=60).stdout.split()
        need(said[:1] == ['paxage'] and o.new.read_bytes() != ct.BIN.read_bytes(), f'{o.new} is not another client: {said[:2]}')
        S['MADE']['new'] = said[1], ''
        clients.made['new'] = o.new.read_bytes()
        clients.names[sha(clients.made['new'])] = 'new'
        print(f'LATER {said[1]}, a finished program: {sha(clients.made["new"])}', flush=True)
    own = ct.Package('pxg', release + '-1', {'usr': ('dir', 0o755), 'usr/lib': ('dir', 0o755), 'usr/lib/paxage': ('dir', 0o755),
                                             BROUGHT: ('file', 0o755, ct.BIN.read_bytes())})
    new = clients.package(ct, 'new')
    paper = ct.Package('paper', '1-1', {'paper.txt': ('file', 0o644, FX['PAPER'])})
    made = S['plain'](ct, o.out / 'site', [paper, own, new])
    return SimpleNamespace(own=f'{release}-1', new=S['MADE']['new'][0] + '-1', other='paper', floor=False, made=made,
                           files={f'{release}-1': sha(ct.BIN.read_bytes()), S['MADE']['new'][0] + '-1': clients.digest('new')})


# ------------------------------------------------------------------ the machine

KEYS = {'down': b'\x1b[B', 'ret': b'\r'}


def press(con, name, line=True):
    """One key of a person's: on the serial line, or on the keyboard through QEMU's monitor."""
    if line:
        os.write(con.wfd, KEYS[name])
        return
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(5)
    s.connect(str(con.mon))
    said = b''
    # Closed too early, the connection takes the command with it.
    for ask in (b'', f'sendkey {name}\n'.encode()):
        s.sendall(ask)
        said = b''
        while not re.search(rb'(^|\n)\(qemu\) \Z', said):
            said += s.recv(4096)
    s.close()


def selected(seen):
    """The title the boot menu shows in reverse: the last one drawn. BIOS reverses it, UEFI writes black on white."""
    out, now, on = '', '', False
    for m in re.finditer(rb'\x1b\[([0-9;?=<>]*)([A-Za-z])|([^\x1b])', seen):
        if m[3]:
            now += m[3].decode('latin-1') if on else ''
        elif m[2] == b'm':
            words = m[1].split(b';')
            was, on = on, (on or b'7' in words or b'47' in words) and not {b'', b'0', b'27', b'40'} & set(words)
            if was and not on and now.strip():
                out = now.strip()
            now = now if on else ''
    return out


def choose(con, title):
    """Select the entry and start it. Enter comes only once the menu shows that title selected. The first key that arrives stops
    the menu's countdown; the serial line is tried first, then the keyboard."""
    was, line, moved = selected(con.seen), True, False
    for _ in range(12):
        if was == title:
            press(con, 'ret', line)
            return 'the serial line' if line else 'the keyboard'
        press(con, 'down', line)
        end = time.monotonic() + 1.2
        while selected(con.seen) == was and time.monotonic() < end:
            con.pump(0.05)
        now = selected(con.seen)
        if now == was and not moved:
            line = not line
        moved, was = moved or now != was, now
    raise ValueError(f'the menu took no key: {was!r} stayed selected, wanted {title!r}')


@contextmanager
def machine(out, *extra):
    """QEMU with these words more, through PAX's own runner."""
    shim = out / 'qemu'
    shim.write_text('#!/usr/bin/env python3\nimport os,sys\na=sys.argv[1:]\n'
                    f'if "-machine" in a: a.extend({list(extra)!r})\n'
                    'os.execvp("qemu-system-x86_64", ["qemu-system-x86_64", *a])\n')
    shim.chmod(0o700)
    with patch.dict(os.environ, PAX_QEMU=str(shim)):
        yield


@contextmanager
def live(o, rows, out, disk, image, prepare=None):
    """The live system of a stick beside the disk, at its shell. The stick is a copy."""
    out.mkdir()
    stick = out / 'stick.img'
    run('cp', '--sparse=always', image, stick)
    stick.chmod(0o600)
    if prepare:
        prepare(stick)
    was, rows.ROOT = getattr(rows, 'ROOT', None), runner(o, out.name, '--boot-ahci', '--nvme', str(disk))
    rows.ARGS = SimpleNamespace(leg=o.leg, accel=o.accel)
    with machine(out, '-m', '8192M'):
        con = rows.Console(out, stick)
    try:
        # A stick starts a login for root without a password, or a root shell at once: images differ.
        found = con.wait(LIVE, 300)
        need(found, f'the live system came to no login and no shell: {con.text()}')
        if found[0].endswith(b'login: '):
            con.type('root')
            need(con.wait(SHELL, 60), 'no live shell')
        time.sleep(1)
        # What is typed while the shell still asks where the cursor is can be lost, so the first command may be given again.
        allow = f"echo '{TARGET}' > /tmp/allow"
        need(any(con.command(allow, n, 20) is not None for n in (11, 12, 13)), f'the live shell does not answer: {con.text()}')
        yield con
        need(con.command('sync', 4, 120) is not None, 'no answer at the end')
    finally:
        con.quit()
        stick.unlink()
        rows.ROOT = was


def install(o, rows, disk):
    """The disk, from the image's live system and its own installer: the plan is asked for its token, and the install is given it."""
    with open(disk, 'wb') as f:
        f.truncate(MIB << 20)
    with live(o, rows, o.out / 'install', disk, o.image) as con:
        print('LIVE system at its shell', flush=True)
        common = '--target nvme0n1 --seed rehearsal --user pax --games no --allow-list /tmp/allow' + {'ext3': '', 'ext4': ' --ext4-preview'}[o.root]
        plan = con.command(f'pax-install --dry-run {common}', 2, 600) or ''
        token = re.search(r'^confirmation (.+)$', plan, re.M)
        need(token, f'the installer made no plan: {plan[-600:]}')
        need(token[1].endswith(' ' + o.root), f'the installer plans another root than {o.root}: {token[1]}')
        said = con.command(f'pax-install --install {common} --confirm "{token[1]}"; echo INSTALL-EXIT-$?', 3, 3000) or ''
        need('INSTALL-EXIT-0' in said.splitlines(), f'the installer did not finish: {(said or con.text(1500))[-1500:]}')
    print(f'INSTALLED by the image\'s own installer: {token[1]}', flush=True)


def upgrade_menu(text):
    """A stick's upgrade entry alone, started at once, and whether it is the stick's own. One without gets the entry PAX's images have."""
    own = [m[0] for m in re.finditer(r'(?m)^/.*\n(?:[ \t]+.*\n?)+', text) if re.search(r'(?m)^\s*cmdline:.*\bpax\.upgrade\b', m[0])]
    entry = own[0] if own else ('/PAX: upgrade the installed system\n    protocol: limine\n    path: boot():/boot/pax\n    cmdline: quiet pax.upgrade\n'
                                '    module_path: boot():/boot/initramfs.cpio\n    module_path: boot():/pax/install-targets\n')
    return 'timeout: 0\nverbose: yes\nserial: yes\n\n' + entry, bool(own)


def upgraded(s, o, image):
    """The upgrade by a stick, as a person does it: its upgrade entry, then `pax-install --upgrade`. The exit, and what it said."""
    s.n += 1
    out = s.top / f'stick-{s.n}'

    def prepare(stick):
        at = f'{stick}@@{STICK_ESP}'
        menu = subprocess.run(['mtype', '-i', at, '::' + MENU], capture_output=True, text=True, timeout=60)
        text, own = upgrade_menu(menu.stdout)
        print(f'STICK {s.tag} {out.name}: {"its own upgrade entry" if own else "it has no upgrade entry, so one is put there"}', flush=True)
        for path, what in ((MENU, text), ('/pax/install-targets', TARGET + '\n')):
            (out / 'text').write_text(what)
            run('mcopy', '-o', '-i', at, out / 'text', '::' + path)
    with live(o, s.rows, out, s.img, image, prepare) as con:
        line = f'UPGRADE /dev/nvme0n1 {TARGET[6:].replace(" serial=", " ")} rehearsal'
        said = con.command(f'pax-install --upgrade --allow-list /tmp/allow --seed rehearsal --confirm "{line}" < /dev/null; echo UPGRADE-EXIT-$?', 5, 1800)
        need(said is not None, f'the upgrade did not end: {con.text(1500)}')
    # After an upgrade the installer asks whether to restart, and the exit stands behind its prompt.
    end = re.search(r'UPGRADE-EXIT-(\d+)$', said, re.M)
    need(end, f'the upgrade has no exit: {said[-600:]}')
    for x in said.splitlines():
        if re.search(r'pxg|^pax-install: |^client: |^Upgrade complete|^Nothing to change|UPGRADE-EXIT', x):
            print(f'STICK {s.tag} {out.name}: {x.rstrip()}', flush=True)
    return int(end[1]), said


def shown(con, title, seconds):
    """Whether the boot menu shows an entry. UEFI draws it piece by piece, with screen codes in the middle of a word."""
    end = time.monotonic() + seconds
    while title not in G['normalized'](con.seen):
        if time.monotonic() > end or not con.running():
            return False
        con.pump(0.1)
    return True


class Installed(S['System']):
    """The copy of the installed disk, with the rows of self_upgrade.System on what the image brought."""

    def __init__(self, o, rows):
        self.o, self.rows, self.n, self.leg, self.fs = o, rows, 0, o.leg, '?'
        self.tag, self.patience, self.waited, self.server = f'{"STAND-IN " if o.stand_in else ""}{o.leg}', 300, None, None
        self.top, self.password, self.names = o.out / 'guest', secrets.token_hex(16), {}
        self.k = SimpleNamespace(clients=SimpleNamespace(name=self.name, names=self.names))
        self.img, self.part, self.planted = self.top / 'disk.img', self.top / 'root.part', False
        self.top.mkdir()
        self.copied()

    def copied(self):
        self.planted = False
        run('cp', '--sparse=always', self.o.disk, self.img)
        self.esp, self.at = partitions(self.img)
        cut_out(self.img, self.at, self.part)
        run('e2fsck', '-fn', self.part)
        shadow = read(self.part, 'etc/shadow').decode()
        need(re.search(r'^root:', shadow, re.M), 'root has no line in etc/shadow')
        tree = self.top / 'tree'
        (tree / 'etc').mkdir(parents=True)
        hashed = S['T']['hashed'](self.password)
        (tree / 'etc/shadow').write_text(re.sub(r'(?m)^root:[^:]*:', lambda m: f'root:{hashed}:', shadow, count=1))
        (tree / 'etc/shadow').chmod(0o600)
        plant(self.part, tree)
        shutil.rmtree(tree)

    def name(self, data):
        return 'absent' if data is None else self.names.get(sha(data), 'other')

    def menu(self):
        p = subprocess.run(['mtype', '-i', f'{self.img}@@{self.esp[0]}', '::' + MENU], capture_output=True, text=True, timeout=60)
        need(p.returncode == 0, 'the boot partition has no menu: ' + p.stderr[-200:])
        return p.stdout

    def ready(self):
        """The prepared root goes back into the disk, and the image's own client says what it is."""
        client = self.top / 'client'
        client.write_bytes(read(self.part, CLIENT))
        client.chmod(0o755)
        put_back(self.part, self.img, self.at)
        self.part.unlink()

        def ask(*a):
            return subprocess.run([client, *a], capture_output=True, text=True, timeout=60).stdout.split()
        said = ask('version')
        need(said[:1] == ['paxage'], 'the image has no bin/pxg that runs here')
        return SimpleNamespace(release=said[1], digest=sha(client.read_bytes()), compare=lambda a, b: int(ask('compare', a, b)[0]))

    def image(self):
        """What a PAX image has to bring."""
        both = [read(self.part, p) for p in (CLIENT, RECOVERY)]
        say(f'{self.tag} image-copies', bool(both[0]) and both[0] == both[1],
            f'{CLIENT} has {len(both[0])} bytes, {sha(both[0])[:16]}; {RECOVERY} has {len(both[1])}, {sha(both[1])[:16]}')
        for row, p in ('client', CLIENT), ('recovery', RECOVERY):
            text = debugfs(self.part, f'stat /{p}')
            parts = (r'Type: (\S+)', r'Mode:\s+(\d+)', r'User:\s+(\d+)', r'Group:\s+(\d+)', r'Links: (\d+)')
            got = [m[1] if m else '?' for m in (re.search(x, text) for x in parts)]
            say(f'{self.tag} image-{row}-mode', got == ['regular', '0755', '0', '0', '1'], f'{p}: {got}')
        say(f'{self.tag} image-anchor', sha(read(self.part, PIN[1:])) == ANCHOR, f'{PIN} is not the published root')
        listed = entries(self.menu())
        have = [i for i, (_, words) in enumerate(listed) if WORD in words]
        say(f'{self.tag} image-entry', len(have) == 1 and have[0] > 0, f'the menu: {listed}')
        need(len(have) == 1, 'there is no single maintenance entry to start')

    def machine(self, out):
        extra = ['-m', '2048M', '-device', 'virtio-net-pci,netdev=net']
        if self.server:
            hours, minutes = divmod(60 + 10 * self.n, 60)
            extra += ['-rtc', f'base=2026-12-13T{hours:02}:{minutes:02}:00,clock=vm', '-netdev',
                      f'user,id=net,restrict=on,guestfwd=tcp:10.0.2.100:443-cmd:python3 -I {HERE / "relay.py"} {self.port}']
        else:
            extra += ['-rtc', 'base=utc,clock=host', '-netdev', 'user,id=net', '-object', f'filter-dump,id=dump,netdev=net,file={out / "net.pcap"}']
        return machine(out, *extra)

    def start(self, session, maintenance=True, more=()):
        """One start from the disk's own menu; its power is cut at the end of `session`."""
        self.n += 1
        out = self.top / f'start-{self.n}'
        out.mkdir()
        listed = entries(self.menu())
        if self.planted and not any(WORD in words for _, words in listed):
            print(f'MENU {self.tag}: the system took the planted entry away before start-{self.n}', flush=True)
            self.entry()
            listed = entries(self.menu())
        self.rows.ARGS = SimpleNamespace(leg=self.leg, accel=self.o.accel)
        with self.machine(out):
            con = self.rows.Console(out, self.img)
        try:
            if maintenance:
                at = next(i for i, (_, words) in enumerate(listed) if WORD in words)
                need(shown(con, listed[at][0], 180), 'the menu never showed the maintenance entry')
                how = choose(con, listed[at][0])
                print(f'MENU {self.tag} start-{self.n}: {listed[at][0]!r} selected and started by {how}', flush=True)
            answer = session(con)
        finally:
            con.quit()
            log = out / 'serial.log'
            data = log.read_bytes()
            log.write_bytes(data.replace(self.password.encode(), b'[removed]'))
        need(self.password.encode() not in data, 'the console echoed the password')
        text = G['normalized'](data)
        found = re.search(r'^root: .* on /: (ext[34]), read-write', text, re.M)
        need('PANIC' not in text and found, f'start {self.n}: a panic, or no journalled root')
        self.fs = found[1]
        for x in S['told'](text):
            print(f'CONSOLE {self.tag} start-{self.n}: {x}', flush=True)
        if (out / 'net.pcap').exists():
            for c in P['capture'](out / 'net.pcap')['connections']:
                print(f'NETWORK start-{self.n}: {c["sni"] or c["to"]} {c["bytes_in"]} bytes in', flush=True)
        return answer, text

    def enter(self, con):
        found = con.wait('Maintenance root password: |' + G['LOGIN'] + '|' + G['RESCUE'], self.patience)
        need(found and found[0].startswith(b'Maintenance'), f'no question for the maintenance password, but {found and found[0]}')
        con.type(self.password)
        need(con.wait(G['MAINT'], 60), 'authentication did not open maintenance')

    def ask(self, con, row, line, code, *words, absent=()):
        at = con.cursor
        ok = super().ask(con, row, line, code, *words, absent=absent)
        if not ok and not self.o.stand_in and NET.search(G['normalized'](con.seen[at:con.cursor])):
            raise SiteUnusable(f'the network failed during {line!r}, so the row before this one is no verdict')
        return ok

    def offline(self, change=None):
        with patch.dict(S['T'], out_of=lambda img, part: cut_out(img, self.at, part)):
            return super().offline(change)

    def files(self):
        """Every file of the stopped root with its owner, mode and content, and the boot partition as it is."""
        part, to, out = self.top / 'b.part', self.top / 'all', {}
        cut_out(self.img, self.at, part)
        run('e2fsck', '-fy', part, codes=(0, 1))
        to.mkdir()
        run('debugfs', '-R', f'rdump / {to}', part)
        part.unlink()
        for p in sorted(to.rglob('*')):
            t = p.lstat()
            what = os.readlink(p) if p.is_symlink() else sha(p.read_bytes()) if p.is_file() else ''
            out['/' + p.relative_to(to).as_posix()] = (oct(t.st_mode), t.st_uid, t.st_gid, what)
        shutil.rmtree(to)
        need('/' + CLIENT in out and len(out) > 100, f'the root was not read: {len(out)} names')
        cut_out(self.img, self.esp, part)
        out['the boot partition'] = sha(part.read_bytes())
        part.unlink()
        return out

    def entry(self):
        """One menu entry more, on the boot partition of the copy."""
        (self.top / 'menu').write_text(with_maintenance(self.menu()))
        run('mcopy', '-o', '-i', f'{self.img}@@{self.esp[0]}', self.top / 'menu', '::' + MENU)
        self.planted = True
        print(f'PLANTED {self.tag}: a maintenance entry, last in the boot menu', flush=True)

    def shipped(self):
        """What the image had, before anything is put there."""
        both = [read(self.part, p) for p in (CLIENT, RECOVERY)]
        program = self.top / 'client'
        program.write_bytes(both[0])
        program.chmod(0o755)
        said = subprocess.run([program, 'version'], capture_output=True, text=True, timeout=60).stdout.strip() if both[0] else 'no client'
        print(f'AS-SHIPPED {self.tag}: {said}; recovery copy {"absent" if not both[1] else "equal" if both[0] == both[1] else "another program"}', flush=True)
        print(f'AS-SHIPPED {self.tag}: menu {entries(self.menu())}', flush=True)

    def paired(self, own):
        """Whether the image brings the release the test repository has, in both places."""
        both = [read(self.part, p) for p in (CLIENT, RECOVERY)]
        asked = self.top / 'asked'
        asked.write_bytes(both[0])
        asked.chmod(0o755)
        said = subprocess.run([asked, 'version'], capture_output=True, text=True, timeout=60).stdout.split() if both[0] else []
        asked.unlink()
        return bool(both[0]) and both[0] == both[1] and said[1:2] == [own.removesuffix('-1')]

    def close(self):
        if self.server:
            H['TLS']['stop'](self.server)
        for p in (self.img, self.part, self.top / 'client', self.top / 'www'):
            shutil.rmtree(p) if p.is_dir() else p.unlink(missing_ok=True)


def planted(s, tree):
    plant(s.part, tree)
    for p in sorted(tree.rglob('*')):
        if p.is_file():
            print(f'PLANTED {s.tag}: /{p.relative_to(tree)}', flush=True)
    shutil.rmtree(tree)


def listed_as(text, client):
    """The installer's manifest with both copies as this client: what it says when the image brought them."""
    for path in (CLIENT, RECOVERY):
        text, n = re.subn(rf'(?m)^(f 0755 0 0) \d+ [0-9a-f]{{64}} /{re.escape(path)}$', rf'\1 {len(client)} {sha(client)} /{path}', text)
        need(n == 1, f'the installer\'s manifest has {n} lines for /{path}')
    return text


def brought(s, ct, own):
    """What the image would bring."""
    if s.paired(own):
        print(f'KEPT {s.tag}: the image\'s own client and recovery copy', flush=True)
    else:
        tree = s.top / 'tree'
        for p in (CLIENT, RECOVERY):
            (tree / p).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ct.BIN, tree / p)
            (tree / p).chmod(0o755)
        (tree / MANIFEST).parent.mkdir(parents=True)
        (tree / MANIFEST).write_text(listed_as(read(s.part, MANIFEST).decode(), ct.BIN.read_bytes()))
        planted(s, tree)
    if any(WORD in words for _, words in entries(s.menu())):
        print(f'KEPT {s.tag}: the image\'s own maintenance entry', flush=True)
    else:
        s.entry()


def repository(s, o, site):
    """A test repository in the place of the public one, trusted at generation 0."""
    if not s.server:
        s.ca = H['TLS']['Authority'](H['TLS']['openssl_binary']()[0], o.out / 'ca', 'private-test')
        shutil.copytree(site.made.repo, s.top / 'www/pax')
        s.server, s.port = H['TLS']['serve'](s.top / 'www', *s.ca.leaf('test', ['DNS:pkg.lupp.us']))
    tree = s.top / 'tree'
    (tree / 'etc').mkdir(parents=True)
    H['prepare'](tree, o, SimpleNamespace(pinned=None), 'install', s.ca, site.made.trust)
    planted(s, tree)


# ------------------------------------------------------------------ the rows

def waiting(new, old):
    return f'client: {new} is on trial, and {old} stays as the recovery copy. To finish: exit, then retry, or restart'


def passed(new):
    return f'client: {new} passed its trial and is the recovery copy too'


def first(s, client):
    """The machine as its owner has it: a client, and never a package."""
    s.says('first-start', s.ordinary(), LOGIN)

    def session(con):
        s.enter(con)
        s.ask(con, 'first-status', 'status', 1, 'paxage: pending-unreadable var/lib/paxage/transactions (absent: var/lib/paxage)')
        if not s.ask(con, 'first-init', INIT, 0, 'init ok'):
            raise ValueError('not enrolled, so nothing more can be asked')
        s.ask(con, 'first-state', 'status', 0, 'generation 0 (privileged)', absent=['client', 'installed'])
        s.ask(con, 'first-verify', 'verify', 0, 'verify ok')
    s.start(session)
    s.holds('first-init', client, client)
    s.says('first-next', s.ordinary(), IDLE, ENTERED, LOGIN)
    s.holds('first-next', client, client, left=False)


def rehearse(s, site, release):
    new, own = site.new, site.own

    def label(v):
        return s.names[site.files[v]]

    def done(v):
        return f'active {v} {label(v)}', 'trial -', 'attempt 0', 'failed -'
    s.says('before', s.ordinary(), IDLE, ENTERED, LOGIN)

    def up(con):
        s.enter(con)
        if not s.ask(con, 'up', 'install pxg', 0, 'install ok generation=1', waiting(new, release)):
            raise ValueError('the new client was not put in place')
        s.ask(con, 'up-on-trial', 'status', 1, f'client {release}; {new} is on trial: exit, then retry, or restart')
        s.ask(con, 'up-closed', f'install {site.other}', 1, 'paxage: client-trial: …')
        s.says('up-accept', s.retry(con)[:3], IDLE, passed(new), ENTERED)
        s.ask(con, 'up-status', 'status', 0, f'client {new}')
        s.ask(con, 'up-then-install', f'install {site.other}', 0, 'install ok generation=2', absent=['client'])
        s.ask(con, 'up-then-verify', 'verify', 0, 'verify ok')
    s.start(up)
    s.holds('up', label(new), label(new), *done(new))
    s.says('quiet', s.ordinary(), IDLE, ENTERED, LOGIN)
    s.holds('quiet', label(new), label(new), *done(new), left=False)
    generation = 3
    if site.floor:
        def floor(con):
            s.enter(con)
            s.ask(con, 'floor', f'install pxg={TOO_OLD}', 11, 'install ok generation=3', f'paxage: client-no-trial {TOO_OLD}: …')
            s.ask(con, 'floor-status', 'status', 0, f'client {new}')
        s.start(floor)
        s.holds('floor', label(new), label(new), *done(new))
        generation = 4
    else:
        print(f'SKIP {s.tag} floor: the test repository has no client from before the trial', flush=True)

    def step(row, line, receipt, to, old):
        def session(con):
            s.enter(con)
            if not s.ask(con, row, line, 0, receipt, waiting(to, old)):
                raise ValueError(f'{to} was not put in place')
        s.start(session)
        s.holds(f'{row}-waiting', label(to), label(old), f'active {old} {label(old)}', f'trial {to} {label(to)}', 'attempt 0', 'failed -')
        s.says(f'{row}-start', s.ordinary(), IDLE, passed(to), ENTERED, LOGIN)
        s.holds(f'{row}-start', label(to), label(to), *done(to))
    step('back', f'install pxg={own}', f'install ok generation={generation}', own, new)
    step('again', 'upgrade pxg', f'upgrade ok generation={generation + 1}', new, own)

    def last(con):
        s.enter(con)
        s.ask(con, 'last-status', 'status', 0, f'client {new}')
        s.ask(con, 'last-verify', 'verify', 0, 'verify ok')
    s.start(last)


def over(s, o, site, release, client):
    """A stick upgrades this machine while a client is on trial: it must refuse and write nothing. After one start it may."""
    new = site.new
    label = s.names[site.files[new]]
    done = f'active {new} {label}', 'trial -', 'attempt 0', 'failed -'

    def up(con):
        s.enter(con)
        if not o.stand_in and not s.ask(con, 'over-init', INIT, 0, 'init ok'):
            raise ValueError('not enrolled, so nothing more can be asked')
        if not s.ask(con, 'over-up', f'install pxg={new}', 0, 'install ok generation=1', waiting(new, release)):
            raise ValueError('the new client was not put in place')
    s.start(up)
    s.holds('over-placed', label, client, f'active {release} {client}', f'trial {new} {label}', 'attempt 0', 'failed -')
    aside = s.top / 'aside.img'
    run('cp', '--sparse=always', s.img, aside)
    before = s.files()
    code, said = upgraded(s, o, o.over)
    after = s.files()
    changed = sorted(n for n in {*before, *after} if before.get(n) != after.get(n))
    say(f'{s.tag} over-refused', code != 0 and bool(ONCE.search(said)), f'exit {code}; no line {ONCE.pattern!r}')
    say(f'{s.tag} over-untouched', not changed, f'{len(changed)} changed: {changed[:12]}')
    if changed:
        d = s.offline()
        print(f'FOUND {s.tag} after that upgrade: client={d.client} recovery={d.recovery} record={d.record}', flush=True)
        try:
            print(f'FOUND {s.tag} at the start after it: {s.ordinary()}', flush=True)
        except ValueError as e:
            print(f'FOUND {s.tag} at the start after it: {e}', flush=True)
        run('cp', '--sparse=always', aside, s.img)
        print(f'PUT BACK {s.tag}: the disk from before that upgrade, for the rows that follow', flush=True)
    aside.unlink()
    s.says('over-start', s.ordinary(), IDLE, passed(new), ENTERED, LOGIN)
    s.holds('over-start', label, label, *done)
    code, said = upgraded(s, o, o.over)
    say(f'{s.tag} over-upgrade', code == 0 and bool(re.search('^(Upgrade complete|Nothing to change): ', said, re.M)), f'exit {code}')
    d = s.offline()
    say(f'{s.tag} over-pair', d.client == d.recovery != 'absent', f'client={d.client} recovery={d.recovery} record={d.record}')
    s.says('over-after', s.ordinary(), IDLE, ENTERED, LOGIN)

    def last(con):
        s.enter(con)
        s.ask(con, 'over-status', 'status', 0, 'client …')
        s.ask(con, 'over-verify', 'verify', 0, 'verify ok')
    s.start(last)


def go(o, s):
    if o.stand_in:
        ct = FX['transactions']()
        ct.BIN, ct.WORK = ROOT / 'target/static/paxage', o.out
        said = subprocess.run([ct.BIN, 'version'], capture_output=True, text=True, timeout=60).stdout.split()
        site = private(o, ct, said[1])
        s.shipped()
        brought(s, ct, site.own)
    s.image()
    o.roots = read(s.part, CA)
    client = s.ready()
    if not o.stand_in:
        site = public(o, client)
    print(f'VERSIONS {s.tag} image={client.release} own={site.own} new={site.new}', flush=True)
    # The image's build and the package's build of one release need not have the same bytes.
    s.names[client.digest] = 'image'
    if 'first' in o.rows:
        first(s, 'image')

    def fresh():
        s.copied()
        if o.stand_in:
            brought(s, ct, site.own)
            repository(s, o, site)
        s.ready()
    if o.stand_in and 'whole' in o.rows:
        fresh()
    s.names.update({site.files[site.own]: 'own', site.files[site.new]: 'new'})
    if 'whole' in o.rows:
        if not o.stand_in and 'first' not in o.rows:
            raise ValueError('the whole rehearsal goes on from the rows `first`')
        rehearse(s, site, client.release)
    if o.over:
        fresh()
        over(s, o, site, client.release, s.names[client.digest])


def runner(o, name, *words):
    """A directory with PAX's own QEMU runner, given these words first and time enough for an install."""
    at = o.out / f'runner-{name}'
    (at / 'tools').mkdir(parents=True)
    tool = at / 'tools/qemu-run'
    tool.write_text('#!/usr/bin/env python3\nimport os,sys\na=sys.argv[1:]\na[a.index("--timeout")+1]="3600"\n'
                    f'p={str(o.pax / "tools/qemu-run")!r}\nos.execv(p, [p, *{list(words)!r}, *a])\n')
    tool.chmod(0o755)
    return at


def pax_console(o):
    """The console of PAX's own tests."""
    spec = importlib.util.spec_from_file_location('pax_init', o.pax / 'tests/mpx5-init.d/rows.py')
    rows = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rows)
    return rows


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    path = {'type': lambda x: Path(x).resolve()}
    for name in ('pax', 'out'):
        p.add_argument('--' + name, required=True, **path)
    given = p.add_mutually_exclusive_group(required=True)
    given.add_argument('--image', **path)
    given.add_argument('--disk', **path)
    p.add_argument('--keep', **path)
    p.add_argument('--root', choices=['ext3', 'ext4'], default='ext3')
    p.add_argument('--over', **path)
    p.add_argument('--rows', type=lambda x: x.split(','), default=['first', 'whole'])
    p.add_argument('--leg', choices=['bios', 'uefi'], default='uefi')
    p.add_argument('--accel', default='kvm')
    p.add_argument('--ahead', default='')
    p.add_argument('--stand-in', action='store_true')
    p.add_argument('--new', **path)
    o = p.parse_args()
    need(os.geteuid() == 0, 'requires an isolated container and its root')
    os.umask(0o022)
    os.environ['MTOOLS_SKIP_CHECK'] = '1'
    o.out.mkdir(parents=True)
    s = None
    try:
        rows = pax_console(o)
        if o.image:
            o.disk = o.keep or o.out / 'installed.img'
            install(o, rows, o.disk)
        # The installed disk is the machine's NVMe one.
        rows.ROOT = runner(o, 'installed', '--boot-nvme')
        s = Installed(o, rows)
        go(o, s)
    except SiteUnusable as e:
        print(f'SITE-UNUSABLE {e}', flush=True)
        return 75
    except (OSError, ValueError, StopIteration, subprocess.SubprocessError) as e:
        say(f'{s.tag if s else o.leg} stopped', False, f'{type(e).__name__} {e}')
    finally:
        if s:
            s.close()
        if o.image and not o.keep and o.disk:
            o.disk.unlink(missing_ok=True)
    failed = S['say'].__globals__['failed']
    print(f'{s.tag if s else o.leg} rehearsal rows: {failed} failed', flush=True)
    return int(bool(failed))


if __name__ == '__main__':
    sys.exit(main())
