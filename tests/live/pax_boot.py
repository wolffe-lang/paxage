#!/usr/bin/env python3
"""The shipped client against PAX's shipped pax-boot, on one real disk in a PAX guest. Linux/KVM.

    pax_boot.py --pax PAX --tools TOOLS --stick STICK --out OUT [--group NAME]... [--session installed,rescue]
                [--fs ext3,ext4] [--leg bios,uefi] [--accel kvm]

PAX is a PAX source tree: its own rows' helpers make the disk as its installer does. TOOLS holds that tree's pax-boot,
paxfat, paxgpt and pax-rescue, static. The rest is as in target_lock.py. The disk's boot partition has one kernel and
its root has a newer kernel package, so pax-boot has a kernel to copy. In `installed` the disk is the second one of a
running system; in `rescue` it is the only one, and PAX's own `pax-rescue mount` mounts it.

    both             pax-boot stopped while its real paxfat writes, the client beside it; then the other way round
    killed           pax-boot killed there: only the update lock, held by paxfat, is left to keep the client out
    killed-unmarked  the same on a disk that has no update lock yet, where paxfat holds the root directory
    loop             both started together, each first in turn and with a growing lead: supporting evidence, not a proof
"""
import argparse
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
T = runpy.run_path(str(HERE / 'target_lock.py'))
FX, need, run, say, Said = (T[n] for n in ('FX', 'need', 'run', 'say', 'Said'))
LOCK, CLAIM, GOOD, FREE, RECORD, MIB = (T[n] for n in ('LOCK', 'CLAIM', 'GOOD', 'FREE', 'RECORD', 'MIB'))
AT = '/mnt/target'
TOOLS = ('pax-boot', 'paxfat', 'paxgpt', 'pax-rescue')
THEIR_LOCK, THEIR_CLAIM = 'another program holds the update lock', 'another program has locked the root directory'
NEW = 'boot PAX 2-1 default (trial)'
KERNEL = 'usr/lib/pax/kernel/2-1/pax'
ROUNDS = 40


class Script(T['Script']):
    def __init__(self, repo, ct, fs, session):
        super().__init__(repo, ct, fs)
        self.session = session

    def begin(self):
        if self.session == 'rescue':
            self.tool('rescue-mount', '/bin/pax-rescue', ['mount', '/dev/vda2'], 0, f'mounted read-write at {AT}')
        else:
            self.mount('/dev/vdb2', AT)

    def end(self):
        if self.session == 'rescue':
            self.tool('rescue-umount', '/bin/pax-rescue', ['umount'], 0, f'unmounted from {AT}')
        else:
            self.do('umount', AT)

    def tool(self, row, program, args, code, *words, how='ask', absent=()):
        self.do(how, row, program, *args)
        self.answer(row, code, words, absent)

    def boot(self, row, verb, code, *words, how='ask'):
        self.tool(row, '/bin/pax-boot', ['--root', AT, verb], code, *words, how=how)

    def catch(self, row):
        self.do('catch', row, 'paxfat', 'copy', '/bin/pax-boot', '--root', AT, 'sync')
        self.line(f'{row}-caught', f'CAUGHT {row}: yes')

    def refused(self, name, word, how):
        """Every command of the client is refused by that lock, and writes nothing."""
        self.do('sum', name + '-before', AT)
        for verb in ('rescue', 'status', 'verify'):
            self.ask(f'{name}-{verb}', AT, verb, 7, word, how=how)
        self.do('sum', name + '-after', AT)
        self.same(name + '-unchanged', name + '-before', name + '-after')

    def settled(self, name, record=True):
        """The client then does its work, and pax-boot finds the boot partition in step with it."""
        self.ask(f'{name}-rescue', AT, 'rescue', 0, 'rescue: nothing to do', absent=['warning'])
        self.show(f'{name}-record', f'{AT}/{RECORD}', GOOD if record else 'absent')
        self.ask(f'{name}-verify', AT, 'verify', 0, 'verify ok')


def both(s):
    s.begin()
    s.catch('boot')
    s.probe('boot-holds', AT, 'lock=busy/busy claim=busy/busy own=free/free')
    s.refused('beside-boot', CLAIM, 'beside')
    s.do('release', 'boot')
    s.answer('boot', 0, (NEW,), ())
    s.probe('boot-lets-go', AT, FREE)
    s.settled('after-boot')
    s.boot('in-step', 'sync', 0, 'in step')
    s.stop('client', 'read', AT, 'rescue')
    s.boot('beside-client-sync', 'sync', 7, THEIR_CLAIM, how='beside')
    s.boot('beside-client-hook', 'boot', 7, THEIR_CLAIM, how='beside')
    s.resume('client', 'go', 0, 'rescue: nothing to do')
    s.boot('after-client', 'sync', 0, 'in step')
    s.end()


