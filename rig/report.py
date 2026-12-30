"""Turns the results into one Markdown file for people and one JSON file for `didit compare`."""
import json
import re
from collections import Counter, defaultdict
from dataclasses import asdict
from pathlib import Path

from rig.phone import RigError
from rig.verdict import Received, as_expected

# Worst first, so a mixed result starts with what matters.
ORDER = ["LIED", "failed", "false alarm", "refused", "skipped", "pass"]


def cell(verdicts: list[str]) -> str:
    counts = Counter(verdicts)
    if set(counts) == {"skipped"}:
        return "skipped"
    return ", ".join(f"{v} {counts[v]}/{len(verdicts)}" for v in ORDER if counts[v])


def group(rows) -> dict:
    """{(route, case): rows}, in the order they ran."""
    groups = defaultdict(list)
    for r in rows:
        groups[r.route, r.case].append(r)
    return dict(groups)


def to_json(meta: dict, rows) -> str:
    return json.dumps({"meta": meta, "rows": [asdict(r) for r in rows]}, ensure_ascii=False, indent=1) + "\n"


def grid(rows) -> list[list[str]]:
    groups = group(rows)
    routes = list(dict.fromkeys(route for route, _ in groups))
    cases = list(dict.fromkeys(case for _, case in groups))
    return [["", *routes]] + [
        [case, *(cell([r.verdict for r in groups[route, case]]) if (route, case) in groups else "" for route in routes)]
        for case in cases]


def _inconclusive(groups: dict, key) -> bool:
    rows = groups[key]
    control = groups.get((key[0], rows[0].control))
    return bool(control) and any(r.verdict != "pass" for r in control) and any(r.verdict != "pass" for r in rows)


def _code(text: str) -> str:
    fence = "`" * (max((len(m) for m in re.findall("`+", text)), default=0) + 1)
    pad = " " if "`" in text else ""
    return f"{fence}{pad}{text}{pad}{fence}"


def _shown(r: Received | None) -> str:
    if r is None:
        return "not read"
    parts = []
    if r.text:
        text = json.dumps(r.text, ensure_ascii=False)
        parts.append(_code(text) if len(r.text) <= 80 else
                     f"{_code(json.dumps(r.text[:30], ensure_ascii=False) + ' … ' + json.dumps(r.text[-20:], ensure_ascii=False))}"
                     f" ({len(r.text):,} characters)")
    if r.taps:
        parts.append("tap on " + ", ".join(r.taps))
    if r.scrolls:
        parts.append("scroll " + ", ".join(r.scrolls))
    return " and ".join(parts) or "nothing"


SECTIONS = [
    ("What works", ""),
    ("Correctly refused", "The right answer here was to refuse, and the tool did."),
    ("Missing features", "The tool said clearly that it could not do this. Nothing wrong reached the app."),
    ("Refused only sometimes", "The tool refused, although the same action worked in another attempt."),
    ("Said ok, but was not", "The tool reported success, and the app got something else."),
    ("Other failures", "The tool hung or crashed, or it reported an error although something had reached the app."),
    ("Not conclusive", "An easier version of the same action also had problems, so this result proves little."),
    ("Skipped", ""),
]


def _section(groups: dict, key) -> str:
    rows = groups[key]
    verdicts = {r.verdict for r in rows}
    if verdicts == {"skipped"}:
        return "Skipped"
    if verdicts == {"pass"}:
        return "What works"
    if _inconclusive(groups, key):
        return "Not conclusive"
    if "LIED" in verdicts:
        return "Said ok, but was not"
    if verdicts & {"failed", "false alarm"}:
        return "Other failures"
    if "refused" in verdicts:
        if rows[0].expect == "refused":
            return "Correctly refused"
        return "Refused only sometimes" if "pass" in verdicts else "Missing features"
    return "Skipped"


