#!/usr/bin/env python3
"""Linux/KVM only: drive the real installed gate and two production pxg copies.

Run in an isolated build container. Uses a fresh disk per case, fixed RTC,
no guest NIC and a disposable signed repository. This is a state fixture,
not a power cut. A missing prerequisite is never a client refusal.
"""
import argparse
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

HERE = Path(__file__).resolve().parent
FX = runpy.run_path(str(HERE / 'fixture.py'))
CASES = {'idle': ('nothing to do', 'old'), 'discard': ('discarded t2', 'old'),
         'undo': ('undone t2', 'old'), 'finish': ('finished t2', 'new'),
         'bad-intent': ('rescue-malformed-intent', None),
         'missing-backup': ('rescue-missing-backup', None),
         'missing-tx': ('pending-unreadable', None)}
OFFLINE = {'offline-' + k: k for k in ('idle', 'discard', 'undo', 'finish', 'bad-intent')}
OFFLINE['offline-other'] = 'idle'
ENROLL = ('enroll', 'pair-link', 'pair-mismatch')
# A kernel trial PAX rolled back: the database still names the failed kernel. kernel-reconcile boots its disk twice.
# kernel-unsettled holds a directory among the reserves: the reconciliation commits, its cleanup stops, and startup must
# not go on. With the directory gone, the next boot finishes it and the one after is idle.
KERNEL = ('kernel-reconcile', 'kernel-no-reserve', 'kernel-unsettled')
STRAY = 'var/lib/paxage/kernel-reserve/stray'
KERNEL_FILE = 'usr/lib/pax/kernel/{}/pax'
NO_RESERVE = 'rescue: kernel not reconciled: no-reserve; at the maintenance prompt run: install pax-kernel=1-1'
MAINT = 'Package maintenance> '
RESCUE = 'Package rescue> '
LOGIN = 'pax login: '
DENIAL = 'paxage: live-root-unsupported'


def run(*args, data=b''):
    return subprocess.run(list(map(str, args)), input=data, capture_output=True, check=True, timeout=180).stdout


def need(ok, why):
    if not ok:
        raise ValueError(why)


def normalized(data):
    return re.sub(r'\x1b\[[0-9;?=<>]*[A-Za-z]', '', data.decode(errors='replace')).replace('\r', '')


def kernel_history(ct, top, root, elf, case):
    """The client's own history, made on the host against a local repository: pax-kernel 1-1, whose file is the
    kernel this guest boots, then 2-1, whose cleanup keeps 1-1's package as the reserve. Then what PAX's rollback
    of the 2-1 trial leaves, with the origin an offline image's: the database's repository is the official one and
    there is no trust state. Returns the observer's expectations: the kernel file kept and the directory gone."""
    work = ct.fixture_dir(top / 'kernel-inputs')
    ct.fixture_dir(work / 'packages')
    repo = ct.Repo(work)
    repo.setup()
    two = b'pax kernel 2-1\n' * 4096
    repo.publish([ct.Package('pax-kernel', '1-1', {KERNEL_FILE.format('1-1'): ('file', 0o644, elf)})])
    root.mkdir(mode=0o755)
    for verb, *args in [('init', '--repo', repo.url, '--pinned-root', repo.pinned, '--arch', ct.ARCH, '--slot', ct.SLOT),
                        ('install', 'pax-kernel')]:
        p = ct.pxg(verb, '--root', root, *args, '--now', ct.NOW)
        need(p.returncode == 0, f'{verb}: {ct.describe(p)}')
    repo.publish([ct.Package('pax-kernel', '2-1', {KERNEL_FILE.format('2-1'): ('file', 0o644, two)})])
    p = ct.pxg('upgrade', '--root', root, '--now', ct.NOW)
    need(p.returncode == 0 and p.stdout.splitlines()[-1:] == ['upgrade ok generation=2'], 'upgrade: ' + ct.describe(p))
    d, f = FX['sha'](elf), FX['sha'](two)
    for version, digest in [('1-1', d), ('2-1', f)]:
        manifest = repo.built[('pax-kernel', version)][0].read_bytes()
        need(ct.kernel_record_sha(manifest, version) == digest, 'kernel record ' + version)
    state = root / FX['STATE']
    pointer = (state / 'current').read_bytes()
    for db in sorted((state / 'generations').glob('*/db.pxg')):
        data = db.read_bytes()
        new, n = re.subn(rb'repository: "[^"]*"', b'repository: "' + FX['OFFICIAL'].encode() + b'"', data)
        need(n == 1, f'one repository in {db}')
        pointer = pointer.replace(FX['sha'](data).encode(), FX['sha'](new).encode())
        db.write_bytes(new)
    need(pointer.count(b'generation: 2,') == 1 and FX['sha']((state / 'generations/2/db.pxg').read_bytes()).encode()
         in pointer, 'current pointer')
    (state / 'current').write_bytes(pointer)
    shutil.rmtree(state / 'trust')
    if case == 'kernel-no-reserve':
        # A kernel replaced before the reserve existed.
        shutil.rmtree(state / 'kernel-reserve', ignore_errors=True)
    if case == 'kernel-unsettled':
        (root / STRAY).mkdir()
    (root / 'var/lib/pax-boot').mkdir(parents=True)
    (root / 'var/lib/pax-boot/state').write_text(ct.BOOT_STATE.format(d=d, f=f, e='e' * 64))
    keep, gone = ('1-1', '2-1') if case != 'kernel-no-reserve' else ('2-1', '1-1')
    return {'kernel': elf if keep == '1-1' else two, 'kernel-path': ('/' + KERNEL_FILE.format(keep)).encode(),
            'kernel-gone': f'/usr/lib/pax/kernel/{gone}'.encode()}


