"""Deterministic, bounded format-v1 inputs for the manifest budget rows."""

import hashlib
import os

DIGEST = '00' * 32
LISTS = ('packages', 'baselines', 'residuals', 'proposals', 'accounts', 'directories', 'pending')


def sha(data):
    return hashlib.sha256(data).hexdigest()


def file(path, kind='file', mode=420, owner=0, group=0, target=''):
    digest = DIGEST if kind == 'file' else ''
    return (f'file {{ path: "{path}", type: "{kind}", mode: {mode}, owner: {owner}, '
            f'group: {group}, length: 0, sha256: "{digest}", target: "{target}" }}')


def manifest(files=(), configs=(), name='sample', features=''):
    return (f'manifest {{ schema: 1, features: [{features}], name: "{name}", version: "1-1", arch: "x86_64", '
            f'slot: "default", license: "MIT", sources: [source {{ name: "src", sha256: "{DIGEST}", length: 0 }}], '
            f'buildinfo: "{DIGEST}", installed_bytes: 0, installed_inodes: {len(files)}, '
            'requires: [], optional: [], provides: [], conflicts: [], replaces: [], '
            f'files: [{", ".join(files)}], configs: [{", ".join(configs)}], actions: [] }}\n').encode()


def mixed(groups):
    # Forward hard links and configs hit late in the wire-order inventory; reverse path order too.
    paths = [f'etc/é{i:04d}' for i in reversed(range(groups))]
    links = [file(f'bin/l{i:04d}', 'hardlink', target=p) for i, p in enumerate(paths)]
    return manifest(links + [file(p) for p in paths], [f'"{p}"' for p in paths])


def regular(count, name='sample', dirs=()):
    return manifest([file(p, 'dir', mode=493) for p in dirs] +
                    [file(f'usr/share/{name}/f{i:04d}') for i in range(count)], name=name)


def make_rescue(root):
    """One logical generation; immutable copies as stored by a real transaction."""
    state = root / 'var/lib/paxage'
    gen = state / 'generations/1'
    (gen / 'manifests').mkdir(parents=True)
    (state / 'transactions').mkdir()
    (state / 'lock').touch(mode=0o600)
    packages = []
    for i in range(254):
        name = f'p{i:03d}'
        raw = regular(200, name)
        digest = sha(raw)
        last = gen / 'manifests' / digest
        last.write_bytes(raw)
        packages.append(f'installed {{ name: "{name}", version: "1-1", arch: "x86_64", slot: "default", '
                        f'reason: "explicit", manifest: "{digest}" }}')
    lists = ', '.join(f'{key}: [{", ".join(packages) if key == "packages" else ""}]' for key in LISTS)
    ownership = 'privileged' if os.geteuid() == 0 else 'logical'
    db = ('database { schema: 1, features: [], generation: 1, transaction: "t1", arch: "x86_64", '
          f'slot: "default", repository: "/repo", ownership: "{ownership}", ' + lists + ' }\n').encode()
    (gen / 'db.pxg').write_bytes(db)
    (state / 'current').write_text(f'current {{ schema: 1, features: [], generation: 1, '
                                   f'database: "{sha(db)}", transaction: "t1" }}\n')
    return last
