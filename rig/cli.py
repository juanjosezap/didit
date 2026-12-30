"""The command line: setup, run and compare."""
import argparse
import json
import re
import shlex
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

from rig.cases import CASES, Case
from rig.compare import compare
from rig.phone import Phone, RigError, adb_path, choose_device
from rig.report import grid, write
from rig.routes.lusor_ai import LusorAi
from rig.routes.phone_cli import PhoneCli
from rig.routes.process import clean_env
from rig.runner import run_all

ROOT = Path(__file__).resolve().parent.parent
APK = ROOT / "app/out/didit.apk"
ROUTES = ["adb", "daemon", "daemon-dex", "direct", "lusor-ai"]
STOPS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)  # Ctrl-C, kill, and a closed terminal
PHONE_CLI, LUSOR_AI = "0.7.2", "0.2.11"


def pick_cases(names: str | None) -> list[Case]:
    """The named cases plus the controls they need. Case names may contain commas."""
    if not names:
        return CASES
    by_name, chosen, rest = {c.name: c for c in CASES}, set(), names.strip()
    while rest:
        name = next((n for n in sorted(by_name, key=len, reverse=True) if re.match(re.escape(n) + r"\s*(,|$)", rest)), None)
        if name is None:
            raise ValueError(f"unknown case at '{rest}'. Cases: {'; '.join(by_name)}")
        rest = rest[len(name):].lstrip(" ,")
        while name:
            chosen.add(name)
            name = by_name[name].control
    return [c for c in CASES if c.name in chosen]


def pick_routes(names: str | None) -> list[str]:
    chosen = [n.strip() for n in names.split(",")] if names else ROUTES
    if unknown := [n for n in chosen if n not in ROUTES]:
        raise ValueError(f"unknown route '{unknown[0]}'. Routes: {', '.join(ROUTES)}")
    return [r for r in ROUTES if r in chosen]


def tool_folder(package: str, version: str) -> Path:
    return ROOT / "tools" / f"{package}-{version}"


def find_helper(version: str, home: Path) -> Path | None:
    """Lusor's helper file, where phone-cli saves it when it first runs. Versions before 0.7.2 do not have it."""
    return next(iter(sorted(home.glob(f".phone-cli/bin/{version}/*/android-engine/classes.dex"))), None)


def setup(args) -> int:
    if not shutil.which("npm"):
        raise RigError("npm was not found. Install Node.js first.")
    for package, version, command in (("phone-cli", args.phone_cli, "phone"), ("lusor-ai", args.lusor_ai, "lusor-ai")):
        folder = tool_folder(package, version)
        folder.mkdir(parents=True, exist_ok=True)
        print(f"Installing {package} {version} into {folder.relative_to(ROOT)}", flush=True)
        done = subprocess.run(["npm", "install", "--prefix", str(folder), "--save-exact", "--no-audit", "--no-fund",
                               f"{package}@{version}"])
        if done.returncode != 0:
            raise RigError(f"npm could not install {package} {version}.")
        # The first start downloads the rest of phone-cli, so do it now and not in the middle of a run.
        try:
            started = subprocess.run([_binary(package, version, command), "--version"], env=clean_env(),
                                     stdout=subprocess.DEVNULL, timeout=300).returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            started = False
        if not started:
            raise RigError(f"{package} {version} was installed, but it does not start.")
    print("Ready." if APK.is_file() else "Tools are ready. The test app is missing: see the README to get or build it.")
    return 0


def _binary(package: str, version: str, command: str) -> Path:
    path = tool_folder(package, version) / "node_modules/.bin" / command
    if not path.exists():
        raise RigError(f"{package} {version} is not installed here. Run: ./didit setup --{package} {version}")
    return path


def execute(phone, routes, cases, repeat: int, apk: Path, folder: Path, command: str) -> int:
    """Runs and reports. The phone is always cleaned, and only a finished run is written down."""
    problem = None
    try:
        print("Installing the test app. If Play Protect asks a question on the phone, answer it "
              "(\"Don't send\" works).", flush=True)
        phone.install(apk)
        info = phone.info()
        rows = run_all(phone, routes, cases, repeat, _progress)
    except KeyboardInterrupt:
        problem = "Interrupted."
    except RigError as e:
        problem = str(e)
    finally:
        # A second Ctrl-C must not leave the app on the phone.
        before = {s: signal.signal(s, signal.SIG_IGN) for s in STOPS}
        try:
            for warning in phone.cleanup():
                print(warning, file=sys.stderr)
        finally:
            for s, handler in before.items():
                signal.signal(s, handler)
    if problem:
        print(f"{problem}\nNo report was written, because the run did not finish.", file=sys.stderr)
        return 1
    tools = {r.tool: r.version for r in rows if r.version}
    meta = {"tools": tools, **info, "date": time.strftime("%Y-%m-%d %H:%M"), "repeat": repeat, "command": command}
    try:
        markdown, _ = write(folder, meta, rows, phone.serials)
    except RigError as e:
        print(f"{e}\nNo report was written.", file=sys.stderr)
        return 1
    print()
    _print_grid(rows)
    print(f"Report: {markdown.relative_to(Path.cwd()) if markdown.is_relative_to(Path.cwd()) else markdown}")
    return 0


