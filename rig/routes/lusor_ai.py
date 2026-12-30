"""lusor-ai, one model-free `interact` turn per action."""
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from rig.routes.base import Reply, Route, Unreadable
from rig.routes.process import TIMEOUT, clean_env, run_tool


class LusorAi(Route):
    name = tool = "lusor-ai"

    def __init__(self, phone, binary: Path, run=run_tool):
        super().__init__(phone)
        self.binary, self.run = binary, run
        self.folder: Path | None = None
        self.session: str | None = None
        self.screen: dict = {}

    def version(self) -> str:
        words = self.run([str(self.binary), "--version"], clean_env(), TIMEOUT).out.split()
        if not words:
            raise Unreadable("lusor-ai did not give its version")
        return words[-1]

    def start(self) -> None:
        self.folder = Path(tempfile.mkdtemp(prefix="didit-"))

    def stop(self) -> None:
        if self.folder:
            shutil.rmtree(self.folder, ignore_errors=True)
            self.folder = None

    def look(self) -> None:
        reply, answer, actions = self._turn({"type": "state"})
        if not reply.ok:
            raise Unreadable(f"could not read the screen: {reply.note}")
        self.session, self.screen = answer.get("id"), actions[0]

    def tap_ref(self, label: str) -> Reply:
        ref = next((e["ref"] for e in self.screen.get("elements", []) if e.get("text") == label), None)
        if ref is None or not self.session:
            raise Unreadable(f'"{label}" was not in the screen the tool read')
        return self._turn({"type": "tap", "ref": ref, "seq": self.screen["seq"]}, session=self.session)[0]

    def tap_text(self, label: str) -> Reply:
        return self._turn({"type": "tap", "text": label})[0]

    def type_text(self, text: str) -> Reply:
        return self._turn({"type": "type", "text": text})[0]

    def scroll(self, direction: str) -> Reply:
        if not self.session:
            raise Unreadable("the screen was not read first")
        # Only its scripts can scroll by direction. A direct swipe would need us to choose the points.
        return self._interact(["--id", self.session], ["--code", f"await phone.scroll({json.dumps(direction)})"])[0]

    def _turn(self, action: dict, session: str | None = None) -> tuple[Reply, dict, list]:
        where = ["--id", session] if session else ["--device", self.phone.serial]
        return self._interact(where, ["--direct", json.dumps([action], ensure_ascii=False)])

    def _interact(self, where: list[str], what: list[str]) -> tuple[Reply, dict, list]:
        self.phone.require_front()
        try:
            done = self.run([str(self.binary), "interact", *where, "--artifacts", str(self.folder),
                             *what], clean_env(), TIMEOUT)
        except subprocess.TimeoutExpired:
            return Reply(False, f"no answer after {TIMEOUT} s", TIMEOUT * 1000, clear=False), {}, []
        try:
            answer = json.loads(done.out)
            actions = json.loads(answer.get("output") or "[]")
        except (ValueError, AttributeError):
            answer, actions = None, []
        if not isinstance(answer, dict) or "success" not in answer:
            if done.code == 0:
                raise Unreadable(f"lusor-ai reported success, but not in a form that can be read: {done.out}")
            return Reply(False, (done.err or done.out).strip(), done.ms, clear=False), {}, []
        ok = done.code == 0 and answer["success"] is True and all(a.get("ok") for a in actions)
        ok = ok and (bool(actions) or what[0] == "--code")  # a script reports only its end
        notes = [str(x) for x in (answer.get("error"), *(a.get(k) for a in actions for k in ("error", "warning"))) if x]
        return Reply(ok, "; ".join(dict.fromkeys(notes)), done.ms, clear=ok or bool(notes)), answer, actions