def image(opts, ct, repo, case, top, password, prepare=None):
    root = top / 'tree'
    if case in KERNEL:
        checks = kernel_history(ct, top, root, opts.elf.read_bytes(), case)
    for d in ('run', 'dev', 'proc', 'sys', 'root', 'tmp', 'var/lib', 'var/log', 'var/run',
              'etc/pax-boot.d', 'usr/lib/pax-recovery', 'bin', 'checks'):
        (root / d).mkdir(parents=True, exist_ok=True)
    (root / 'etc/pax-run').write_text('/bin/login\n')
    (root / 'etc/passwd').write_text('root:x:0:0:root:/root:/bin/sh\n')
    (root / 'etc/group').write_text('root:x:0:\n')
    for binary in ['login', 'init']:
        shutil.copyfile(opts.bin / binary, root / 'bin' / binary)
        (root / 'bin' / binary).chmod(0o755)
    for dest in ['bin/pxg', 'usr/lib/pax-recovery/pxg']:
        shutil.copyfile(ct.BIN, root / dest)
        (root / dest).chmod(0o755)
        need(ct.sha(root / dest) == ct.sha(ct.BIN), 'mismatched production executable')
    helper = root / 'usr/lib/pax-recovery/pxg'
    need(not os.path.samefile(root / 'bin/pxg', helper), 'linked rescue pair')
    # These two fresh disks test enrollment only. No recovery is pending.
    if case == 'pair-link':
        helper.unlink()
        os.link(root / 'bin/pxg', helper)
    elif case == 'pair-mismatch':
        shutil.copyfile(opts.bin / 'observer', helper)
        need(ct.sha(helper) != ct.sha(ct.BIN), 'mismatch control is identical')
    observer = root / 'etc/pax-boot.d/observer'
    shutil.copyfile(opts.bin / 'observer', observer)
    observer.chmod(0o755)
    cmdline = 'quiet root=/dev/vda rootfstype=ext3 rw'
    if case in ENROLL or prepare is not None:
        cmdline += ' pax.maintenance=pxg'
        shadow = run(opts.bin / 'mkshadow', '--cost', '14', '8', '1', data=f'root {password}\n'.encode())
        FX['put'](root / 'etc/shadow', shadow)
    if prepare is not None:
        prepare(root)
    elif case in ENROLL:
        # Preserve the signed repository's canonical path. Never transfer the
        # parent, which holds the ephemeral signing material and source tree.
        public = root / repo.repo.relative_to('/')
        shutil.copytree(repo.repo, public)
        shutil.copyfile(repo.pinned, root / 'checks/root.json')
        need(not list(public.rglob('*.key')), 'non-public fixture')
    elif case in CASES or case in OFFLINE:
        scenario = OFFLINE.get(case, case)
        origin = None
        if case in OFFLINE:
            # No NIC, CA bundle, repository, pin, trust state or normal client.
            (root / 'bin/pxg').unlink()
            origin = FX['OFFICIAL'] + ('other/' if case == 'offline-other' else '')
        FX['seed'](ct, repo, root, scenario, privileged=True, origin=origin)
        side = CASES[scenario][1]
        if side:
            n = 1 if side == 'old' else 2
            db = FX['database'](repo, n, 'privileged', origin)
            (root / 'checks/current').write_bytes(FX['pointer'](n, db))
            (root / 'checks/database').write_bytes(db)
            (root / 'checks/side').write_text(side)
    elif case in KERNEL:
        for name, data in checks.items():
            (root / 'checks' / name).write_bytes(data)
    disk = top / 'root.img'
    run('mke2fs', '-t', 'ext3', '-b', '4096', '-q', '-F', '-d', root, disk, '192M')
    run('e2fsck', '-fn', disk)
    if case in ENROLL or prepare is not None:
        # The image builder, not the source tree, decides whether two files
        # share an inode on the booted disk.
        def inode(path):
            result = run('debugfs', '-R', 'stat ' + path, disk)
            return re.search(rb'^Inode: (\d+)', result, re.M)[1]
        linked = inode('/bin/pxg') == inode('/usr/lib/pax-recovery/pxg')
        need(linked == (case == 'pair-link'), 'image changed the intended pair relationship')
    conf = top / 'boot.conf'
    conf.write_text('timeout: 0\nquiet: yes\n/PAX\n    protocol: limine\n    path: boot():/boot/pax\n    cmdline: ' + cmdline + '\n')
    iso = top / 'boot.iso'
    run(opts.pax / 'tools/mkimage', '--conf', conf, opts.elf, iso)
    return iso, disk


