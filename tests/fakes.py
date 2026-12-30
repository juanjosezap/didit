"""A phone and tools without hardware. LyingRoute proves that the rig catches a tool that lies."""
from rig.routes.base import Reply, Route
from rig.verdict import Received


class FakePhone:
    serial = "FAKE123"
    serials = ["FAKE123"]

    def __init__(self):
        self.cleaned = False
        self.front = True
        self.reset()

    def install(self, apk):
        pass

    def cleanup(self):
        self.cleaned = True
        return []

    def info(self):
        return {"model": "Fake One", "android": "16"}

    def reset(self):
        self.got, self.moved = Received(), False

    def move_button(self):
        self.moved = True

    def open_list(self, sideways=False):
        self.sideways = sideways

    def in_front(self):
        return self.front

    def settle(self, want):
        return self.got

    def redact(self, text):
        return text.replace("FAKE123", "<serial>")


class FakeRoute(Route):
    tool = "fake"

    def __init__(self, phone=None):
        super().__init__(phone)
        self.stopped = False

    def version(self):
        return "1.0"

    def stop(self):
        self.stopped = True

    def look(self):
        pass


class LyingRoute(FakeRoute):
    """Says ok and does nothing."""
    name = "lying"

    def tap_ref(self, label):
        return Reply(True)

    tap_text = type_text = scroll = tap_ref


class HonestRoute(FakeRoute):
    """Does what it is asked, and refuses what it cannot do."""
    name = "honest"

    def tap_text(self, label):
        if label == "Covered":
            return Reply(False, "FAKE123: something is on top of it")
        self.phone.got = Received(taps=(label,))
        return Reply(True)

    def tap_ref(self, label):
        return Reply(False, "the screen changed") if self.phone.moved else self.tap_text(label)

    def type_text(self, text):
        self.phone.got = Received(text=text)
        return Reply(True)

    def scroll(self, direction):
        self.phone.got = Received(scrolls=(*self.phone.got.scrolls, direction))
        return Reply(True)
