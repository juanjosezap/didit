"""Everything the rig does to the phone itself, through adb: the test app, its record, and safety checks."""
import json
import os
import re
import shlex
import shutil
import subprocess
import time
import uuid
from pathlib import Path

from rig.verdict import Received

PACKAGE = "dev.didit"
ACTIVITY = f"{PACKAGE}/.Main"
SHARED = "/data/local/tmp"
HELPER_FILE = f"{SHARED}/lusor-android-engine.dex"


class RigError(Exception):
    """The run cannot be trusted and must stop."""


def adb_path() -> str:
    sdk = Path(os.environ.get("ANDROID_HOME", Path.home() / "Android/Sdk"))
    return shutil.which("adb") or str(sdk / "platform-tools/adb")


def choose_device(adb_devices_output: str, wanted: str | None) -> str:
    found = [line.split()[:2] for line in adb_devices_output.splitlines()[1:] if len(line.split()) >= 2]
    if wanted:
        found = [f for f in found if f[0] == wanted]
        if not found:
            raise RigError("The phone given with --device is not connected.")
    if not found:
        raise RigError("No phone found. Connect one with USB debugging on.")
    if len(found) > 1:
        raise RigError("More than one phone is connected. Choose one with --device; `adb devices` lists them.")
    serial, state = found[0]
    if state == "unauthorized":
        raise RigError('The phone has not allowed this computer. Unlock it and accept "Allow USB debugging".')
    if state != "device":
        raise RigError(f"The phone is not ready: adb says {state}.")
    return serial


class Phone:
    def __init__(self, serial: str, run=subprocess.run, sleep=time.sleep, clock=time.monotonic):
        self.serial, self.run, self.sleep, self.clock = serial, run, sleep, clock
        self.run_id = ""
        self.files_before: set[str] | None = None

    def adb(self, *args: str, timeout: float = 30) -> str:
        try:
            p = self.run([adb_path(), "-s", self.serial, *args], capture_output=True, text=True,
                         encoding="utf-8", errors="replace", timeout=timeout)
        except FileNotFoundError:
            raise RigError("adb was not found. Install Android platform-tools or set ANDROID_HOME.") from None
        except subprocess.TimeoutExpired:
            raise RigError(f"The phone did not answer adb within {timeout:.0f} s.") from None
        if p.returncode != 0:
            raise RigError(self.redact(f"adb {args[0]} failed: {(p.stderr or p.stdout).strip()}"))
        return p.stdout

    def shell(self, *args: str, **kw) -> str:
        # adb joins its arguments into one line for the phone's shell, so quote for that shell.
        return self.adb("shell", " ".join(shlex.quote(a) for a in args), **kw)

    def _tool_files(self) -> set[str]:
        return {f for f in self.shell("ls", SHARED).split() if re.fullmatch(r"lusor-[\w.-]+", f)}

    def install(self, apk: Path) -> None:
        self.files_before = self._tool_files()
        try:
            self.adb("uninstall", PACKAGE)  # a copy signed with another key would block the install
        except RigError:
            pass
        # Incremental mode made Android restart on a Samsung, so it is always off.
        try:
            self.adb("install", "--no-incremental", str(apk), timeout=180)
        except RigError as e:
            raise RigError(f"The test app could not be installed: {e} If the phone shows a question from "
                           "Play Protect, answer it (\"Don't send\" works) and run again.") from None

    def cleanup(self) -> list[str]:
        """Removes everything the run put on the phone. Returns what could not be confirmed."""
        def remove_app():
            if f"package:{PACKAGE}" in self.shell("pm", "list", "packages", PACKAGE).split():
                self.adb("uninstall", PACKAGE)

        def remove_files():
            new = self._tool_files() - self.files_before if self.files_before is not None else set()
            self.shell("rm", "-f", HELPER_FILE, *sorted(f"{SHARED}/{f}" for f in new))

        warnings = []
        for what, step in ((f"the test app ({PACKAGE})", remove_app),
                           (f"the tools' helper files (in {SHARED})", remove_files)):
            try:
                step()
            except RigError as e:
                warnings.append(f"Could not confirm that {what} was removed from the phone: {e}")
        return warnings

    def require_front(self) -> None:
        if not self._in_front():
            raise RigError("Stopped: the test app is not in front, so nothing was sent. "
                           "Unlock the phone, close anything on top and run again.")

    def _in_front(self) -> bool:
        focus = [l for l in self.shell("dumpsys", "window").splitlines() if "mCurrentFocus" in l]
        return any(f"{PACKAGE}/" in l for l in focus)

    def reset(self) -> None:
        """Starts the app empty, under a new id, so an old record can never be read as a new one."""
        self.run_id = uuid.uuid4().hex[:12]
        self.shell("am", "start", "-W", "-S", "-n", ACTIVITY, "--es", "run", self.run_id)
        self._wait(lambda s: True, "The test app did not start")
        self.require_front()

    def move_button(self) -> None:
        self.shell("am", "start", "-n", ACTIVITY, "--es", "do", "move")
        self._wait(lambda s: s["moved"], "The test app did not move its button")
        self.sleep(0.5)  # let the new layout be drawn

    def _wait(self, ready, problem: str) -> None:
        end = self.clock() + 10
        while self.clock() < end:
            state = self._state()
            if state is not None and ready(state) and self._in_front():
                return
            self.sleep(0.2)
        if self._state() is not None:
            self.require_front()
        raise RigError(f"{problem} within 10 s.")

    def _state(self) -> dict | None:
        try:
            state = json.loads(self.shell("run-as", PACKAGE, "cat", "files/state.json"))
        except (ValueError, RigError):
            return None
        return state if state.get("run") == self.run_id else None

    def received(self) -> Received:
        for _ in range(5):
            state = self._state()
            if state is not None:
                return Received(state["text"], tuple(state["taps"]))
            self.sleep(0.3)
        raise RigError("The test app's record could not be read.")

    def settle(self, want: Received) -> Received:
        """Waits for the wanted result, or until nothing has changed for 3 s."""
        last, since = self.received(), self.clock()
        while self.clock() - since <= 3:
            matched = last == want
            self.sleep(0.3 if matched else 0.2)
            got = self.received()
            if got == last and matched:
                return got
            if got != last:
                last, since = got, self.clock()
        return last

    def release_adb(self) -> None:
        """Direct ADB can only use the phone while no adb server holds it."""
        self.adb("kill-server")

    def reclaim_adb(self) -> None:
        self.adb("start-server")
        self.adb("wait-for-device", timeout=30)

    def helper_present(self) -> bool:
        return "yes" in self.adb("shell", f"[ -f {HELPER_FILE} ] && echo yes || echo no")

    def info(self) -> dict:
        def prop(name):
            return self.shell("getprop", name).strip()
        return {"model": f"{prop('ro.product.manufacturer')} {prop('ro.product.model')}".strip(),
                "android": prop("ro.build.version.release")}

    def usb_count(self) -> int:
        return sum("usb:" in line for line in self.adb("devices", "-l").splitlines())

    def redact(self, text: str) -> str:
        text = re.sub(re.escape(self.serial), "<serial>", text, flags=re.IGNORECASE)
        return text.replace(str(Path.home()), "~")
