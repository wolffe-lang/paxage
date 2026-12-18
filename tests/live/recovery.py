#!/usr/bin/env python3
"""Recovery prerequisites for a live client. No live-root invocation or VM.

Build the normal binaries with tools/build, then run python3 -I tests/live/recovery.py.
This standalone suite is expected to expose defects, not to turn them into passes.
"""
from pathlib import Path
import os
import runpy
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def main():
    fx = runpy.run_path(str(HERE / 'fixture.py'))
    ct = fx['transactions']()
    snapshot = fx['inventory']
    failed = []

    def row(name, ok, detail=''):
        if not ok:
            failed.append(name)
        print(('PASS ' if ok else 'FAIL ') + name + ('' if ok else ' ' + detail), flush=True)

    def rescue(root):
        return ct.pxg('rescue', '--root', root)

    def refused(root, name, diagnostic):
        before = snapshot(root)
        p = rescue(root)
        same = before == snapshot(root)
        row(name, p.returncode == 9 and diagnostic in p.stderr and not p.stdout and same,
            f'expected=9 {diagnostic} unchanged={same} {ct.describe(p)}')

    def repeat(root, name, first, wanted):
        a = rescue(root)
        one = snapshot(root)
        b = rescue(root)
        two = snapshot(root)
        verified = ct.pxg('verify', '--root', root)
        row(name, a.returncode == b.returncode == verified.returncode == 0
            and a.stdout == f'rescue: {first}\n' and b.stdout == 'rescue: nothing to do\n'
            and wanted == one == two and verified.stdout == 'verify ok\n',
            f'first={ct.describe(a)} second={ct.describe(b)} exact={wanted == one == two} verify={verified.returncode}')

    os.umask(0o022)
    with tempfile.TemporaryDirectory(dir=ROOT / 'target') as tmp:
        work = Path(tmp)
        repo = fx['publish'](ct, work)
        ct.WORK = work / 'work'
        roots = ct.Roots(repo)
        base = roots.ready('published', 'paper=1-1')
        # Generation records authored independently must match the client's own.
        for generation in (0, 1):
            path = base / fx['STATE'] / 'generations' / str(generation) / 'db.pxg'
            expected = fx['database'](repo, generation, 'privileged' if ct.PRIVILEGED else 'logical')
            if path.read_bytes() != expected:
                raise ValueError('seed disagrees with published database ' + str(generation))
        row('PXG-SEED-DB', True)
        # Exercise the real remove path through the pointer decision. An
        # injected post-rename error preserves its exact intent and backups.
        done = roots.copy(base, 'decision')
        result = ct.pxg('remove', '--root', done, 'paper', binary=ct.FPBIN,
                        env={'PAXAGE_FAILPOINT': 'commit-renamed:eio'})
        db = fx['database'](repo, 2, 'privileged' if ct.PRIVILEGED else 'logical')
        state = done / fx['STATE']
        tx = state / 'transactions/t2'
        if not (result.returncode == 1 and 'commit-renamed: io' in result.stderr
                and (state / 'generations/2/db.pxg').read_bytes() == db
                and (state / 'current').read_bytes() == fx['pointer'](2, db)
                and (tx / 'intent').read_bytes() == fx['intent'](db, 'finish')
                and (tx / 'backup/0').read_bytes() == fx['PAPER']):
            raise ValueError('the fixture disagrees with the production remove records')
        row('PXG-SEED-DECISION', True)
        config = roots.ready('ordinary-config', 'ordinary-config')
        row('PXG-SYNTHETIC-CONFIG', (config / 'etc/paper.conf').read_bytes() == b'paper=true\n')
        for case, outcome, target in [('idle', 'nothing to do', 'old'), ('discard', 'discarded t2', 'old'),
                                      ('undo', 'undone t2', 'old'), ('finish', 'finished t2', 'new')]:
            root = work / case
            fx['seed'](ct, repo, root, case, privileged=ct.PRIVILEGED)
            control = work / ('expected-' + case)
            fx['seed'](ct, repo, control, target, privileged=ct.PRIVILEGED)
            repeat(root, 'PXG-SEED-' + case.upper(), outcome, snapshot(control))
        for case, name, why in [('bad-intent', 'PXG-SEED-BAD-INTENT', 'rescue-malformed-intent'),
                                ('missing-backup', 'PXG-SEED-MISSING-BACKUP', 'rescue-missing-backup'),
                                ('action', 'PXG-INTENT-ACTION', 'rescue-malformed-intent'),
                                ('duplicate', 'PXG-INTENT-DUPLICATE', 'rescue-malformed-intent'),
                                ('index', 'PXG-INTENT-INDEX', 'rescue-malformed-intent'),
                                ('current-tx', 'PXG-CURRENT-TX', 'rescue-ambiguous-generation'),
                                ('manifest-missing', 'PXG-MANIFEST-MISSING', 'rescue-ambiguous-generation')]:
            root = work / case
            fx['seed'](ct, repo, root, case, privileged=ct.PRIVILEGED)
            refused(root, name, why)
        # Synthetic absence is intentionally idle. Only an enrolled *live*
        # disk needs the stronger missing-state rule, checked at actual boot.
        missing = work / 'missing-tx'
        fx['seed'](ct, repo, missing, 'missing-tx', privileged=ct.PRIVILEGED)
        p = rescue(missing)
        row('PXG-SYNTHETIC-MISSING-TX', p.returncode == 0 and p.stdout == 'rescue: nothing to do\n', ct.describe(p))

        # The file set, modes and hard-link equivalence classes must all be
        # unchanged after a precommit rollback. Trust freshness is separate.
        for name in ('PXG-TEMP-PREEXISTING', 'PXG-LINK-PREIMAGE', 'PXG-ROLLBACK-CONTROL'):
            root = roots.copy(base, name)
            if name == 'PXG-TEMP-PREEXISTING':
                (root / '.paxage-t2-0').write_bytes(b'unrelated\n')
            if name == 'PXG-LINK-PREIMAGE':
                os.link(root / 'paper.txt', root / 'also-paper.txt')
            before = snapshot(root, package_only=True)
            p = ct.pxg('install', '--root', root, 'paper=2-1', '--now', ct.NOW,
                       binary=ct.FPBIN, env={'PAXAGE_FAILPOINT': 'generation:eio'})
            after = snapshot(root, package_only=True)
            changed = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
            reason = ('generation: io' in p.stderr and 'rolled back' in p.stderr)
            if name == 'PXG-TEMP-PREEXISTING':
                reason |= 'temporary-conflict' in p.stderr or 'create paper.txt' in p.stderr
            if name == 'PXG-LINK-PREIMAGE':
                reason |= 'untracked-hardlink' in p.stderr
            row(name, p.returncode == 1 and reason and not changed,
                f'changed={changed[:5]} {ct.describe(p)}')

        trace = ct.pxg('remove', '--root', roots.copy(base, 'trace'), 'paper',
                       binary=ct.FPBIN, env={'PAXAGE_FAILPOINT': 'trace'})
        if trace.returncode or trace.stdout.splitlines()[-1:] != ['remove ok generation=2']:
            raise ValueError('trace setup: ' + ct.describe(trace))
        points = [p for p, _ in ct.trace_points(trace)]
        for name, left, wanted, right in [('SETUP', 'capacity', 'transaction-ready', 'stage'),
                                          ('BACKUP', 'backup:0', 'backups-synced', 'intent-written'),
                                          ('VALIDATE', 'apply:0', 'validate', 'generation')]:
            row('PXG-HOOK-' + name, points.count(wanted) == 1 and points.index(left) < points.index(wanted) < points.index(right),
                f'expected {wanted} once between {left} and {right}; saw={points.count(wanted)}')
        # Every signed policy fixture must be valid without the new live-only
        # restrictions. A packing or signature error is not a policy witness.
        for key, package in fx['POLICY'].items():
            root = roots.ready('control-' + key)
            p = ct.pxg('install', '--root', root, package, '--now', ct.NOW)
            row('PXG-SYNTHETIC-' + key.upper(), p.returncode == 0 and 'install ok generation=1' in p.stdout, ct.describe(p))
        print(f'recovery: {len(failed)} failing rows', flush=True)
    return int(bool(failed))


if __name__ == '__main__':
    sys.exit(main())
