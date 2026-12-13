"""Boot payloads must carry the account fixtures check-transactions reads at import."""
from pathlib import Path
import runpy
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]
work = ROOT / 'target'
work.mkdir(exist_ok=True)
with tempfile.TemporaryDirectory(dir=work) as tmp:
    d = Path(tmp)
    for binary in ('paxage', 'paxage-failpoint'):
        (d / binary).touch()
    payload = runpy.run_path(str(ROOT / 'tools/check-powercut'))['payload']
    with tarfile.open(payload(d, {}, d)) as tar:
        for name in ('base-passwd', 'base-group'):
            rel = 'tests/accounts/' + name
            if 'paxage/' + rel not in tar.getnames() or tar.extractfile('paxage/' + rel).read() != (ROOT / rel).read_bytes():
                raise SystemExit('FAIL powercut-account-input ' + name)
print('PASS powercut-account-input')
