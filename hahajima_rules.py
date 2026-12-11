"""Shared timetable completeness rules (standard library only)."""
import re
from pathlib import Path
from datetime import datetime, timedelta

def planned_hahajima_directions(day):
    """Read the same bounded planned timetable used by the calendar.

    Fail closed if its declarations change or the day is outside coverage.
    This is only a completeness check, never evidence that a ship operated.
    """
    try:
        html = Path(__file__).with_name("index.html").read_text(encoding="utf-8")
        voyages = re.search(r"const BASE_VOYAGES = \[(.*?)\n    \];", html, re.S)
        rests = re.search(r"const HAHAJIMA_REST_DAYS = new Set\(\[(.*?)\]\);", html, re.S)
        bounds = re.search(r"if \(dateStr < '(\d{4}-\d{2}-\d{2})' \|\| dateStr > '(\d{4}-\d{2}-\d{2})'\)", html)
        if not (voyages and rests and bounds) or not bounds[1] <= day <= bounds[2]:
            return None
        arrivals = set(re.findall(r"chichiArr: '(\d{4}-\d{2}-\d{2})'", voyages[1]))
        departures = set(re.findall(r"chichiDep: '(\d{4}-\d{2}-\d{2})'", voyages[1]))
        if not arrivals or not departures:
            return None
        if day in re.findall(r"'([0-9-]+)'", rests[1]):
            return set()
        if day in arrivals:
            return {"out"}
        if day in departures:
            return {"out", "back"}
        yesterday = (datetime.fromisoformat(day) - timedelta(days=1)).date().isoformat()
        return {"back"} if yesterday in arrivals else {"out", "back"}
    except (OSError, ValueError):
        return None



def complete_hahajima_report(rows, day):
    if not isinstance(day, str):
        return False
    rows = [r for r in rows if r.get("target_date") == day]
    reported = {r.get("direction") for r in rows}
    if len(reported) != len(rows) or not reported <= {"out", "back"}:
        return False
    resolved = {r["direction"] for r in rows if r.get("cancelled") or r.get("scheduled_rest")
                or re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", r.get("departure") or "")}
    planned = planned_hahajima_directions(day)
    return resolved == reported and (resolved == {"out", "back"} or bool(planned) and resolved == planned)
