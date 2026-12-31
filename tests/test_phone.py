import json
import subprocess
import unittest
from pathlib import Path

from rig.phone import Phone, RigError, choose_device
from rig.verdict import Received

SERIAL = "FAKE123"
FRONT = "  mCurrentFocus=Window{1 u0 dev.didit/dev.didit.Main}"


class FakeAdb:
    """Answers adb commands by the first rule whose text is in the command. A list answer is used up in order."""

    def __init__(self, **rules):
        self.rules, self.calls = rules, []

    def __call__(self, cmd, **_):
        line = " ".join(cmd)
        self.calls.append(line)
        for key, answer in self.rules.items():
            if key.replace("_", " ") in line:
                if isinstance(answer, list):
                    answer = answer.pop(0) if len(answer) > 1 else answer[0]
                if isinstance(answer, Exception):
                    raise answer
                if callable(answer):
                    answer = answer()
                if isinstance(answer, int):
                    return subprocess.CompletedProcess(cmd, answer, "", f"error: {SERIAL} went away")
                return subprocess.CompletedProcess(cmd, 0, answer, "")
        return subprocess.CompletedProcess(cmd, 0, "", "")


class FakeTime:
    def __init__(self):
        self.now = 0.0

    def sleep(self, s):
        self.now += s

    def clock(self):
        return self.now


def phone(adb):
    t = FakeTime()
    return Phone(SERIAL, run=adb, sleep=t.sleep, clock=t.clock)


def record(run, text="", taps=(), moved=False, scrolls=(), page="buttons", wide=False):
    return json.dumps({"run": run, "moved": moved, "text": text, "taps": list(taps), "scrolls": list(scrolls),
                       "page": page, "wide": wide})


class ChooseDeviceTest(unittest.TestCase):
    HEAD = "List of devices attached\n"

    def test_one_phone_is_used(self):
        self.assertEqual(choose_device(self.HEAD + "FAKE123\tdevice\n\n", None), "FAKE123")

    def test_two_phones_need_a_choice(self):
        two = self.HEAD + "FAKE123\tdevice\nFAKE456\tdevice\n"
        with self.assertRaisesRegex(RigError, "--device"):
            choose_device(two, None)
        self.assertEqual(choose_device(two, "FAKE456"), "FAKE456")

    def test_unauthorized_phone_is_explained(self):
        with self.assertRaisesRegex(RigError, "Allow USB debugging"):
            choose_device(self.HEAD + "FAKE123\tunauthorized\n", None)

    def test_missing_phone_is_explained(self):
        with self.assertRaisesRegex(RigError, "No phone"):
            choose_device(self.HEAD, None)
        with self.assertRaisesRegex(RigError, "not connected"):
            choose_device(self.HEAD + "FAKE123\tdevice\n", "OTHER")


