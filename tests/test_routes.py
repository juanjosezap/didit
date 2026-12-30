import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from fakes import FakePhone
from rig.routes.base import Unreadable
from rig.routes.lusor_ai import LusorAi
from rig.routes.phone_cli import PhoneCli
from rig.routes.process import Finished, run_tool

SNAPSHOT = json.dumps({"ok": True, "seq": 943, "elements": [
    {"ref": "e5", "text": "Normal"}, {"ref": "e8", "text": "Moving"}]})


class RoutePhone(FakePhone):
    serial = "FAKE123"

    def __init__(self, usb=("FAKE123",), helper=True):
        super().__init__()
        self.log, self.usb, self.helper = [], usb, helper

    def require_front(self):
        self.log.append("front")

    def release_adb(self):
        self.log.append("release")

    def reclaim_adb(self):
        self.log.append("reclaim")

    def usb_phones(self):
        return list(self.usb)

    def helper_running(self):
        return self.helper


class Tool:
    """Stands in for the command: gives the answers in order and remembers what it was asked."""

    def __init__(self, phone, *answers):
        self.phone, self.answers, self.calls, self.envs = phone, list(answers), [], []

    def __call__(self, cmd, env, timeout):
        self.phone.log.append("tool")
        self.calls.append(cmd[1:])
        self.envs.append(env)
        answer = self.answers.pop(0) if self.answers else Finished(0, '{"ok":true}', "", 5)
        if isinstance(answer, BaseException):
            raise answer
        return answer if isinstance(answer, Finished) else Finished(0, answer, "", 5)


def phone_cli(mode="adb", *answers, usb=("FAKE123",), dex=None, helper=True, **kw):
    phone = RoutePhone(usb, helper)
    tool = Tool(phone, *answers)
    return PhoneCli(phone, Path("/x/phone"), mode, dex, run=tool, **kw), tool, phone


