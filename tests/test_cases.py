import unittest

from rig.cases import CASES


class CasesTest(unittest.TestCase):
    def test_where_refusing_is_right(self):
        self.assertEqual({c.name for c in CASES if c.expect == "refused"}, {"moved, by ref", "covered", "tab"})


if __name__ == "__main__":
    unittest.main()
