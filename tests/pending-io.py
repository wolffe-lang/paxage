"""Host checks for the pending-directory guest's evidence rules."""
from pathlib import Path
import runpy
import unittest

TOOLS = Path(__file__).resolve().parents[1] / 'tools'
TARGET = Path('/mnt/test/var/lib/paxage/transactions')
OPEN = 'openat(3</mnt/test/var/lib/paxage>, "transactions", O_RDONLY|O_DIRECTORY)'
READ = f'getdents64(4<{TARGET}>, 0x123, 32768)'
FAULT = ' = -1 EIO (Input/output error) (INJECTED)'


class Evidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.io = runpy.run_path(str(TOOLS / 'check-pending-io'))

    def test_first_enumeration_not_eof(self):
        trace = [READ.replace('/test/', '/other/') + ' = 0', READ + ' = 48', READ + ' = 0']
        self.assertEqual(self.io['ordinal'](trace, 'getdents64', TARGET), 2)
        trace[1] = READ + FAULT
        self.io['check_fault'](trace, 'getdents64', TARGET, 2)
        trace[1], trace[2] = READ + ' = 48', READ + FAULT
        with self.assertRaises(ValueError):
            self.io['check_fault'](trace, 'getdents64', TARGET, 3)

    def test_open_names_exact_parent_and_component(self):
        other = OPEN.replace('/test/', '/other/')
        trace = [other + ' = 4', OPEN.replace('transactions', 'transactions2') + ' = 5', OPEN + FAULT]
        self.io['check_fault'](trace, 'openat', TARGET, 3)
        for bad in ([other + FAULT], [OPEN + ' = 4'], [OPEN + FAULT] * 2,
                    [OPEN + FAULT.replace('EIO', 'EACCES')], [OPEN + FAULT.replace(' (INJECTED)', '')]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.io['check_fault'](bad, 'openat', TARGET, 1)

    def test_require_named_refusal_and_unchanged_state(self):
        why = 'paxage: pending-unreadable var/lib/paxage/transactions (walk-read var/lib/paxage/transactions)\n'
        judge = self.io['refusal']
        self.assertTrue(judge('rescue', 9, '', why, 'a', 'a'))
        self.assertTrue(judge('status', 1, '', why, 'a', 'a'))
        for status, out, err, after in [(0, 'rescue: nothing to do', '', 'a'), (9, '', why, 'b'),
                                        (9, 'nothing to do', why, 'a'), (9, '', 'other error', 'a'),
                                        (1, '', why, 'a'), (9, '', why.replace('transactions', 'transactions2'), 'a')]:
            with self.subTest(status=status, out=out, err=err, after=after):
                self.assertFalse(judge('rescue', status, out, err, 'a', after))

    def test_each_verb_must_have_its_own_fault_receipt(self):
        verify = self.io['check_trials']
        markers = [f'GUEST fault {call} rescue dev=77 ino=12 ordinal=1 EIO=1 exit=9 unchanged=1 accepted=1'
                   for call in ('openat', 'getdents64')]
        verify(markers, True, [])
        verify([m.replace('exit=9', 'exit=0').replace('accepted=1', 'accepted=0') for m in markers],
               True, self.io['ROWS'][:2])
        for bad in (markers[:-1], markers + markers, [m.replace('EIO=1', 'EIO=0') for m in markers],
                    [m.replace('exit=9', 'exit=0') for m in markers],
                    [m.replace('unchanged=1', 'unchanged=0') for m in markers]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                verify(bad, True, [])
        with self.assertRaises(ValueError):
            verify(markers, False, [])

    def test_incomplete_or_duplicate_guest_receipt_is_not_a_pass(self):
        verify = self.io['check_receipt']
        rows = self.io['ROWS']
        lines = ['PASS ' + r for r in rows]
        markers = ['GUEST done phase=pending-io red=0', 'GUEST exit 0']
        verify(lines, markers)
        for bad, stamps in [(lines[:-1], markers), (lines + lines[:1], markers), (lines, markers[:-1]),
                            (lines, markers + markers), (lines, [markers[0], 'GUEST exit 1'])]:
            with self.subTest(bad=bad, stamps=stamps), self.assertRaises(ValueError):
                verify(bad, stamps)


if __name__ == '__main__':
    unittest.main()
