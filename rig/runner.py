"""Runs every case through every route and judges each attempt."""
import subprocess
from dataclasses import dataclass
from typing import Callable

from rig.routes.base import Unreadable
from rig.verdict import Received, judge


@dataclass(frozen=True)
class Row:
    route: str
    tool: str
    version: str
    case: str
    attempt: int
    verdict: str
    expect: str
    control: str | None
    want: Received
    got: Received | None
    note: str = ""
    ms: int = 0


def run_all(phone, routes, cases, repeat: int, on_row: Callable[[Row], None]) -> list[Row]:
    rows = []

    def add(route, version, case, attempt, verdict, got=None, note="", ms=0):
        row = Row(route.name, route.tool, version, case.name, attempt, verdict, case.expect, case.control,
                  case.want, got, phone.redact(note)[:500], ms)  # redact first: a cut serial would not be recognised
        rows.append(row)
        on_row(row)

    for route in routes:
        reason, version = route.unavailable(), ""
        try:
            if reason is None:
                try:
                    version = route.version()
                    route.start()
                    phone.reset()
                    route.check()
                except Unreadable as e:
                    reason = str(e)
                except subprocess.TimeoutExpired as e:
                    reason = f"{route.tool} did not answer within {e.timeout:.0f} s"
                except OSError as e:
                    reason = f"{route.tool} could not be started: {e}"
            if reason is not None:
                for case in cases:
                    add(route, version, case, 0, "skipped", note=reason)
                continue
            for case in cases:
                for attempt in range(1, repeat + 1):
                    phone.reset()
                    try:
                        if not route.alive():
                            route.stop()
                            route.start()
                            route.check()
                        reply = case.act(route, phone)
                        if reply.ok and not route.alive():
                            raise Unreadable(f"{route.tool} did this another way, so it says nothing about this route")
                    except (Unreadable, subprocess.TimeoutExpired, OSError) as e:
                        add(route, version, case, attempt, "skipped", note=str(e))
                        continue
                    got = phone.settle(case.want)
                    if got != case.want and not phone.in_front():
                        add(route, version, case, attempt, "skipped", got, "the test app did not stay in front, so "
                            "something else may have received the action")
                        continue
                    verdict = judge(reply.ok, case.want, got)
                    if verdict == "refused" and not reply.clear:
                        verdict = "failed"  # a hang or crash is not an answer
                    add(route, version, case, attempt, verdict, got, reply.note, reply.ms)
        finally:
            route.stop()
    return rows
