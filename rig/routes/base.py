"""What every route offers. To add a route, subclass Route and list it in rig/cli.py."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Reply:
    """What the tool said about one action."""
    ok: bool
    note: str = ""
    ms: int = 0
    clear: bool = True  # False if the tool hung or crashed instead of reporting a result in its own format


class Unreadable(Exception):
    """The tool's answer cannot be judged, so the attempt is skipped with this reason."""


class Route:
    name = ""
    tool = ""

    def __init__(self, phone):
        self.phone = phone

    def unavailable(self) -> str | None:
        """Why this route cannot run here, or None if it can."""
        return None

    def version(self) -> str:
        raise NotImplementedError

    def start(self) -> None:
        pass

    def stop(self) -> None:
        pass

    def check(self) -> None:
        """Runs once before the cases. Raises Unreadable if the route does not work on this phone at all."""
        self.look()

    def alive(self) -> bool:
        """False once the tool has stopped working in the way this route is about."""
        return True

    def look(self) -> None:
        """Reads the screen, as an agent does before it acts."""
        raise NotImplementedError

    def tap_ref(self, label: str) -> Reply:
        """Taps the element that had this label in the last look."""
        raise NotImplementedError

    def tap_text(self, label: str) -> Reply:
        raise NotImplementedError

    def type_text(self, text: str) -> Reply:
        raise NotImplementedError

    def scroll(self, direction: str) -> Reply:
        """Scrolls the content: "down" shows what is further down."""
        raise NotImplementedError
