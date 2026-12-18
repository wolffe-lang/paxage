#!/usr/bin/env python3
"""The enrollment publish boundary, exercised on synthetic roots only."""
from pathlib import Path
import runpy
import tempfile

HERE = Path(__file__).resolve().parent
fx = runpy.run_path(str(HERE / 'fixture.py'))
ct = fx['transactions']()


def require(name, ok, detail):
    if not ok:
        raise SystemExit(f'FAIL {name} {detail}')
    print('PASS ' + name, flush=True)


with tempfile.TemporaryDirectory(dir=ct.ROOT / 'target') as tmp:
    work = Path(tmp)
    repo = fx['publish'](ct, work)
    for point in ['init-before-publish', 'init-after-publish']:
        root = work / point
        sentinel = root / 'var/lib/.paxage-init.1/keep'
        sentinel.parent.mkdir(parents=True)
        sentinel.write_bytes(b'unrelated')
        args = ['init', '--root', root, '--repo', repo.url, '--pinned-root', repo.pinned,
                '--arch', ct.ARCH, '--slot', ct.SLOT, '--now', ct.NOW]
        p = ct.pxg(*args, binary=ct.FPBIN, env={'PAXAGE_FAILPOINT': point + ':eio'})
        visible = (root / fx['STATE']).exists()
        require(point, p.returncode == 1 and point in p.stderr and visible == (point == 'init-after-publish'),
                f'state={visible} {ct.describe(p)}')
        if not visible:
            ct.ok(ct.pxg(*args), 'init-enrollment-retry', last='init ok')
        require(point + '-sentinel', sentinel.read_bytes() == b'unrelated', 'changed sibling')
        ct.ok(ct.pxg('rescue', '--root', root), point + '-idle', last='rescue: nothing to do')
        ct.ok(ct.pxg('install', '--root', root, 'paper=1-1', '--now', ct.NOW),
              point + '-trusted', last='install ok generation=1')