class PhoneTest(unittest.TestCase):
    def test_locked_phone_stops(self):
        p = phone(FakeAdb(dumpsys_window="  mCurrentFocus=Window{1 u0 NotificationShade}"))
        with self.assertRaisesRegex(RigError, "test app is not in front"):
            p.require_front()

    def test_reset_waits_until_the_app_has_slid_in(self):
        adb = FakeAdb(dumpsys_window=FRONT)
        p = phone(adb)
        adb.rules["run-as"] = lambda: record(p.run_id)
        p.reset()
        self.assertGreaterEqual(p.clock(), 1)
        self.assertIn("dumpsys window", adb.calls[-1])  # still in front after the wait

    def test_reset_waits_for_its_own_record(self):
        adb = FakeAdb(dumpsys_window=FRONT)
        p = phone(adb)
        adb.rules["state.json"] = [record("someone-else", "old"), "", lambda: record(p.run_id)]
        p.reset()
        self.assertEqual(p.received(), Received())

    def test_old_run_id_is_ignored(self):
        p = phone(FakeAdb(dumpsys_window=FRONT, **{"state.json": record("old", "old text")}))
        with self.assertRaisesRegex(RigError, "did not start"):
            p.reset()

    def test_scrolls_are_read(self):
        p = phone(FakeAdb(**{"run-as": record("", scrolls=["down"])}))
        self.assertEqual(p.received(), Received(scrolls=("down",)))

    def test_list_is_used_only_once_the_screen_has_turned(self):
        adb = FakeAdb(**{"run-as": [record(""), record("", page="list"), record("", page="list", wide=True)]}, dumpsys=FRONT)
        p = phone(adb)
        p.open_list(sideways=True)
        self.assertEqual(sum("run-as" in c for c in adb.calls), 3)
        self.assertTrue(any("--es do sideways" in c for c in adb.calls))

    def test_reset_waits_until_the_screen_has_turned_back(self):
        p = phone(FakeAdb(dumpsys=FRONT))
        answers = [True, True, False]
        p.run = FakeAdb(**{"run-as": lambda: record(p.run_id, wide=answers.pop(0))}, dumpsys=FRONT)
        p.reset()
        self.assertEqual(answers, [])

    def test_settle_waits_for_late_text(self):
        adb = FakeAdb()
        p = phone(adb)
        adb.rules["state.json"] = [record("", "he"), record("", "he"), record("", "hello")]
        self.assertEqual(p.settle(Received("hello")), Received("hello"))

    def test_settle_gives_up_after_three_quiet_seconds(self):
        p = phone(FakeAdb(**{"state.json": record("", "he")}))
        self.assertEqual(p.settle(Received("hello")), Received("he"))
        self.assertGreaterEqual(p.clock(), 3)
        self.assertLess(p.clock(), 5)

    def test_settle_catches_a_second_tap(self):
        p = phone(FakeAdb(**{"state.json": [record("", taps=["Normal"]), record("", taps=["Normal", "Normal"])]}))
        self.assertEqual(p.settle(Received(taps=("Normal",))).taps, ("Normal", "Normal"))

    def test_lost_phone_stops_without_naming_it(self):
        with self.assertRaises(RigError) as e:
            phone(FakeAdb(**{"dumpsys window": 1})).require_front()
        self.assertNotIn(SERIAL, str(e.exception))

    def test_redact_removes_serial_and_home_folder(self):
        p = phone(FakeAdb())
        self.assertEqual(p.redact(f"{SERIAL} fake123 {Path.home()}/x"), "<serial> <serial> ~/x")

    def test_cleanup_continues_after_one_step_fails(self):
        adb = FakeAdb(uninstall=subprocess.TimeoutExpired("adb", 30), pm_list="package:dev.didit")
        self.assertEqual(len(phone(adb).cleanup()), 1)
        self.assertTrue(any("lusor-android-engine.dex" in c for c in adb.calls))

    def test_install_never_uses_incremental_mode(self):
        adb = FakeAdb(install="Success")
        phone(adb).install(Path("a.apk"))
        self.assertTrue(any("install --no-incremental" in c for c in adb.calls))

    def test_blocked_install_points_at_the_phone(self):
        adb = FakeAdb(install=subprocess.TimeoutExpired("adb", 180))
        with self.assertRaisesRegex(RigError, "Play Protect"):
            phone(adb).install(Path("a.apk"))

    def test_cleanup_removes_files_the_tools_left_but_not_older_ones(self):
        old, new = "/data/local/tmp/lusor-old.dex\n", "/data/local/tmp/lusor-clip-1.dex\n/sdcard/window_dump.xml\n"
        adb = FakeAdb(**{"ls -d": [old, old + new + "/data/local/tmp/lusor-$(x)\n"]})
        p = phone(adb)
        p.install(Path("a.apk"))
        p.cleanup()
        removed = [c for c in adb.calls if "rm -f" in c][-1]
        self.assertIn("lusor-clip-1.dex", removed)
        self.assertIn("/sdcard/window_dump.xml", removed)
        for kept in ("lusor-old.dex", "$(x)"):
            self.assertNotIn(kept, removed)

    def test_an_old_helper_file_is_removed_before_the_run(self):
        adb = FakeAdb()
        phone(adb).install(Path("a.apk"))  # otherwise it would look as if the helper had started
        self.assertTrue(any("rm -f" in c and "lusor-android-engine.dex" in c for c in adb.calls))

    def test_cleanup_lets_late_keys_land_in_the_test_app(self):
        adb = FakeAdb(pm_list="package:dev.didit")
        p = phone(adb)
        adb.rules["state.json"] = [record("", "a"), record("", "ab"), record("", "abc")]
        p.cleanup()
        reads = [i for i, c in enumerate(adb.calls) if "state.json" in c]
        self.assertGreater(len(reads), 3)
        self.assertLess(max(reads), next(i for i, c in enumerate(adb.calls) if "uninstall" in c))
        self.assertLess(p.clock(), 5)

    def test_wifi_phone_hides_its_hardware_serial_too(self):
        p = phone(FakeAdb(**{"ro.serialno": "HARDWARE9"}))
        p.install(Path("a.apk"))
        self.assertEqual(p.redact("on hardware9"), "on <serial>")
        self.assertEqual(p.serials, [SERIAL, "HARDWARE9"])

    def test_cleanup_is_quiet_when_the_app_was_never_installed(self):
        self.assertEqual(phone(FakeAdb(uninstall=1, pm_list="")).cleanup(), [])

    def test_usb_phones_ignores_emulators_and_wifi(self):
        out = "List of devices attached\nFAKE123 device usb:1-2 model:A\nemulator-5554 device model:B\n1.2.3.4:5555 device model:C\nFAKE9 unauthorized usb:1-3\n"
        self.assertEqual(phone(FakeAdb(devices=out)).usb_phones(), ["FAKE123", "FAKE9"])

    def test_a_phone_that_adb_missed_is_found_by_restarting_the_server_once(self):
        gone = subprocess.TimeoutExpired("adb", 10)
        adb = FakeAdb(**{"wait-for-device": [gone, ""]})
        phone(adb).reclaim_adb()
        self.assertEqual([c.split()[-1] for c in adb.calls],
                         ["start-server", "wait-for-device", "kill-server", "start-server", "wait-for-device"])

        adb = FakeAdb(**{"wait-for-device": gone})
        with self.assertRaises(RigError):
            phone(adb).reclaim_adb()
        self.assertEqual(sum("wait-for-device" in c for c in adb.calls), 2)


if __name__ == "__main__":
    unittest.main()
