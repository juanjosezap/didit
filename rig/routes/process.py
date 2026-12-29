"""Runs a tool so that nothing it started can still reach the phone after it was stopped."""
import os
import signal
import subprocess
import time
from dataclasses import dataclass

from rig.phone import adb_path

TIMEOUT = 90


@dataclass(frozen=True)
class Finished:
    code: int
    out: str
    err: str
    ms: int


def run_tool(cmd: list[str], env: dict, timeout: float) -> Finished:
    began = time.monotonic()
    p = subprocess.Popen(cmd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         text=True, encoding="utf-8", errors="replace", start_new_session=True)
    try:
        out, err = p.communicate(timeout=timeout)
    except BaseException:  # a timeout or Ctrl-C: the npm launcher's child would keep typing
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        p.communicate()
        raise
    return Finished(p.returncode, out, err, int((time.monotonic() - began) * 1000))


def clean_env(**extra: str) -> dict:
    """The user's settings for these tools would change what is being tested."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PHONE_", "LUSOR_"))}
    folder = os.path.dirname(adb_path())
    if folder:
        env["PATH"] = env.get("PATH", "") + os.pathsep + folder
    return {**env, **extra}