def orphan(s, marked):
    s.begin()
    s.catch('boot')
    s.do('kill', 'boot')
    s.answer('boot', 265, (), ())
    s.line('writer-left', 'ORPHAN boot: T')
    held = 'lock=busy/busy claim=free/free' if marked else 'lock=none/none claim=busy/busy'
    s.probe('writer-holds', AT, held + ' own=free/free')
    s.refused('beside-writer', LOCK if marked else CLAIM, 'ask')
    s.boot('next-boot', 'sync', 7, THEIR_LOCK if marked else THEIR_CLAIM)
    s.do('letgo', 'writer', AT)
    s.line('writer-lets-go', f'LETGO writer: lock={"free" if marked else "none"} claim=free')
    s.settled('then', marked)
    s.boot('then-boot', 'sync', 0, NEW)
    s.end()


def loop(s):
    s.begin()
    s.ask('first-rescue', AT, 'rescue', 0, 'rescue: nothing to do')
    s.boot('first-boot', 'sync', 0, NEW)
    client = ['/bin/pxg', 'rescue', '--root', AT]
    s.do('race', 'loop', ROUNDS, f'{AT}/{RECORD}', len(client), *client, '/bin/pax-boot', '--root', AT, 'sync')

    def check(said):
        got = next((x for x in said.all if x.startswith('RACE loop: ')), '')
        m = re.fullmatch(r'RACE loop: first (\d+)/(\d+)/0 second (\d+)/(\d+)/0 neither 0 last-other 0', got)
        n = [int(x) for x in m.groups()] if m else [0] * 4
        return bool(m) and n[0] > 0 and n[2] > 0 and n[0] + n[1] == n[2] + n[3] == ROUNDS, f'{got!r}'
    s.checks.append(('only-0-or-7', check))
    s.settled('then')
    s.boot('in-step', 'sync', 0, 'in step')
    s.end()


GROUPS = {'both': both, 'killed': lambda s: orphan(s, True), 'killed-unmarked': lambda s: orphan(s, False), 'loop': loop}


def package_tree(ct, work, pb):
    """A root the client set up, with a kernel package newer than the boot partition's kernel. The loader's files come with
    the image, as in PAX's own rows: the client does not work on an installed system where a package owns them."""
    top = ct.fixture_dir(work / 'boot-inputs')
    ct.fixture_dir(top / 'packages')
    repo = ct.Repo(top)
    repo.setup()
    kernels, efi, bios = (pb['blob']('kernel 1-1', 1 << 20), pb['blob']('kernel 2-1', 12 << 20)), \
        pb['blob']('efi', 65536), pb['blob']('bios', 65536)
    repo.publish([ct.Package('pax-kernel', '2-1', {KERNEL: ('file', 0o644, kernels[1])})])
    root = work / 'boot-tree'
    root.mkdir(mode=0o755)
    for args in (('init', '--repo', repo.url, '--pinned-root', repo.pinned, '--arch', ct.ARCH, '--slot', ct.SLOT),
                 ('install', 'pax-kernel')):
        p = ct.pxg(args[0], '--root', root, *args[1:], '--now', ct.NOW)
        need(p.returncode == 0, f'{args[0]}: {ct.describe(p)}')
    need((root / KERNEL).read_bytes() == kernels[1], 'the kernel package is not in place')
    (root / 'usr/lib/limine').mkdir(mode=0o755)
    for name, data in (('BOOTX64.EFI', efi), ('limine-bios.sys', bios)):
        ct.put(root / 'usr/lib/limine' / name, data, 0o644)
    return root, kernels, efi, bios


def target(o, ct, pb, base, top, fs, marked):
    """The installed disk: PAX's own partitions and boot files, and the client's root in its second partition."""
    tree, (old, _new), efi, bios = base
    d, img = top / 'made', top / 'b.img'
    d.mkdir()
    ident = pb['make_disk'](d, img, f'{top.name}', old, efi, bios, root_mib=MIB, profile=fs)
    root = top / 'tree'
    run('cp', '-a', tree, root)
    if marked:
        ct.mark(root, ident)
    else:
        (root / 'etc/pax-install').mkdir(parents=True)
    part = top / 'b.part'
    T['volume'](root, part, fs)
    start = 514 if fs == 'ext4' else 66
    run('dd', f'if={part}', f'of={img}', 'bs=1M', f'seek={start}', 'conv=notrunc,sparse', 'status=none')
    shutil.rmtree(root)
    part.unlink()
    return img, start


def after(tag, pb, top, img, start, new):
    """What the two programs left: a sound root, and a sound boot partition that starts the new kernel."""
    part = top / 'b.part'
    run('dd', f'if={img}', f'of={part}', 'bs=1M', f'skip={start}', f'count={MIB}', 'conv=sparse', 'status=none')
    run('e2fsck', '-fy', part, codes=(0, 1))
    p = subprocess.run(['e2fsck', '-fn', str(part)], capture_output=True, text=True, timeout=300)
    say(f'{tag} root-sound', p.returncode == 0, p.stdout[-300:])
    part.unlink()
    esp = pb['Esp'](img)
    text = (esp.read('/boot/limine/limine.conf') or b'').decode(errors='replace')
    entries = pb['kernel_entries'](text)
    say(f'{tag} boot-partition-sound', esp.problems() == [], f'{esp.problems()}')
    say(f'{tag} boot-partition-new', bool(entries) and entries[0][:2] == ('PAX 2-1', 'boot():/boot/pax-2-1') and
        esp.read('/boot/pax-2-1') == new, f'{entries}')