def _progress(row) -> None:
    print(f"{row.route:11} {row.case:18} {row.verdict:12} {row.note[:80] if row.verdict != 'pass' else ''}".rstrip(), flush=True)


def _print_grid(rows) -> None:
    table = grid(rows)
    widths = [max(len(line[i]) for line in table) for i in range(len(table[0]))]
    for line in table:
        print("  ".join(text.ljust(w) for text, w in zip(line, widths)).rstrip())


def run(args) -> int:
    if not APK.is_file():
        raise RigError("The test app is missing at app/out/didit.apk. See the README to get or build it.")
    names = pick_routes(args.routes)
    wants_phone_cli = any(n != "lusor-ai" for n in names)
    phone_bin = args.phone_bin or (_binary("phone-cli", args.phone_cli, "phone") if wants_phone_cli else None)
    if phone_bin and not phone_bin.is_file():
        raise RigError("The file given with --phone-bin does not exist.")
    lusor_bin = _binary("lusor-ai", args.lusor_ai, "lusor-ai") if "lusor-ai" in names else None
    try:
        listed = subprocess.run([adb_path(), "devices"], capture_output=True, text=True, timeout=30).stdout
    except FileNotFoundError:
        raise RigError("adb was not found. Install Android platform-tools or set ANDROID_HOME.") from None
    except subprocess.TimeoutExpired:
        raise RigError("adb did not answer within 30 s.") from None
    phone = Phone(choose_device(listed, args.device))
    helper = args.helper_dex or (None if args.phone_bin else find_helper(args.phone_cli, Path.home()))
    routes = [LusorAi(phone, lusor_bin) if n == "lusor-ai" else
              PhoneCli(phone, phone_bin.absolute(), n, helper, args.label) for n in names]
    return execute(phone, routes, pick_cases(args.cases), args.repeat, APK, ROOT / "reports", _command(args))


def _command(args) -> str:
    """The same run again, without the phone's serial or local paths."""
    parts = ["./didit", "run", "--repeat", str(args.repeat)]
    for flag, value in (("--routes", args.routes), ("--cases", args.cases)):
        if value:
            parts += [flag, shlex.quote(value)]
    parts += ["--phone-bin", "PATH", "--label", shlex.quote(args.label)] if args.phone_bin else ["--phone-cli", args.phone_cli]
    parts += ["--lusor-ai", args.lusor_ai]
    if args.helper_dex:
        parts += ["--helper-dex", "PATH"]
    return " ".join(parts)


def _version(text: str) -> str:
    if not re.fullmatch(r"\d+\.\d+\.\d+[0-9A-Za-z.-]*", text):
        raise argparse.ArgumentTypeError("give an exact version, such as 0.7.1")
    return text


def _repeat(text: str) -> int:
    if not text.isdigit() or int(text) < 1:
        raise argparse.ArgumentTypeError("give a number from 1")
    return int(text)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="didit", description="Checks whether a phone really did what the tool said it did.")
    commands = parser.add_subparsers(dest="command", required=True)
    versions = argparse.ArgumentParser(add_help=False)
    versions.add_argument("--phone-cli", type=_version, default=PHONE_CLI, metavar="VERSION")
    versions.add_argument("--lusor-ai", type=_version, default=LUSOR_AI, metavar="VERSION")
    commands.add_parser("setup", parents=[versions], help="install the tools to test into tools/")
    r = commands.add_parser("run", parents=[versions], help="run the cases on a phone and write a report")
    r.add_argument("--device", metavar="ID", help="which phone, if more than one is connected")
    r.add_argument("--routes", metavar="A,B", help=f"default: {','.join(ROUTES)}")
    r.add_argument("--cases", metavar="A,B", help="default: all; the easier cases they rely on are added")
    r.add_argument("--repeat", type=_repeat, default=3, metavar="N")
    r.add_argument("--phone-bin", type=Path, metavar="PATH", help="test your own phone-cli build; needs --label")
    r.add_argument("--label", help="what to call that build in the report")
    r.add_argument("--helper-dex", type=Path, metavar="PATH", help="Lusor's classes.dex, if the daemon-dex route cannot find it")
    c = commands.add_parser("compare", help="show what changed between two runs")
    c.add_argument("old", type=Path)
    c.add_argument("new", type=Path)
    args = parser.parse_args(argv)

    if args.command == "run":
        if bool(args.phone_bin) != bool(args.label):
            parser.error("--phone-bin and --label go together")
        try:
            pick_cases(args.cases), pick_routes(args.routes)
        except ValueError as e:
            parser.error(str(e))

    def stop(*_):
        raise KeyboardInterrupt
    for s in STOPS[1:]:  # Python already does this for Ctrl-C
        if signal.getsignal(s) != signal.SIG_IGN:  # nohup asks to ignore a closed terminal
            signal.signal(s, stop)
    try:
        if args.command == "setup":
            return setup(args)
        if args.command == "run":
            return run(args)
        try:
            print(compare(*(json.loads(p.read_text(encoding="utf-8")) for p in (args.old, args.new))))
        except (OSError, ValueError, KeyError, TypeError):
            raise RigError("Give two .json files from reports/.") from None
        return 0
    except RigError as e:
        print(e, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Interrupted.", file=sys.stderr)
        return 1
