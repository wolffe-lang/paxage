"""Keep the candidate tests honest: detect the wrong side, order and identity."""
from pathlib import Path
import os
import runpy
import tempfile
import unittest

HERE = Path(__file__).resolve().parent


class Observer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = runpy.run_path(str(HERE / 'fixture.py'))

    def test_recovery_order(self):
        judge = self.fixture['order']
        seq = ['rescue: undone t2', 'init: package recovery complete', 'STATE old', 'pax login: ']
        self.assertTrue(judge('\n'.join(seq), seq[0], 'old'))
        self.assertFalse(judge('\n'.join([seq[2], *seq[:2], seq[3]]), seq[0], 'old'))

    def test_missing_and_duplicate(self):
        judge = self.fixture['order']
        seq = ['rescue: undone t2', 'init: package recovery complete', 'STATE old', 'pax login: ']
        for bad in (seq[:-1], seq + [seq[2]], ['echo ' + seq[0], *seq[1:]], seq + ['PANIC'],
                    [*seq[:2], 'STATE new', seq[3]], [*seq, 'Package rescue> ']):
            with self.subTest(bad=bad):
                self.assertFalse(judge('\n'.join(bad), seq[0], 'old'))

    def test_link_partition(self):
        snap = self.fixture['inventory']
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            a, b = root / 'a', root / 'b'
            a.write_bytes(b'one')
            os.link(a, b)
            before = snap(root)
            b.unlink()
            b.write_bytes(a.read_bytes())
            self.assertNotEqual(before, snap(root), 'PXG-ORACLE-LINK')

    def test_inventory_includes_metadata_and_temps(self):
        snap = self.fixture['inventory']
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            f = root / 'item'
            f.write_bytes(b'one')
            f.chmod(0o644)
            before = snap(root)
            f.chmod(0o600)
            self.assertNotEqual(before, snap(root))
            f.chmod(0o644)
            f.write_bytes(b'two')
            self.assertNotEqual(before, snap(root))
            f.write_bytes(b'one')
            self.assertEqual(before, snap(root))
            (root / '.paxage-t2-0').touch()
            self.assertNotEqual(before, snap(root))

    def test_refusal_is_explicit_and_interactive(self):
        judge = self.fixture['blocked']
        why = 'rescue-malformed-intent'
        seq = ['paxage: ' + why + ' digest', 'Recovery blocked: rescue exited 9',
               'Package rescue> status', 'Recovery blocked: rescue exited 9', 'Package rescue> ']
        self.assertTrue(judge('\n'.join(seq), why))
        for bad in (seq[:3], seq + ['STATE old'], seq + ['pax login: '], seq + ['Package maintenance> '],
                    [seq[0].replace(why, 'live-root-unsupported'), *seq[1:]]):
            self.assertFalse(judge('\n'.join(bad), why))

    def test_no_policy_credit_for_failed_enrollment(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch
        guest = runpy.run_path(str(HERE / 'guest.py'))
        con = Mock(cursor=0, seen=b'')
        call = Mock(return_value=(1, ['paxage: live-root-unsupported']))
        with patch.dict(guest['enroll'].__globals__, command=call):
            results = guest['enroll'](con, SimpleNamespace(url='file:///fixture'), 'unused')
        self.assertEqual([(name, success) for name, success, _ in results],
                         [('NOW', False), ('NETWORK', False), ('INIT', False)])
        self.assertEqual(call.call_count, 3)

    def test_no_policy_credit_for_collisions(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch
        guest = runpy.run_path(str(HERE / 'guest.py'))
        con = Mock(cursor=0, seen=b'')
        cases = self.fixture['POLICY']
        answers = [(1, ['paxage: live-root-clock']), (1, ['paxage: live-root-repository']), (0, ['init ok'])]
        answers += [(1, ['paxage: unowned-collision bin/pxg'])] * len(cases)
        answers += [(1, [])] * 7
        with patch.dict(guest['enroll'].__globals__, command=Mock(side_effect=answers)):
            results = guest['enroll'](con, SimpleNamespace(url='file:///fixture'), 'unused')
        self.assertTrue(all(ok for _, ok, _ in results[:3]))
        self.assertEqual({k for k, ok, _ in results if not ok and k.startswith('POLICY-')},
                         {'POLICY-' + k.upper() for k in cases})

    def test_bad_pair_needs_its_own_refusal(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch
        guest = runpy.run_path(str(HERE / 'guest.py'))
        for case in ('pair-link', 'pair-mismatch'):
            for reason in ('live-root-pair', 'live-root-unsupported'):
                con = Mock(cursor=0, seen=b'')
                call = Mock(return_value=(1, ['paxage: ' + reason]))
                with patch.dict(guest['enroll'].__globals__, command=call):
                    out = guest['enroll'](con, SimpleNamespace(url='file:///fixture'), 'unused', case)
                self.assertEqual([(n, ok) for n, ok, _ in out], [(case.upper(), reason == 'live-root-pair')])
                self.assertEqual(call.call_count, 1)

    def test_signed_case_inventory(self):
        cases = self.fixture['POLICY']
        for name in ('client', 'rescuer', 'boot-route', 'login', 'init', 'boot-hook', 'upgrade-hook',
                     'account-file', 'account-action', 'set-id', 'indirect'):
            self.assertIn(name, cases)
        self.assertEqual(len(set(cases.values())), len(cases))


if __name__ == '__main__':
    unittest.main()
