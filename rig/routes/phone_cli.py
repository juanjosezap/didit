"""phone-cli over adb, through its daemon, with its Helper DEX, and over Direct ADB."""
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from rig.routes.base import Reply, Route, Unreadable
from rig.routes.process import TIMEOUT, Finished, clean_env, run_tool


class PhoneCli(Route):
    tool = "phone-cli"

    def __init__(self, phone, binary: Path, mode: str, dex: Path | None = None, label: str | None = None,
                 run=run_tool, android_dir: Path | None = None):
        super().__init__(phone)
        self.name, self.mode, self.binary, self.dex, self.label, self.run = mode, mode, binary, dex, label, run
        self.android_dir = android_dir or Path.home() / ".android"
        self.folder: Path | None = None
        self.screen: dict = {}

    def unavailable(self) -> str | None:
        if self.mode == "daemon-dex" and not (self.dex and self.dex.is_file()):
            return "Lusor's helper file was not found. Run ./didit setup again, or give its path with --helper-dex"
        if self.mode == "direct":
            usb = self.phone.usb_phones()
            if self.phone.serial not in usb:
                return "Direct ADB is tested over USB only"
            if len(usb) > 1:
                return "more than one phone is on USB, and Direct ADB might use the wrong one"
            if self.android_dir.is_dir() and self.android_dir.stat().st_mode & 0o777 != 0o700:
                return "Direct ADB needs ~/.android at mode 700 (chmod 700 ~/.android)"
        return None

    def version(self) -> str:
        words = self._call(["--version"]).out.split()
        if not words:
            raise Unreadable("phone-cli did not give its version")
        return f"{words[-1]} ({self.label})" if self.label else words[-1]

    def start(self) -> None:
        if not self.mode.startswith("daemon"):
            return
        self.folder = Path(tempfile.mkdtemp(prefix="didit-"))  # mode 0700, which the daemon requires
        done = self._call(["daemon", "start", "--daemon-sock", self._sock(), "--idle-secs", "120"])
        if done.code != 0:
            raise Unreadable(f"the daemon did not start: {(done.err or done.out).strip()}")

    def stop(self) -> None:
        if self.folder is None:
            return
        try:
            self._call(["daemon", "stop", "--daemon-sock", self._sock()])
        except (subprocess.TimeoutExpired, OSError):
            pass  # it also stops by itself after 120 s
        shutil.rmtree(self.folder, ignore_errors=True)
        self.folder = None

    def check(self) -> None:
        self.look()
        if not self.alive():
            raise Unreadable("the helper did not start on the phone, so this would only repeat the daemon route")

    def alive(self) -> bool:
        # After an error, phone-cli drops the helper and quietly goes on with plain adb.
        return self.mode != "daemon-dex" or self.phone.helper_running()

    def look(self) -> None:
        reply, self.screen = self._ask("snapshot")
        if not reply.ok:
            raise Unreadable(f"could not read the screen: {reply.note}")

    def tap_ref(self, label: str) -> Reply:
        ref = next((e["ref"] for e in self.screen.get("elements", []) if e.get("text") == label), None)
        if ref is None:
            raise Unreadable(f'"{label}" was not in the screen the tool read')
        return self._ask("tap", ref, "--seq", str(self.screen["seq"]))[0]

    def tap_text(self, label: str) -> Reply:
        return self._ask("tap", "--text", label)[0]

    def type_text(self, text: str) -> Reply:
        return self._ask("type", text)[0]

    def scroll(self, direction: str) -> Reply:
        return self._ask("scroll", direction)[0]

    def _sock(self) -> str:
        return str(self.folder / "d.sock")

    def _call(self, args: list[str]) -> Finished:
        dex = str(self.dex.resolve()) if self.mode == "daemon-dex" and self.dex else "0"
        return self.run([str(self.binary), *args], clean_env(PHONE_CLI_ANDROID_DEX=dex), TIMEOUT)

    def _ask(self, *args: str) -> tuple[Reply, dict]:
        where = ["--platform", "android", "--direct-adb"] if self.mode == "direct" else ["-d", self.phone.serial]
        if self.folder:
            where += ["--daemon", "--daemon-sock", self._sock()]
        self.phone.require_front()
        try:
            if self.mode == "direct":
                try:
                    self.phone.release_adb()
                    done = self._call([*where, "--json", *args])
                finally:
                    self.phone.reclaim_adb()
            else:
                done = self._call([*where, "--json", *args])
        except subprocess.TimeoutExpired:
            return Reply(False, f"no answer after {TIMEOUT} s", TIMEOUT * 1000, clear=False), {}
        try:
            answer = json.loads(done.out)
        except ValueError:
            answer = None
        if not isinstance(answer, dict) or "ok" not in answer:
            if done.code == 0:
                raise Unreadable(f"phone-cli reported success, but not in a form that can be read: {done.out}")
            return Reply(False, (done.err or done.out).strip(), done.ms, clear=False), {}
        notes = [str(answer[k]) for k in ("error", "warning") if answer.get(k)]
        return Reply(done.code == 0 and answer["ok"] is True, "; ".join(notes), done.ms,
                     clear=done.code == 0 or answer["ok"] is not True), answer
