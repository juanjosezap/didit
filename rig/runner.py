"""Runs every case through every route and judges each attempt."""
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
                  case.want, got, phone.redact(note), ms)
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
            if reason is not None:
                for case in cases:
                    add(route, version, case, 0, "skipped", note=reason)
                continue
            for case in cases:
                for attempt in range(1, repeat + 1):
                    phone.reset()
                    try:
                        reply = case.act(route, phone)
                    except Unreadable as e:
                        add(route, version, case, attempt, "skipped", note=str(e))
                        continue
                    got = phone.settle(case.want)
                    add(route, version, case, attempt, judge(reply.ok, case.want, got), got, reply.note, reply.ms)
        finally:
            route.stop()
    return rows