def command(con, line, timeout=90):
    start = con.cursor
    con.type(line)
    need(con.wait(MAINT, timeout), 'maintenance command did not return')
    output = normalized(con.seen[start:con.cursor])
    matches = re.findall(r'^pxg exit (-?\d+)$', output, re.M)
    need(len(matches) == 1, 'missing or multiple exit receipts')
    return int(matches[0]), output.splitlines()


def enroll(con, repo, password, case='enroll'):
    need(con.wait('Maintenance root password: ', 60), 'no maintenance authentication')
    con.type(password)
    need(con.wait(MAINT, 60), 'authentication did not open maintenance')
    tail = ' --pinned-root /checks/root.json --arch x86_64 --slot default'
    init = 'init --repo ' + repo.url + tail
    if case != 'enroll':
        code, lines = command(con, init)
        diagnostic = next((s for s in lines if s.startswith('paxage: ')), 'no diagnostic')
        return [(case.upper(), code == 1 and diagnostic == 'paxage: live-root-pair', f'exit={code} {diagnostic}')]
    answers = []
    for name, cmd, reason in [('NOW', init + ' --now ' + FX['NOW'], 'live-root-clock'),
                              ('NETWORK', 'init --repo https://example.invalid/repository' + tail, 'live-root-repository'),
                              ('INIT', init, '')]:
        code, lines = command(con, cmd)
        diagnostic = next((s for s in lines if s.startswith('paxage: ')), 'no diagnostic')
        ok = (code == 1 and diagnostic == 'paxage: ' + reason) if reason else (code == 0 and 'init ok' in lines)
        answers.append((name, ok, f'exit={code} {diagnostic}'))
        if reason and code == 0:
            raise ValueError('invalid input enrolled the root')
    if not answers[-1][1]:
        print('BLOCKED live package policy and lifecycle: enrollment failed', flush=True)
        return answers
    # Never mistake the generic root refusal, a file collision or a bad
    # signature for a policy decision. Run these only after real enrollment.
    for key, name in FX['POLICY'].items():
        code, lines = command(con, 'install ' + name)
        ok = code == 1 and any(s.startswith('paxage: live-root-policy ') for s in lines)
        answers.append(('POLICY-' + key.upper(), ok, f'exit={code}'))
    code, lines = command(con, 'status --json')
    reports = [json.loads(s) for s in lines if s.startswith('{')]
    empty = (len(reports) == 1 and reports[0].get('generation') == 0 and reports[0].get('pending') == ''
             and reports[0].get('ownership') == 'privileged' and reports[0].get('packages') == [])
    answers.append(('STATUS', code == 0 and empty, f'exit={code}'))
    for name, cmd, expected in [('INSTALL', 'install paper=1-1', 'install ok generation=1'),
                                ('REPLACE', 'install paper=2-1', 'install ok generation=2'),
                                ('CONFIG', 'install ordinary-config', 'install ok generation=3'),
                                ('VERIFY', 'verify', 'verify ok'),
                                ('REMOVE', 'remove paper ordinary-config', 'remove ok generation=4'),
                                ('RESCUE', 'rescue', 'rescue: nothing to do')]:
        code, lines = command(con, cmd)
        answers.append((name, code == 0 and expected in lines, f'exit={code}'))
    return answers


