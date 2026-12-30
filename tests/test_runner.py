import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from fakes import FakePhone, HonestRoute, LyingRoute
from rig.cases import CASES, LONG
from rig.phone import RigError
from rig.routes.base import Reply, Unreadable
from rig.runner import run_all
from rig.verdict import Received, as_expected


def noop(row):
    pass


def run(route_class, repeat=1, cases=CASES):
    phone = FakePhone()
    route = route_class(phone)
    return route, run_all(phone, [route], cases, repeat, noop)


class CasesTest(unittest.TestCase):
    def test_long_text_is_the_length_the_case_says(self):
        self.assertEqual(len(LONG), 1199)

    def test_every_control_is_a_case_that_must_pass(self):
        by_name = {c.name: c for c in CASES}
        self.assertEqual(len(by_name), len(CASES))
        for case in CASES:
            if case.control:
                self.assertEqual(by_name[case.control].expect, "pass")

    def test_no_case_wants_an_empty_record(self):
        self.assertFalse([c.name for c in CASES if c.want == Received()])  # an empty record is how a refusal looks


class RunnerTest(unittest.TestCase):
    def test_a_lying_tool_is_caught(self):
        _, rows = run(LyingRoute, repeat=2)
        self.assertEqual(len(rows), 2 * len(CASES))
        self.assertEqual({r.verdict for r in rows}, {"LIED"})

    def test_an_honest_tool_passes(self):
        _, rows = run(HonestRoute)
        self.assertEqual([r.case for r in rows if not as_expected(r.verdict, r.expect)], [])
        self.assertEqual({r.case for r in rows if r.verdict == "refused"}, {"moved, by ref", "covered"})

    def test_a_route_that_lost_its_helper_is_started_again(self):
        class LosesIt(HonestRoute):
            log, up = [], False

            def start(self):
                self.log.append("start")
                self.up = True

            def alive(self):
                return self.up

            def type_text(self, text):
                self.up = False
                return Reply(False, "timed out")
        _, rows = run(LosesIt, repeat=2, cases=[c for c in CASES if c.name == "plain"])
        self.assertEqual([r.verdict for r in rows], ["refused", "refused"])
        self.assertEqual(LosesIt.log, ["start", "start"])

    def test_success_without_the_helper_is_not_credited_to_it(self):
        class FallsBack(HonestRoute):
            up = True

            def start(self):
                self.up = True

            def alive(self):
                return self.up

            def type_text(self, text):
                self.up = False
                return super().type_text(text)
        _, rows = run(FallsBack, cases=[c for c in CASES if c.name == "plain"])
        self.assertEqual(rows[0].verdict, "skipped")
        self.assertIn("another way", rows[0].note)

    def test_a_second_scroll_that_does_nothing_is_caught(self):
        class ScrollsOnce(HonestRoute):
            def scroll(self, direction):
                return Reply(True) if self.phone.got.scrolls else super().scroll(direction)
        _, rows = run(ScrollsOnce, cases=[c for c in CASES if "scroll" in c.name])
        self.assertEqual({r.case: r.verdict for r in rows},
                         {"scroll": "pass", "scroll twice": "LIED", "sideways scroll": "pass", "sideways scroll twice": "LIED"})

    def test_a_scroll_that_fails_first_is_not_followed_by_another(self):
        class Refuses(HonestRoute):
            calls = 0
            def scroll(self, direction):
                self.calls += 1
                return Reply(False, "cannot scroll")
        route, rows = run(Refuses, cases=[c for c in CASES if c.name == "scroll twice"])
        self.assertEqual((route.calls, rows[0].verdict, rows[0].note), (1, "refused", "cannot scroll"))

    def test_notes_are_redacted(self):
        _, rows = run(HonestRoute)
        self.assertIn("<serial>", next(r.note for r in rows if r.case == "covered"))

    def test_unavailable_route_is_skipped_with_reason(self):
        class Missing(HonestRoute):
            def unavailable(self):
                return "not installed"
        _, rows = run(Missing, repeat=3)
        self.assertEqual([(r.case, r.verdict, r.note) for r in rows],
                         [(c.name, "skipped", "not installed") for c in CASES])

    def test_route_that_cannot_start_is_skipped_with_reason(self):
        class Broken(HonestRoute):
            def start(self):
                raise Unreadable("the daemon did not start")
        route, rows = run(Broken)
        self.assertEqual({(r.verdict, r.note) for r in rows}, {("skipped", "the daemon did not start")})
        self.assertTrue(route.stopped)

    def test_route_that_cannot_read_the_screen_is_skipped_with_reason(self):
        class Blind(HonestRoute):
            def look(self):
                raise Unreadable("no USB access")
        _, rows = run(Blind)
        self.assertEqual({(r.verdict, r.note) for r in rows}, {("skipped", "no USB access")})

    def test_unreadable_answer_is_skipped_not_judged(self):
        class Garbled(HonestRoute):
            def type_text(self, text):
                raise Unreadable("FAKE123 printed something else")
        _, rows = run(Garbled, cases=[c for c in CASES if c.name == "plain"])
        self.assertEqual([(r.verdict, r.note) for r in rows], [("skipped", "<serial> printed something else")])

    def test_a_hang_or_crash_is_not_a_refusal(self):
        class Hangs(HonestRoute):
            def tap_text(self, label):
                return Reply(False, "no answer after 90 s", clear=False)
        _, rows = run(Hangs, cases=[c for c in CASES if c.name == "covered"])
        self.assertEqual([r.verdict for r in rows], ["failed"])

    def test_losing_the_front_window_is_not_blamed_on_the_tool(self):
        class CallComesIn(LyingRoute):
            def type_text(self, text):
                self.phone.front = False
                return Reply(True)
        _, rows = run(CallComesIn, cases=[c for c in CASES if c.name == "plain"])
        self.assertEqual(rows[0].verdict, "skipped")
        self.assertIn("in front", rows[0].note)

    def test_a_hang_or_missing_program_at_the_start_costs_only_that_route(self):
        for problem in (subprocess.TimeoutExpired(["phone", "FAKE123"], 90), PermissionError(13, "Permission denied")):
            class Stuck(HonestRoute):
                def version(self):
                    raise problem
            with self.subTest(problem):
                _, rows = run(Stuck)
                self.assertEqual({r.verdict for r in rows}, {"skipped"})
                self.assertTrue(rows[0].note)

    def test_notes_are_redacted_before_they_are_cut(self):
        class Wordy(HonestRoute):
            def tap_text(self, label):
                return Reply(False, "x" * 497 + "FAKE123" + "y" * 100)
        _, rows = run(Wordy, cases=CASES[:1])
        self.assertNotIn("FAK", rows[0].note)
        self.assertLessEqual(len(rows[0].note), 500)

    def test_stop_runs_after_an_error(self):
        class Unplugged(HonestRoute):
            def tap_text(self, label):
                raise RigError("phone went away")
        phone = FakePhone()
        route = Unplugged(phone)
        with self.assertRaises(RigError):
            run_all(phone, [route], CASES, 1, noop)
        self.assertTrue(route.stopped)


if __name__ == "__main__":
    unittest.main()
