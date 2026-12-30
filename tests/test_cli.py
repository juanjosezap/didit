import contextlib
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from fakes import FakePhone, HonestRoute
from rig import cli
from rig.cases import CASES
from rig.phone import RigError


def quiet(f, *args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = f(*args)
    return code, out.getvalue(), err.getvalue()


class RunTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.folder = Path(d.name)

    def execute(self, route_class):
        phone = FakePhone()
        code, out, err = quiet(cli.execute, phone, [route_class(phone)], CASES, 1, Path("a.apk"), self.folder, "./didit run")
        return phone, code, out, err

    def test_finished_run_writes_both_files_and_cleans_up(self):
        phone, code, out, _ = self.execute(HonestRoute)
        self.assertEqual((code, len(list(self.folder.iterdir()))), (0, 2))
        self.assertTrue(phone.cleaned)
        self.assertIn("Report:", out)
        self.assertIn("Play Protect", out)  # it can block the install until someone answers

    def test_interrupt_cleans_up_and_writes_nothing(self):
        for problem in (KeyboardInterrupt(), RigError("phone went away"), ZeroDivisionError()):
            class Stops(HonestRoute):
                def tap_text(self, label):
                    raise problem
            with self.subTest(problem):
                if isinstance(problem, ZeroDivisionError):
                    phone = FakePhone()
                    with self.assertRaises(ZeroDivisionError):
                        quiet(cli.execute, phone, [Stops(phone)], CASES, 1, Path("a.apk"), self.folder, "x")
                else:
                    phone, code, _, err = self.execute(Stops)
                    self.assertEqual(code, 1)
                    self.assertIn("No report was written", err)
                self.assertTrue(phone.cleaned)
                self.assertEqual(list(self.folder.iterdir()), [])


class SignalTest(unittest.TestCase):
    def test_closing_the_terminal_cleans_up_too(self):
        code = """
import os, signal, sys
sys.path[:0] = [%r, %r]
from pathlib import Path
from fakes import FakePhone, HonestRoute
from rig import cli
from rig.cases import CASES
class Closed(HonestRoute):
    def tap_text(self, label):
        os.kill(os.getpid(), signal.SIGHUP)
        signal.pause()
phone = FakePhone()
cli.run = lambda args: cli.execute(phone, [Closed(phone)], CASES, 1, Path("a"), Path("unused"), "x")
code = cli.main(["run"])
print("cleaned", phone.cleaned, code)
""" % (str(Path(__file__).parent), str(Path(__file__).parent.parent))
        done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=20)
        self.assertIn("cleaned True 1", done.stdout)


class HelperTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.home = Path(d.name)
        self.file = self.home / ".phone-cli/bin/0.7.2/linux-x64/android-engine/classes.dex"

    def test_finds_the_helper_phone_cli_downloaded(self):
        self.assertIsNone(cli.find_helper("0.7.2", self.home))
        self.file.parent.mkdir(parents=True)
        self.file.touch()
        self.assertEqual(cli.find_helper("0.7.2", self.home), self.file)

    def test_never_uses_the_helper_of_another_version(self):
        self.file.parent.mkdir(parents=True)
        self.file.touch()
        self.assertIsNone(cli.find_helper("0.7.1", self.home))


class ArgumentsTest(unittest.TestCase):
    def test_choosing_a_case_brings_its_controls(self):
        self.assertEqual([c.name for c in cli.pick_cases("1,199 characters")], ["plain", "300 characters", "1,199 characters"])
        self.assertEqual([c.name for c in cli.pick_cases("tab,covered")], ["tap", "covered", "plain", "tab"])

    def test_unknown_names_are_wrong_usage(self):
        for args in (["run", "--cases", "nope"], ["run", "--routes", "nope"], ["run", "--phone-bin", "/x"],
                     ["run", "--repeat", "0"], ["setup", "--phone-cli", "../x"]):
            with self.subTest(args), self.assertRaises(SystemExit) as e:
                quiet(cli.main, args)
            self.assertEqual(e.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