class PhoneCliTest(unittest.TestCase):
    def test_ok(self):
        route, tool, _ = phone_cli("adb", '{"ok":true}')
        self.assertTrue(route.tap_text("Normal").ok)
        self.assertEqual(tool.calls[0], ["-d", "FAKE123", "--json", "tap", "--text", "Normal"])

    def test_scroll(self):
        route, tool, _ = phone_cli("adb")
        self.assertTrue(route.scroll("down").ok)
        self.assertEqual(tool.calls[0][-2:], ["scroll", "down"])

    def test_error_keeps_its_note(self):
        route, _, _ = phone_cli("adb", Finished(2, '{"ok":false,"error":"not found"}', "", 5))
        reply = route.tap_text("Nope")
        self.assertFalse(reply.ok)
        self.assertIn("not found", reply.note)

    def test_error_without_json_keeps_what_it_printed(self):
        route, _, _ = phone_cli("adb", Finished(1, "", "it broke", 5))
        self.assertEqual(route.type_text("x").note, "it broke")

    def test_success_that_cannot_be_read_is_not_judged(self):
        for out in ("hello", "[]", '{"seq":1}'):
            with self.subTest(out=out), self.assertRaises(Unreadable):
                phone_cli("adb", out)[0].tap_text("Normal")

    def test_no_answer_is_an_error_with_a_note(self):
        reply = phone_cli("adb", subprocess.TimeoutExpired("phone", 90))[0].type_text("x")
        self.assertEqual((reply.ok, reply.note, reply.clear), (False, "no answer after 90 s", False))

    def test_only_an_answer_in_the_tools_own_format_is_a_clear_refusal(self):
        self.assertTrue(phone_cli("adb", Finished(2, '{"ok":false,"error":"no"}', "", 5))[0].type_text("x").clear)
        self.assertFalse(phone_cli("adb", Finished(101, "", "panicked", 5))[0].type_text("x").clear)
        self.assertFalse(phone_cli("adb", Finished(1, '{"ok":true}', "", 5))[0].type_text("x").clear)

    def test_ref_comes_from_the_last_look(self):
        route, tool, _ = phone_cli("adb", SNAPSHOT)
        route.look()
        route.tap_ref("Moving")
        self.assertEqual(tool.calls[1][-4:], ["tap", "e8", "--seq", "943"])

    def test_label_missing_from_the_screen_is_not_judged(self):
        route, _, _ = phone_cli("adb", SNAPSHOT)
        route.look()
        with self.assertRaises(Unreadable):
            route.tap_ref("Elsewhere")

    def test_front_app_is_checked_before_every_call(self):
        for mode in ("adb", "daemon", "direct"):
            with self.subTest(mode):
                route, _, phone = phone_cli(mode)
                route.tap_text("Normal")
                self.assertLess(phone.log.index("front"), phone.log.index("tool"))

    def test_direct_gives_adb_back_even_after_an_error(self):
        route, tool, phone = phone_cli("direct", KeyboardInterrupt())
        with self.assertRaises(KeyboardInterrupt):
            route.tap_text("Normal")
        self.assertEqual(phone.log, ["front", "release", "tool", "reclaim"])
        self.assertEqual(tool.calls[0][:4], ["--platform", "android", "--direct-adb", "--json"])

    def test_reasons_a_route_cannot_run(self):
        with tempfile.TemporaryDirectory() as d:
            os.chmod(d, 0o755)
            self.assertIn("700", phone_cli("direct", android_dir=Path(d))[0].unavailable())
            os.chmod(d, 0o700)
            self.assertIsNone(phone_cli("direct", android_dir=Path(d))[0].unavailable())
            self.assertIn("more than one", phone_cli("direct", usb=("FAKE123", "FAKE456"), android_dir=Path(d))[0].unavailable())
            for serial in ("emulator-5554", "1.2.3.4:5555", "adb-FAKE9-x._adb-tls-connect._tcp"):
                route, _, phone = phone_cli("direct", android_dir=Path(d))  # another phone is the one on USB
                phone.serial = serial
                self.assertIn("USB", route.unavailable())
        self.assertIn("--helper-dex", phone_cli("daemon-dex")[0].unavailable())
        self.assertIn("--helper-dex", phone_cli("daemon-dex", dex=Path("/missing.dex"))[0].unavailable())
        self.assertIsNone(phone_cli("adb")[0].unavailable())

    def test_helper_is_off_unless_asked_for(self):
        os.environ["PHONE_CLI_DAEMON"] = "1"
        self.addCleanup(os.environ.pop, "PHONE_CLI_DAEMON")
        route, tool, _ = phone_cli("adb")
        route.tap_text("Normal")
        self.assertEqual({k: v for k, v in tool.envs[0].items() if k.startswith("PHONE_")},
                         {"PHONE_CLI_ANDROID_DEX": "0"})

    def test_helper_route_is_skipped_when_the_helper_did_not_start(self):
        with tempfile.NamedTemporaryFile() as dex:
            route, _, _ = phone_cli("daemon-dex", SNAPSHOT, dex=Path(dex.name), helper=False)
            with self.assertRaisesRegex(Unreadable, "helper"):
                route.check()

    def test_only_the_helper_route_depends_on_the_helper(self):
        self.assertTrue(phone_cli("daemon", helper=False)[0].alive())
        self.assertFalse(phone_cli("daemon-dex", helper=False)[0].alive())

    def test_daemon_is_stopped_on_the_same_private_socket(self):
        route, tool, _ = phone_cli("daemon")
        route.start()
        folder = Path(tool.calls[0][tool.calls[0].index("--daemon-sock") + 1]).parent
        self.assertEqual(folder.stat().st_mode & 0o777, 0o700)
        route.stop()
        self.assertEqual(tool.calls[1][:2], ["daemon", "stop"])
        self.assertIn(str(folder), " ".join(tool.calls[1]))
        self.assertFalse(folder.exists())

    def test_version_can_carry_a_label(self):
        self.assertEqual(phone_cli("adb", "phone-cli 0.7.1\n")[0].version(), "0.7.1")
        self.assertEqual(phone_cli("adb", "phone-cli 0.7.1\n", label="PR 14")[0].version(), "0.7.1 (PR 14)")


