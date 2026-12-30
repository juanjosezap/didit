import json
import tempfile
import unittest
from pathlib import Path

from rig.phone import RigError
from rig.report import to_json, to_markdown, write
from rig.runner import Row
from rig.verdict import Received

META = {"tools": {"phone-cli": "0.7.1"}, "model": "Fake One", "android": "16", "date": "2026-12-29 20:00",
        "repeat": 3, "command": "./didit run"}


def rows(case, *verdicts, route="adb", expect="pass", control=None, note="", got=Received("x")):
    return [Row(route, "phone-cli", "0.7.1", case, i, v, expect, control, Received(text="hello"), got, note, 5)
            for i, v in enumerate(verdicts, 1)]


class MarkdownTest(unittest.TestCase):
    def test_mixed_results_show_both(self):
        self.assertIn("LIED 2/3, pass 1/3", to_markdown(META, rows("tap", "pass", "LIED", "LIED")))

    def test_passes_come_first(self):
        md = to_markdown(META, rows("bad", "LIED") + rows("good", "pass"))
        self.assertLess(md.index("## What works"), md.index("## Said ok, but was not"))

    def test_refusals_are_told_apart(self):
        md = to_markdown(META, rows("covered", "refused", expect="refused") + rows("accents", "refused"))
        right, missing = md.index("## Correctly refused"), md.index("## Missing features")
        self.assertTrue(right < md.index("- covered") < missing < md.index("- accents"))

    def test_refusing_only_sometimes_is_not_a_missing_feature(self):
        md = to_markdown(META, rows("tap", "refused", "pass"))
        self.assertIn("## Refused only sometimes", md)
        self.assertNotIn("## Missing features", md)

    def test_failed_control_marks_the_case_not_conclusive(self):
        md = to_markdown(META, rows("tap", "failed") + rows("moved", "LIED", control="tap"))
        self.assertIn("## Not conclusive", md)
        self.assertNotIn("## Said ok, but was not", md)
        good = to_markdown(META, rows("tap", "pass") + rows("moved", "LIED", control="tap"))
        self.assertNotIn("## Not conclusive", good)

    def test_every_failure_is_in_full(self):
        md = to_markdown(META, rows("tap", "LIED", "failed", note="it `said` this"))
        self.assertIn("attempt 1", md)
        self.assertIn("attempt 2", md)
        self.assertEqual(md.count("it `said` this"), 2)

    def test_attempts_with_the_same_result_share_one_line(self):
        md = to_markdown(META, rows("tap", "LIED", "pass", "LIED") + rows("tap", "LIED", route="daemon"))
        self.assertIn("- **tap**, adb, attempts 1 and 3: LIED.", md)
        self.assertIn("- **tap**, daemon, attempt 1: LIED.", md)
        self.assertEqual(md.count("- **tap**"), 2)
        self.assertIn("attempts 1, 2 and 3:", to_markdown(META, rows("tap", "LIED", "LIED", "LIED")))

    def test_long_text_shows_how_much_arrived(self):
        md = to_markdown(META, rows("long", "LIED", got=Received("y" * 548)))
        self.assertIn("(548 characters)", md)
        self.assertNotIn("y" * 200, md)

    def test_expected_refusal_shows_what_the_tool_said(self):
        self.assertIn("screen changed", to_markdown(META, rows("moved", "refused", expect="refused", note="screen changed")))

    def test_partly_skipped_case_shows_the_reason(self):
        good, bad = rows("tap", "pass", note=""), rows("tap", "skipped", "skipped", note="a call came in", got=None)
        md = to_markdown(META, good + bad)
        self.assertIn("a call came in", md[md.index("## Skipped"):md.index("## Every unexpected")])

    def test_skipped_shows_its_reason(self):
        self.assertIn("no helper file", to_markdown(META, rows("tap", "skipped", note="no helper file", got=None)))


class WriteTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.folder = Path(d.name) / "reports"

    def test_names_say_tool_and_android(self):
        md, js = write(self.folder, META, rows("tap", "pass"), ["FAKE123"])
        self.assertEqual((md.name, js.name), ("phone-cli-0.7.1-android16.md", "phone-cli-0.7.1-android16.json"))
        self.assertEqual(json.loads(js.read_text())["rows"][0]["want"]["text"], "hello")

    def test_existing_report_is_not_overwritten(self):
        write(self.folder, META, rows("tap", "pass"), ["FAKE123"])
        self.assertEqual(write(self.folder, META, rows("tap", "pass"), ["FAKE123"])[0].name,
                         "phone-cli-0.7.1-android16-2.md")

    def test_serial_blocks_the_report(self):
        with self.assertRaisesRegex(RigError, "serial") as e:
            write(self.folder, META, rows("tap", "LIED", note="device fake123 said"), ["FAKE123"])
        self.assertNotIn("FAKE123", str(e.exception))
        self.assertFalse(self.folder.exists() and list(self.folder.iterdir()))


if __name__ == "__main__":
    unittest.main()