def to_markdown(meta: dict, rows) -> str:
    groups = group(rows)
    tools = ", ".join(f"{name} {version}" for name, version in meta["tools"].items()) or "none"
    out = ["# Did it really happen?", "",
           "Each action was sent through a tool to a test app, which recorded what it really received. "
           "These results are for this phone only.", "",
           f"- Tools: {tools}", f"- Phone: {meta['model']}, Android {meta['android']}",
           f"- Date: {meta['date']}", f"- Times each case ran: {meta['repeat']}", "", "## Results", ""]
    table = grid(rows)
    out += ["| " + " | ".join(table[0]) + " |", "| " + " | ".join("---" for _ in table[0]) + " |"]
    out += ["| " + " | ".join(line) + " |" for line in table[1:]]

    placed = defaultdict(lambda: defaultdict(list))
    for (route, case), case_rows in groups.items():
        section = _section(groups, (route, case))
        why = next((r.note for r in case_rows if r.verdict == "skipped"), "") if section == "Skipped" else ""
        if section == "Correctly refused":  # so that a refusal for an unrelated reason can be seen
            why = next((" ".join(r.note.split()) for r in case_rows if r.verdict == "refused"), "")
        placed[section][case, cell([r.verdict for r in case_rows]), why].append(route)
    for title, meaning in SECTIONS:
        if title not in placed:
            continue
        out += ["", f"## {title}", ""] + ([meaning, ""] if meaning else [])
        if title == "Skipped":
            reasons = defaultdict(lambda: defaultdict(list))
            for (case, _, why), routes in placed[title].items():
                for route in routes:
                    reasons[route][why].append(case)
            out += [f"- {route}: {'every case' if len(cases) == len(table) - 1 else ', '.join(cases)}. Reason: {why}"
                    for route, whys in reasons.items() for why, cases in whys.items()]
        else:
            out += [f"- {case} ({', '.join(routes)}): {result}" + (f". Tool said: {_code(why)}" if why else "") for (case, result, why), routes in placed[title].items()]

    problems = [r for r in rows if r.verdict != "skipped" and not as_expected(r.verdict, r.expect)
                or r.verdict == "skipped" and r.attempt]
    if problems:
        out += ["", "## Every unexpected result", "",
                "Long texts are shortened here. The JSON file next to this report has them complete.", ""]
        attempts = defaultdict(list)
        for r in problems:
            said = f" Tool said: {_code(' '.join(r.note.split()))}" if r.note else ""
            result = f"{r.verdict}. Asked for {_shown(r.want)}. App got {_shown(r.got)}.{said}"
            attempts[r.case, r.route, result].append(str(r.attempt))
        for (case, route, result), which in attempts.items():
            numbers = " and ".join(filter(None, (", ".join(which[:-1]), which[-1])))
            out.append(f"- **{case}**, {route}, attempt{'s' if len(which) > 1 else ''} {numbers}: {result}")
    out += ["", "## Run it again", "", f"    {meta['command']}", ""]
    return "\n".join(out)


def write(folder: Path, meta: dict, rows, serials: list[str]) -> tuple[Path, Path]:
    markdown, data = to_markdown(meta, rows), to_json(meta, rows)
    if any(s.lower() in (markdown + data).lower() for s in serials):
        raise RigError("The phone's serial number was about to be written to the report.")
    name = "-".join(f"{tool}-{version}" for tool, version in meta["tools"].items()) or "no-tool"
    name = re.sub(r"[^A-Za-z0-9.]+", "-", f"{name}-android{meta['android']}").strip("-")
    folder.mkdir(parents=True, exist_ok=True)
    n, stem = 1, name
    while (folder / f"{stem}.md").exists() or (folder / f"{stem}.json").exists():
        n += 1
        stem = f"{name}-{n}"
    paths = folder / f"{stem}.md", folder / f"{stem}.json"
    for path, content in zip(paths, (markdown, data)):
        path.write_text(content, encoding="utf-8")
    return paths