def turn(*actions, success=True, error=None):
    return json.dumps({"success": success, "id": "local-1", "output": json.dumps(list(actions)), "error": error})


class LusorAiTest(unittest.TestCase):
    def route(self, *answers):
        phone = RoutePhone()
        tool = Tool(phone, *answers)
        route = LusorAi(phone, Path("/x/lusor-ai"), run=tool)
        route.start()
        self.addCleanup(route.stop)
        return route, tool

    def test_every_action_must_be_ok(self):
        self.assertTrue(self.route(turn({"type": "tap", "ok": True}))[0].tap_text("Normal").ok)
        reply = self.route(turn({"type": "tap", "ok": False, "error": "covered"}))[0].tap_text("Covered")
        self.assertFalse(reply.ok)
        self.assertIn("covered", reply.note)

    def test_scroll_runs_as_a_script_in_the_session_that_read_the_screen(self):
        done = json.dumps({"success": True, "id": "local-1", "output": None, "error": None})
        failed = json.dumps({"success": False, "id": "local-1", "output": None, "error": "script: no"})
        route, tool = self.route(turn({"type": "state", "ok": True, "seq": 1}), done, Finished(1, failed, "", 5))
        with self.assertRaises(Unreadable):
            route.scroll("down")
        route.look()
        self.assertTrue(route.scroll("down").ok)
        self.assertEqual(tool.calls[1][1:3], ["--id", "local-1"])
        self.assertEqual(tool.calls[1][-2:], ["--code", 'await phone.scroll("down")'])
        reply = route.scroll("down")
        self.assertEqual((reply.ok, reply.note, reply.clear), (False, "script: no", True))

    def test_failed_turn_keeps_its_error(self):
        reply = self.route(Finished(1, turn(success=False, error="stale_ref: moved"), "", 5))[0].tap_text("x")
        self.assertEqual((reply.ok, reply.note, reply.clear), (False, "stale_ref: moved", True))
        self.assertFalse(self.route(Finished(1, "", "crash", 5))[0].tap_text("x").clear)

    def test_ref_tap_is_a_new_turn_of_the_same_session(self):
        state = turn({"type": "state", "ok": True, "seq": 1, "elements": [{"ref": "e8", "text": "Moving"}]})
        route, tool = self.route(state, turn({"type": "tap", "ok": True}))
        route.look()
        self.assertTrue(route.tap_ref("Moving").ok)
        self.assertIn("local-1", tool.calls[1])
        self.assertEqual(json.loads(tool.calls[1][-1]), [{"type": "tap", "ref": "e8", "seq": 1}])

    def test_real_answer_from_a_phone_is_understood(self):
        real = (Path(__file__).parent / "data/lusor-ai-state.json").read_text()
        route, tool = self.route(real, turn({"type": "tap", "ok": True}))
        route.look()
        route.tap_ref("Moving")
        self.assertEqual(json.loads(tool.calls[1][-1])[0]["ref"], "e8")

    def test_unreadable_answer_is_not_judged(self):
        with self.assertRaises(Unreadable):
            self.route("hello")[0].type_text("x")


class RunToolTest(unittest.TestCase):
    def test_timeout_also_ends_what_the_tool_started(self):
        with tempfile.TemporaryDirectory() as d:
            late = Path(d) / "late"
            with self.assertRaises(subprocess.TimeoutExpired):
                run_tool(["sh", "-c", f"(sleep 1; touch {late}) & wait"], dict(os.environ), 0.2)
            time.sleep(1.2)
            self.assertFalse(late.exists())


if __name__ == "__main__":
    unittest.main()