def boot(opts, ct, repo, case, console):
    top = opts.out / case
    top.mkdir()
    password = secrets.token_hex(16)
    iso, disk = image(opts, ct, repo, case, top, password)
    con = console(top, iso, disk)
    try:
        if case in ENROLL:
            answers = enroll(con, repo, password, case)
        else:
            need(con.wait('pax login: |Package rescue> ', 90), 'no gate outcome')
            if RESCUE.encode() in con.seen:
                con.type('status')
                need(con.wait(RESCUE, 30), 'no second rescue prompt')
    finally:
        con.quit()
        serial = top / 'serial.log'
        data = serial.read_bytes()
        if password.encode() in data:
            serial.write_bytes(data.replace(password.encode(), b'[removed]'))
            raise ValueError('unexpected input echo')
    text = normalized(data)
    need('PANIC' not in text and len(re.findall(r'^root: .* on /: ext3, read-write, data=ordered$', text, re.M)) == 1,
         'wrong root or failed boot')
    if case in ENROLL:
        need('STATE ' not in text and LOGIN not in text, 'service during maintenance')
        return answers
    if case == 'fresh':
        return [('FRESH', text.count('STATE fresh') == 1 and text.count(LOGIN) == 1 and RESCUE not in text
                 and text.index('STATE fresh') < text.index(LOGIN), 'fresh observer or login missing')]
    word, side = CASES[OFFLINE.get(case, case)]
    if case == 'offline-other':
        word, side = 'rescue-ambiguous-generation (live-root-repository)', None
    ok = FX['order'](text, 'rescue: ' + word, side) if side else FX['blocked'](text, word)
    cause = 'different boot outcome'
    if DENIAL in text.splitlines() and 'Recovery blocked: rescue exited 1' in text.splitlines() and RESCUE in text:
        cause = 'exit=1 ' + DENIAL
    return [('BOOT-' + case.upper(), ok, cause)]


def clear_stray(disk):
    """Offline: replay the stopped disk's journal, then take the directory away."""
    p = subprocess.run(['e2fsck', '-fy', str(disk)], capture_output=True, timeout=180)
    need(p.returncode in (0, 1), f'offline replay: {p.returncode}')
    run('debugfs', '-w', '-R', f'rmdir /{STRAY}', disk)
    run('e2fsck', '-fn', disk)


