"""Shows what changed between two saved runs."""
from collections import Counter, defaultdict
from fractions import Fraction

from rig.report import cell


def _groups(report: dict) -> dict:
    groups = defaultdict(list)
    for r in report["rows"]:
        groups[r["route"], r["case"]].append(r["verdict"])
    return dict(groups)


def _shares(verdicts: list[str]) -> dict:
    return {v: Fraction(n, len(verdicts)) for v, n in Counter(verdicts).items()}


def _name(report: dict) -> str:
    return ", ".join(f"{t} {v}" for t, v in report["meta"]["tools"].items())


def compare(old: dict, new: dict) -> str:
    out = [f"First:  {_name(old)} ({old['meta']['date']})", f"Second: {_name(new)} ({new['meta']['date']})", ""]
    if old["meta"]["model"] != new["meta"]["model"]:
        out.append(f"Careful: different phones, {old['meta']['model']} and {new['meta']['model']}.")
    if old["meta"]["android"] != new["meta"]["android"]:
        out.append(f"Careful: different versions, Android {old['meta']['android']} and {new['meta']['android']}.")
    a, b = _groups(old), _groups(new)
    both = [k for k in a if k in b]
    changes = [f"{route} / {case}: {cell(a[route, case])} -> {cell(b[route, case])}"
               for route, case in both if _shares(a[route, case]) != _shares(b[route, case])]
    out += changes or ["No changes."]
    out.append(f"Same in both: {len(both) - len(changes)} of {len(both)}.")
    for title, mine, other in (("Only in the first", a, b), ("Only in the second", b, a)):
        if only := [f"{route} / {case}" for route, case in mine if (route, case) not in other]:
            out.append(f"{title}: {'; '.join(only) if len(only) <= 6 else f'{len(only)} results'}")
    return "\n".join(out)
