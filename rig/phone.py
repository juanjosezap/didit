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
HELPER_PROCESS = "com.lusor.agent.LocalMain"
# Files Lusor's tools are known to leave: helpers, and Direct ADB's copy of the last screen.
TOOL_FILES = f"{SHARED}/lusor-* /sdcard/window_dump.xml"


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
        self.serials = [serial]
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
        found = self.adb("shell", f"ls -d {TOOL_FILES} 2>/dev/null; true").split()
        return {f for f in found if re.fullmatch(r"/[\w./-]+", f)}

    def install(self, apk: Path) -> None:
        hardware = self.shell("getprop", "ro.serialno").strip()  # differs from the adb name over Wi-Fi
        if len(hardware) >= 6 and hardware.lower() not in (self.serial.lower(), "unknown"):
            self.serials.append(hardware)
        self.shell("rm", "-f", HELPER_FILE)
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
            self.shell("rm", "-f", HELPER_FILE, *sorted(new))

        self._wait_for_late_keys()
        warnings = []
        for what, step in ((f"the test app ({PACKAGE})", remove_app),
                           ("the tools' files", remove_files)):
            try:
                step()
            except RigError as e:
                warnings.append(f"Could not confirm that {what} was removed from the phone: {e}")
        return warnings

    def _wait_for_late_keys(self) -> None:
        """After an interrupted action, Android may still be typing. That must land in the test app, not elsewhere."""
        end, last = self.clock() + 15, self._state()
        while last is not None and self.clock() < end:
            self.sleep(1)
            state = self._state()
            if state == last:
                return
            last = state

    def require_front(self) -> None:
        if not self.in_front():
            raise RigError("Stopped: the test app is not in front, so nothing was sent. "
                           "Unlock the phone, close anything on top and run again.")

    def in_front(self) -> bool:
        focus = [l for l in self.shell("dumpsys", "window").splitlines() if "mCurrentFocus" in l]
        return any(f"{PACKAGE}/" in l for l in focus)

    def reset(self) -> None:
        """Starts the app empty, under a new id, so an old record can never be read as a new one."""
        self.run_id = uuid.uuid4().hex[:12]
        self.shell("am", "start", "-W", "-S", "-n", ACTIVITY, "--es", "run", self.run_id)
        self._wait(lambda s: not s["wide"], "The test app did not start upright")
        self.sleep(1)  # Android slides the app in, and a fast tool could read the screen before it stops
        self.require_front()

    def move_button(self) -> None:
        self.shell("am", "start", "-n", ACTIVITY, "--es", "do", "move")
        self._wait(lambda s: s["moved"], "The test app did not move its button")
        self.sleep(0.5)  # let the new layout be drawn

    def open_list(self, sideways: bool = False) -> None:
        """Shows a long list. Only the test app turns sideways: the phone's own settings stay as they are."""
        self.shell("am", "start", "-n", ACTIVITY, "--es", "do", "sideways" if sideways else "list")
        self._wait(lambda s: s["page"] == "list" and s["wide"] == sideways, "The test app did not show its list")
        self.sleep(1)  # let the screen finish turning

    def _wait(self, ready, problem: str) -> None:
        end = self.clock() + 10
        while self.clock() < end:
            state = self._state()
            if state is not None and ready(state) and self.in_front():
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
                return Received(state["text"], tuple(state["taps"]), tuple(state["scrolls"]))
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
        try:
            self.adb("wait-for-device", timeout=10)
        except RigError:  # a phone that reconnects while the server starts can be missed until the next start
            self.adb("kill-server")
            self.adb("start-server")
            self.adb("wait-for-device", timeout=30)

    def helper_running(self) -> bool:
        return HELPER_PROCESS in self.shell("ps", "-A", "-o", "ARGS")

    def info(self) -> dict:
        def prop(name):
            return self.shell("getprop", name).strip()
        return {"model": f"{prop('ro.product.manufacturer')} {prop('ro.product.model')}".strip(),
                "android": prop("ro.build.version.release")}

    def usb_phones(self) -> list[str]:
        return [line.split()[0] for line in self.adb("devices", "-l").splitlines() if " usb:" in line]

    def redact(self, text: str) -> str:
        for serial in self.serials:
            text = re.sub(re.escape(serial), "<serial>", text, flags=re.IGNORECASE)
        return text.replace(str(Path.home()), "~")
