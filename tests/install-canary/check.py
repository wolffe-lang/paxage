"""Offline rows: existing signed repositories and recorded process/file inputs. No signing."""
import hashlib
import json
from pathlib import Path
import runpy
import shutil
import sys
import tempfile
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
FIXTURE = json.loads((HERE / 'rows.json').read_text())
SIGNED = REPO / FIXTURE['repository']
ALPHA = dict(name='alpha', version='1-1', arch='x86_64', slot='default', reason='explicit')


def expect_failure(api, stage, diagnostic, callback):
    try:
        callback()
    except api.Failure as exc:
        if exc.stage == stage and diagnostic in str(exc):
            return
        raise AssertionError(f'wanted {stage}: {diagnostic}; got {exc.stage}: {exc}') from exc
    raise AssertionError(f'wanted {stage}: {diagnostic}; got success')


def run_rows(api, pxg, work, env):
    failures = []

    def row(name, callback):
        case = work / name
        case.mkdir()
        try:
            callback(case)
        except (api.Failure, AssertionError, NotImplementedError, OSError, ValueError) as exc:
            failures.append(name)
            print(f'FAIL install-canary-{name} {type(exc).__name__}: {exc}', flush=True)
        else:
            print(f'PASS install-canary-{name}', flush=True)

    def init(case, source):
        repo = case / 'repo'
        shutil.copytree(SIGNED / source, repo)
        root = case / 'root'
        api.init_root(pxg, root, repo.as_uri(), SIGNED / 'pinned-root.json', env, now=FIXTURE['now'])
        return root, repo

    def control(case):
        root, _ = init(case, 'baseline')
        api.assert_status(pxg, root, env, 0, [])
        baseline = api.tree(root)
        api.install(pxg, root, 'alpha=1-1', env, now=FIXTURE['now'])
        api.assert_status(pxg, root, env, 1, [ALPHA])
        if api.authenticated_inventory(pxg, root, 'alpha', '1-1', env) != []:
            raise AssertionError('the signed control is an empty package')
        api.verify(pxg, root, env)
        api.remove(pxg, root, 'alpha', env)
        api.assert_status(pxg, root, env, 2, [])
        api.assert_clean(root, baseline)

    def refused_install(case, spec):
        root, repo = init(case, spec['repository'])
        payload = repo / 'targets' / FIXTURE['object']
        if spec['mutation'] == 'change-payload':
            raw = payload.read_bytes()
            payload.write_bytes(bytes([raw[0] ^ 1]) + raw[1:])
        elif spec['mutation'] == 'drop-payload':
            payload.unlink()
        expect_failure(api, 'install', spec['diagnostic'],
                       lambda: api.install(pxg, root, spec['spec'], env, now=FIXTURE['now']))
        api.assert_status(pxg, root, env, 0, [])

    def pinned_digest(case):
        path = case / 'pinned-root.json'
        raw = (SIGNED / 'pinned-root.json').read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        path.write_bytes(raw)
        api.checked_pin(path, digest, len(raw))
        path.write_bytes(bytes([raw[0] ^ 1]) + raw[1:])
        expect_failure(api, 'pin', 'sha256', lambda: api.checked_pin(path, digest, len(raw)))

    def binary(case, program):
        path = case / 'sample'
        raw = program.encode()
        path.write_bytes(raw)
        path.chmod(0o700)
        return path, {'type': 'file', 'length': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}

    def installed_digest(case):
        path, record = binary(case, FIXTURE['program'])
        api.verify_binary(path, record)
        raw = path.read_bytes()
        path.write_bytes(raw.replace(b'1.0', b'9.0'))
        expect_failure(api, 'installed-bytes', 'sha256', lambda: api.verify_binary(path, record))

    def binary_failure(case):
        path, _ = binary(case, FIXTURE['broken_program'])
        expect_failure(api, 'execute', 'exit=42', lambda: api.exercise(path, FIXTURE['version_output'], env))

    def dirty_root(case):
        baseline = api.tree(case)
        (case / 'leftover').symlink_to('missing')  # a dangling link counts as a leftover
        expect_failure(api, 'clean-root', 'leftover', lambda: api.assert_clean(case, baseline))

    row('fixture-install-remove', control)
    for spec in FIXTURE['install_failures']:
        row(spec['row'], lambda case, spec=spec: refused_install(case, spec))
    row('pinned-digest', pinned_digest)
    row('installed-digest', installed_digest)
    row('binary-control', lambda case: api.exercise(binary(case, FIXTURE['program'])[0], FIXTURE['version_output'], env))
    row('binary-failure', binary_failure)
    row('dirty-root', dirty_root)
    return 1 if failures else 0


if __name__ == '__main__':
    # Development entry point for an already authenticated pxg. The workflow uses
    # the main script's --self-test, which checks the release pin before these rows.
    api = SimpleNamespace(**runpy.run_path(str(REPO / 'tools/check-install-canary')))
    with tempfile.TemporaryDirectory(prefix='fixture.') as temp:
        work = Path(temp).resolve()
        home = work / 'home'
        home.mkdir()
        env = dict(HOME=str(home), TMPDIR=str(work), PATH='/usr/bin:/bin', SHELL='/bin/sh', LC_ALL='C')
        sys.exit(run_rows(api, Path(sys.argv[1]).resolve(), work, env))