def guest_run(o, ct, repo, pb, v, trees, base, guest, group, session, fs, leg):
    tag, top = f'{session}-{fs}-{leg} {group}', o.out / f'{group}-{session}-{fs}-{leg}'
    top.mkdir()
    s = Script(repo, ct, fs, session)
    GROUPS[group](s)
    script = '\n'.join(s.lines) + '\n'
    img, start = target(o, ct, pb, base, top, fs, group != 'killed-unmarked')

    def tools(root):
        for name in TOOLS:
            shutil.copyfile(o.tools / name, root / 'bin' / name)
            (root / 'bin' / name).chmod(0o755)
    stick, conf, module, disks = T['stick_copy'](o), top / 'limine.conf', '', [img]
    fat = f'{stick}@@2097152'
    if session == 'installed':
        system = trees.system('a', guest, script)
        tools(system)
        disks = [top / 'a.img', img]
        T['disk'](v, disks[0], 'a', system, fs)
        shutil.rmtree(system)
        line = f'root=/dev/vda2 rootfstype={fs} rw quiet init=/guest'
    else:
        memory = trees.fresh()
        for d in ('bin', 'dev', 'proc', 'sys', 'tmp', 'mnt/target', 'run', 'etc'):
            (memory / d).mkdir(parents=True)
        T['programs'](ct, memory, guest, script)
        tools(memory)
        T['archive'](memory, top / 'rows.cpio')
        shutil.rmtree(memory)
        run('mcopy', '-o', '-i', fat, top / 'rows.cpio', '::/boot/rows.cpio')
        module, line = '    module_path: boot():/boot/rows.cpio\n', 'quiet'
    conf.write_text(f'timeout: 0\n\n/Rows\n    protocol: limine\n    path: boot():/boot/pax\n{module}    cmdline: {line}\n')
    run('mcopy', '-o', '-i', fat, conf, '::/boot/limine/limine.conf')
    text, late = T['qemu'](o, stick, disks, leg, top)
    said = Said(text)
    for row, check in s.checks:
        say(f'{tag} {row}', *check(said))
    whole = 'SCRIPT end' in said.all and not late and not said.trouble and 'PANIC' not in text
    say(f'{tag} whole-run', whole, f'{late or ""} {said.trouble} {text[-300:]!r}')
    after(tag, pb, top, img, start, base[1][1])
    shutil.rmtree(top / 'made')
    for p in (*disks, top / 'rows.cpio', top / 'vars.fd'):
        p.unlink(missing_ok=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('pax', 'tools', 'stick', 'out'):
        p.add_argument('--' + name, type=Path, required=True)
    p.add_argument('--group', action='append', choices=list(GROUPS))
    p.add_argument('--session', default='installed,rescue')
    p.add_argument('--fs', default='ext3,ext4')
    p.add_argument('--leg', default='bios,uefi')
    p.add_argument('--accel', default='kvm')
    o = p.parse_args()
    need(os.geteuid() == 0, 'requires an isolated container and its root')
    o.pax, o.tools, o.out = (x.resolve() for x in (o.pax, o.tools, o.out))
    o.out.mkdir(parents=True)
    os.umask(0o022)
    ct = FX['transactions']()
    ct.BIN, ct.FPBIN = T['ROOT'] / 'target/static/paxage', T['ROOT'] / 'target/static/paxage-failpoint'
    repo = FX['publish'](ct, o.out)
    work = o.out / 'trees'
    work.mkdir()
    trees, v, guest = T['Trees'](ct, repo, work), T['tables'](), o.out / 'guest'
    run('cc', '-static', '-Wall', '-Wextra', '-Werror', '-Wno-format-truncation', '-O1', '-o', guest, HERE / 'target-lock.c')
    helper = o.pax / 'tests/mpx6-install.d/pax-boot.py'
    argv, sys.argv = sys.argv, [str(helper), str(o.tools / 'pax-boot'), str(o.out / 'pax-boot-rows'), str(o.tools)]
    pb = runpy.run_path(str(helper))
    sys.argv = argv
    base = package_tree(ct, work, pb)
    for group in o.group or list(GROUPS):
        for session in o.session.split(','):
            for fs in o.fs.split(','):
                for leg in o.leg.split(','):
                    try:
                        guest_run(o, ct, repo, pb, v, trees, base, guest, group, session, fs, leg)
                    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as e:
                        say(f'{session}-{fs}-{leg} {group} setup', False, f'{type(e).__name__} {e}')
    failed = say.__globals__['failed']
    print(f'pax-boot guest rows: {failed} failed', flush=True)
    return int(bool(failed))


if __name__ == '__main__':
    sys.exit(main())
