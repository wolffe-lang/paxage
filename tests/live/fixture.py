"""Disposable signed inputs, v1 state fixtures and independent observations.

Never copy the fixture work directory into a guest. Only its public repository,
separate public pin and the bootstrap state (no private keys) are inputs.
"""
import hashlib
import importlib.machinery
import importlib.util
import os
from pathlib import Path
import shutil
import stat

ROOT = Path(__file__).resolve().parents[2]
STATE = Path('var/lib/paxage')
CACHE = Path('var/cache/paxage')
NOW = '2026-12-13T00:00:00Z'
OFFICIAL = 'https://pkg.lupp.us/pax/'
PAPER = b'sheet one\n'
POLICY = {'client': 'reserved-client', 'rescuer': 'reserved-rescue', 'boot-route': 'boot-route',
          'login': 'login-file', 'init': 'init-file', 'boot-hook': 'boot-hook',
          'upgrade-hook': 'upgrade-hook', 'account-file': 'accounts', 'account-action': 'identity',
          'set-id': 'auth', 'indirect': 'via-dependency'}
TARGETS = {'client': 'bin/pxg', 'rescuer': 'usr/lib/pax-recovery/pxg', 'boot-route': 'etc/pax-run',
           'login': 'bin/login', 'init': 'bin/init', 'boot-hook': 'etc/pax-boot.d/example',
           'upgrade-hook': 'etc/pax-boot.d/pax-upgrade', 'account-file': 'etc/passwd'}


def transactions():
    loader = importlib.machinery.SourceFileLoader('fixture_transactions', str(ROOT / 'tools/check-transactions'))
    ct = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(ct)
    ct.NOW = NOW
    return ct


def publish(ct, work):
    fixture = ct.fixture_dir(work / 'public-inputs')
    ct.fixture_dir(fixture / 'packages')
    repo = ct.Repo(fixture)
    repo.setup()
    packages = [ct.Package('paper', version, {'paper.txt': ('file', 0o644, body)})
                for version, body in [('1-1', PAPER), ('2-1', b'sheet two\n')]]
    packages.append(ct.Package('ordinary-config', '1-1', {'etc': ('dir', 0o755),
                               'etc/paper.conf': ('file', 0o644, b'paper=true\n')}, configs=['etc/paper.conf']))
    for key, rel in TARGETS.items():
        files = {d.as_posix(): ('dir', 0o755) for d in Path(rel).parents if d != Path('.')}
        files[rel] = ('file', 0o644, b'fixture only\n')
        packages.append(ct.Package(POLICY[key], '1-1', files))
    packages.extend([ct.Package(POLICY['account-action'], '1-1', {}, actions=[('account', 'test-daemon')]),
                     ct.Package(POLICY['indirect'], '1-1', {}, requires=[ct.dep(POLICY['rescuer'])]),
                     ct.setid_package()])
    repo.publish(packages)
    p = ct.pxg('bootstrap', '--repo', repo.url, '--root', repo.pinned, '--state', fixture / 'bootstrap',
               '--now', NOW, fixture=True)
    if p.returncode or 'bootstrap ok' not in p.stdout:
        raise ValueError('bootstrap failed: ' + ct.describe(p))
    return repo


def sha(data):
    return hashlib.sha256(data).hexdigest()


def inventory(root, package_only=False):
    """Path identity, not archive ordering, timestamps or allocated inode numbers."""
    result, groups = {}, {}
    for path in sorted(root.rglob('*'), key=lambda p: os.fsencode(p.relative_to(root))):
        rel = path.relative_to(root)
        if package_only and any(rel.is_relative_to(prefix) for prefix in (STATE / 'trust', CACHE)):
            continue
        st = path.lstat()
        mode = st.st_mode
        data, links = '', ''
        if stat.S_ISREG(mode):
            data = (st.st_size, sha(path.read_bytes()))
            links = (st.st_nlink, groups.setdefault((st.st_dev, st.st_ino), rel.as_posix()))
        elif stat.S_ISLNK(mode):
            data = os.readlink(path)
        elif not stat.S_ISDIR(mode):
            raise ValueError('unexpected fixture entry ' + str(rel))
        result[rel.as_posix()] = (mode, st.st_uid, st.st_gid, data, links)
    return result


def manifest(repo):
    return repo.built[('paper', '1-1')][0].read_bytes()


def database(repo, generation, ownership, origin=None):
    name = origin if origin is not None else str(repo.repo.resolve())
    if any(c in name for c in '\n\r\t{}"\\'):
        raise ValueError('fixture repository needs a plain path')
    tx = '' if generation == 0 else f't{generation}'
    packages = ''
    if generation == 1:
        packages = ('installed { name: "paper", version: "1-1", arch: "x86_64", slot: "default", '
                    f'reason: "explicit", manifest: "{sha(manifest(repo))}" }}')
    return (f'database {{ schema: 1, features: [], generation: {generation}, transaction: "{tx}", '
            f'arch: "x86_64", slot: "default", repository: "{name}", ownership: "{ownership}", '
            f'packages: [{packages}], baselines: [], residuals: [], proposals: [], accounts: [], '
            'directories: [], pending: [] }\n').encode()


