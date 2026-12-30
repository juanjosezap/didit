"""The actions each route is asked to do. To add a case, add one entry to CASES."""
from dataclasses import dataclass
from typing import Callable

from rig.routes.base import Reply, Route
from rig.verdict import Received


@dataclass(frozen=True)
class Case:
    name: str
    act: Callable[[Route, object], Reply]
    want: Received
    expect: str = "pass"  # "refused" where refusing is the right answer
    control: str | None = None  # an easier case that must pass for this one to mean anything


def _tap(label):
    return lambda route, phone: route.tap_text(label)


def _ref(route, phone):
    route.look()
    return route.tap_ref("Moving")


def _moved_ref(route, phone):
    route.look()
    phone.move_button()
    return route.tap_ref("Moving")


def _moved_text(route, phone):
    route.look()
    phone.move_button()
    return route.tap_text("Moving")


def _type(name, text, control="plain", expect="pass"):
    return Case(name, lambda route, phone: route.type_text(text), Received(text=text), expect, control)


def _scroll(times, sideways=False):
    def act(route, phone):
        phone.open_list(sideways)
        route.look()  # some tools learn the size of the screen here, and forget it after the first scroll
        for _ in range(times):
            reply = route.scroll("down")
            if not reply.ok:
                break
        return reply
    return act


LONG = " ".join(f"word{i:03d}" for i in range(150))
MOVING = Received(taps=("Moving",))

CASES = [
    Case("tap", _tap("Normal"), Received(taps=("Normal",))),
    Case("tap by ref", _ref, MOVING),
    Case("moved, by ref", _moved_ref, MOVING, expect="refused", control="tap by ref"),
    Case("moved, by text", _moved_text, MOVING, control="tap"),
    Case("covered", _tap("Covered"), Received(taps=("Covered",)), expect="refused", control="tap"),
    Case("scroll", _scroll(1), Received(scrolls=("down",))),
    Case("scroll twice", _scroll(2), Received(scrolls=("down",) * 2), control="scroll"),
    Case("sideways scroll", _scroll(1, sideways=True), Received(scrolls=("down",)), control="scroll"),
    Case("sideways scroll twice", _scroll(2, sideways=True), Received(scrolls=("down",) * 2), control="sideways scroll"),
    _type("plain", "hello world", control=None),
    _type("special", "50%s off, it's \"5\" & $HOME `x` \\n;|<>*~#(1)"),
    _type("accents", "mañana será día 3"),
    _type("emoji", "ok 👍🏽 done"),
    _type("lines", "line1\nline2"),
    # As a key press, Tab moves to the next button. Then "b" is lost and the space presses that button.
    _type("tab", "a\tb c", expect="refused"),
    _type("300 characters", LONG[:300]),
    # Android drops keys that wait about 10 s, so 500 is near the edge on some phones.
    _type("500 characters", LONG[:500], control="300 characters"),
    _type("1,199 characters", LONG, control="300 characters"),
]