def kernel_boots(opts, ct, repo, case, console):
    """Boot the rolled-back root: the recovery copy reconciles, or says why not, before any service starts. The
    guest kernel measures the file it booted, and that file is pax-kernel 1-1's."""
    top = opts.out / case
    top.mkdir()
    iso, disk = image(opts, ct, repo, case, top, None)
    elf = opts.elf.read_bytes()
    texts = []
    later = {'kernel-reconcile': ['second'], 'kernel-unsettled': ['second', 'third']}.get(case, [])
    for out in [top] + [top / name for name in later]:
        if case == 'kernel-unsettled' and out.name == 'second':
            clear_stray(disk)
        con = console(out, iso, disk)
        try:
            need(con.wait('pax login: |Package rescue> ', 120), 'no gate outcome')
            if RESCUE.encode() in con.seen:
                con.type('status')
                need(con.wait(RESCUE, 30), 'no second rescue prompt')
        finally:
            con.quit()
        text = normalized((out / 'serial.log').read_bytes())
        need('PANIC' not in text and len(re.findall(r'^root: .* on /: ext3, read-write, data=ordered$', text, re.M)) == 1,
             'wrong root or failed boot')
        measured = set(re.findall(r'^kernel: \S+ sha256 ([0-9a-f]{64}), (\d+) bytes$', text, re.M))
        need(measured == {(FX['sha'](elf), str(len(elf)))}, f'the guest did not measure the booted file: {measured}')
        texts.append(text)

    def outcome(key, text, first):
        seen = [s for s in text.splitlines() if s.startswith(('rescue: ', 'init: package recovery', 'STATE ',
                                                              'pax login: ', 'Recovery blocked'))]
        return key, FX['order'](text, first, 'kernel'), f'saw {seen}'
    if case == 'kernel-no-reserve':
        return [outcome('KERNEL-NO-RESERVE', texts[0], NO_RESERVE)]
    if case == 'kernel-unsettled':
        first = [s for s in texts[0].splitlines() if s.startswith(('paxage: ', 'rescue: ', 'STATE ', 'pax login: ',
                                                                   'Recovery blocked'))]
        return [('KERNEL-UNSETTLED', FX['blocked'](texts[0], 'recovery-needed: t3 pending; '), f'saw {first}'),
                outcome('KERNEL-UNSETTLED-FINISHED', texts[1], 'rescue: finished t3'),
                outcome('KERNEL-UNSETTLED-IDLE', texts[2], 'rescue: nothing to do')]
    return [outcome('KERNEL-RECONCILE', texts[0], ct.RECONCILED),
            outcome('KERNEL-IDLE', texts[1], 'rescue: nothing to do')]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    for opt in ['pax', 'bin', 'elf', 'out']:
        ap.add_argument('--' + opt, type=Path, required=True)
    ap.add_argument('--leg', choices=['bios', 'uefi'], required=True)
    ap.add_argument('--fresh-only', action='store_true')
    ap.add_argument('--case', action='append', choices=['fresh', *ENROLL, *CASES, *OFFLINE, *KERNEL],
                    help='run only this case (repeatable), for isolated plant takes')
    args = ap.parse_args()
    need(os.geteuid() == 0 and Path('/dev/kvm').exists(), 'requires an isolated KVM container')
    args.out = args.out.resolve()
    args.out.mkdir(parents=True)
    os.umask(0o022)
    spec = importlib.util.spec_from_file_location('pax_init', args.pax / 'tests/mpx5-init.d/rows.py')
    rows = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rows)
    rows.ARGS = SimpleNamespace(leg=args.leg, accel='kvm')
    ct = FX['transactions']()
    ct.BIN = HERE.parents[1] / 'target/static/paxage'
    repo = FX['publish'](ct, args.out)
    red = 0
    for case in (['fresh'] if args.fresh_only else args.case or ['fresh', *ENROLL, *CASES, *OFFLINE, *KERNEL]):
        try:
            for key, ok, why in (kernel_boots if case in KERNEL else boot)(args, ct, repo, case, rows.Console):
                print(('PASS' if ok else 'FAIL') + f' PXG-LIVE-{key}-{args.leg}' + ('' if ok else ' ' + why), flush=True)
                red += int(not ok)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            print(f'FAIL SETUP-{case}-{args.leg} {exc}', flush=True)
            red += 1
    return int(bool(red))


if __name__ == '__main__':
    sys.exit(main())
