"""Host checks for the ext3 guest's admission and transient-staging oracle."""
from pathlib import Path
import runpy
import struct
import unittest


class Admission(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.io = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'tools/check-multivolume'))

    def test_created_then_removed(self):
        event = struct.pack('iIII4s', 1, 0x40000100, 0, 4, b't1\0\0')
        self.assertEqual(self.io['created'](event), [b't1'])
        self.assertFalse(self.io['refused']('usr/share/cross', 1, 'paxage: cross-filesystem usr/share/cross\n',
                                          True, self.io['created'](event)))

    def test_event_loss_is_not_no_staging(self):
        for buf in (b'x', struct.pack('iIII', -1, 0x4000, 0, 0), struct.pack('iIII', 1, 0x100, 0, 4)):
            with self.subTest(buf=buf), self.assertRaises(ValueError):
                self.io['created'](buf)

    def test_wrong_refusal_or_writes(self):
        test = self.io['refused']
        path = 'var/lib/paxage'
        msg = 'paxage: cross-filesystem ' + path + '\n'
        self.assertTrue(test(path, 1, msg, True, []))
        for code, err, same in [(0, msg, True), (1, 'state-exists', True), (1, msg, False),
                                (1, msg.replace('paxage\n', 'paxage/cache\n'), True)]:
            with self.subTest(err=err, code=code, same=same):
                self.assertFalse(test(path, code, err, same, []))

    def test_exact_guest_matrix(self):
        rows = self.io['rows']('all')
        self.assertEqual(len(rows), 9)
        self.assertEqual(len(self.io['rows']('issue')), 4)
        verify = self.io['check_receipt']
        lines = ['PASS ' + name for name in rows]
        stamps = ['GUEST done phase=multivolume red=0', 'GUEST exit 0']
        verify(rows, lines, stamps)
        for bad in (lines[:-1], lines + lines[:1], lines + ['PASS unexpected'], ['FAIL bad'] + lines[1:]):
            with self.assertRaises(ValueError):
                verify(rows, bad, stamps)


if __name__ == '__main__':
    unittest.main()
