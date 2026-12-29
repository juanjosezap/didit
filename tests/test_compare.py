import json
import unittest

from rig.compare import compare
from rig.report import to_json
from test_report import META, rows


def saved(*groups, **meta):
    return json.loads(to_json({**META, **meta}, [r for g in groups for r in g]))


class CompareTest(unittest.TestCase):
    def test_compare_shows_only_changes(self):
        out = compare(saved(rows("tap", "pass"), rows("moved", "LIED", "LIED")),
                      saved(rows("tap", "pass", "pass"), rows("moved", "refused", "refused")))
        self.assertIn("moved: LIED 2/2 -> refused 2/2", out)
        self.assertNotIn("tap:", out)

    def test_no_change_is_said(self):
        same = saved(rows("tap", "pass"))
        self.assertIn("No changes", compare(same, same))

    def test_compare_warns_when_phone_or_android_differ(self):
        out = compare(saved(rows("tap", "pass")), saved(rows("tap", "pass"), android="15"))
        self.assertIn("Android 16 and 15", out)

    def test_results_in_only_one_file_are_listed(self):
        out = compare(saved(rows("tap", "pass")), saved(rows("tab", "LIED")))
        self.assertIn("Only in the first", out)
        self.assertIn("Only in the second", out)

    def test_a_long_list_is_only_counted(self):
        many = [rows(f"case {i}", "pass") for i in range(9)]
        out = compare(saved(*many), saved(rows("case 0", "pass")))
        self.assertIn("Only in the first: 8 results", out)


if __name__ == "__main__":
    unittest.main()