def pointer(generation, db, tx=None):
    if tx is None:
        tx = '' if generation == 0 else f't{generation}'
    return (f'current {{ schema: 1, features: [], generation: {generation}, database: "{sha(db)}", '
            f'transaction: "{tx}" }}\n').encode()


def intent(generation_two, case):
    # One regular file removed, with a separately persisted preimage.
    action = 'unknown' if case == 'action' else 'delete'
    index = '00' if case == 'index' else '0'
    old = f'file\t420\t0\t0\t{len(PAPER)}\t{sha(PAPER)}\t'
    new = 'absent\t0\t0\t0\t0\t\t'
    ops = [f'op\t{index}\t{action}\tpaper.txt\t{old}\t{new}\t1\n']
    if case == 'duplicate':
        ops.append(ops[0].replace('op\t0\t', 'op\t1\t'))
    body = ('paxage-intent\t1\ntransaction\tt2\nfrom\t1\nto\t2\n'
            f'database\t{sha(generation_two)}\nops\t{len(ops)}\n' + ''.join(ops)).encode()
    digest = '0' * 64 if case == 'bad-intent' else sha(body)
    return body + f'end\t{digest}\n'.encode()


def put(path, data, mode=0o600):
    path.write_bytes(data)
    path.chmod(mode)


def seed(ct, repo, root, case, privileged, origin=None):
    """Construct a snapshot, never an actual power cut. Validate it on the host first."""
    if case not in ('old', 'new', 'idle', 'discard', 'undo', 'finish', 'bad-intent', 'missing-backup',
                    'missing-tx', 'action', 'duplicate', 'index', 'current-tx', 'manifest-missing'):
        raise ValueError(case)
    root.mkdir(exist_ok=True)
    state = root / STATE
    for path in (state, state / 'generations', state / 'transactions', root / CACHE,
                 root / CACHE / '.part', root / CACHE / 'objects', root / CACHE / 'objects/sha256'):
        path.mkdir(parents=True, mode=0o700)
    if origin is None:
        shutil.copytree(repo.work / 'bootstrap', state / 'trust')
    # Offline recovery must not even need a readable trust directory.
    put(state / 'lock', b'')
    db = [database(repo, n, 'privileged' if privileged else 'logical', origin) for n in range(3)]
    pending = case in ('undo', 'finish', 'bad-intent', 'missing-backup', 'action', 'duplicate', 'index')
    committed = case in ('finish', 'new')
    for n in range(3 if pending or committed else 2):
        g = state / 'generations' / str(n)
        g.mkdir(mode=0o755 if n else 0o700)
        (g / 'manifests').mkdir(mode=0o700)
        put(g / 'db.pxg', db[n], 0o644)
        if n == 1 and case != 'manifest-missing':
            put(g / 'manifests' / sha(manifest(repo)), manifest(repo), 0o644)
    n = 2 if committed else 1
    put(state / 'current', pointer(n, db[n], 't9' if case == 'current-tx' else None))
    if not (pending or committed):
        put(root / 'paper.txt', PAPER, 0o644)
    if case == 'missing-tx':
        (state / 'transactions').rmdir()
    t = state / 'transactions/t2'
    if case == 'discard':
        t.mkdir(mode=0o700)
        put(t / 'sentinel', b'not prepared\n')
    if pending:
        t.mkdir(mode=0o700)
        for sub in ('stage', 'backup'):
            (t / sub).mkdir(mode=0o700)
        if case != 'missing-backup':
            put(t / 'backup/0', PAPER)
        if case == 'duplicate':
            put(t / 'backup/1', PAPER)
        put(t / 'intent', intent(db[2], case))
        if not committed:
            put(state / 'current.t2', pointer(2, db[2]))


def order(text, first, side):
    lines = text.replace('\r', '').splitlines()
    expected = [first, 'init: package recovery complete', 'STATE ' + side, 'pax login: ']
    return (not any(s in text for s in ('PANIC', 'Package rescue>', 'Package maintenance>'))
            and [s for s in lines if s.startswith(('rescue: ', 'init: package recovery', 'STATE ', 'pax login: '))] == expected)


def blocked(text, diagnostic):
    lines = text.replace('\r', '').splitlines()
    receipts = [s for s in lines if s.startswith(('paxage: ', 'Recovery blocked: ', 'Package rescue> '))]
    return (not any(s in text for s in ('PANIC', 'STATE ', 'pax login: ', 'Package maintenance>',
                                         'Maintenance root password:', 'init: package recovery complete'))
            and len(receipts) == 5 and receipts[0].startswith('paxage: ' + diagnostic)
            and receipts[1:] == ['Recovery blocked: rescue exited 9', 'Package rescue> status',
                                 'Recovery blocked: rescue exited 9', 'Package rescue> '])
