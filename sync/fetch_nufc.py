"""Save Newcastle United's next fixture and last result to football/nufc.json for the kiosk.

Reads ESPN's public team schedules for the Premier League and the cup and European
competitions, merges them, and keeps only the next game and the last finished one.
"""
import json, pathlib, sys, urllib.request
from datetime import datetime, timezone

TEAM = "361"  # Newcastle United on ESPN
LEAGUES = ["eng.1", "eng.fa", "eng.league_cup", "uefa.champions", "uefa.europa", "uefa.europa.conf"]
OUT = pathlib.Path("football/nufc.json")
BASE = "https://site.api.espn.com/apis/site/v2/sports/soccer/{lg}/teams/" + TEAM + "/schedule"

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (kiosk)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)

def score(c):
    s = c.get("score")
    if isinstance(s, dict):
        s = s.get("displayValue", s.get("value"))
    try:
        return int(float(s))
    except (TypeError, ValueError):
        return None

events = {}
for lg in LEAGUES:
    for extra in ("", "?fixture=true"):
        try:
            data = get(BASE.format(lg=lg) + extra)
        except Exception as exc:
            print(f"{lg}{extra}: {exc}")
            continue
        for ev in data.get("events", []):
            comp = (ev.get("competitions") or [{}])[0]
            teams = comp.get("competitors") or []
            home = next((t for t in teams if t.get("homeAway") == "home"), None)
            away = next((t for t in teams if t.get("homeAway") == "away"), None)
            if not home or not away:
                continue
            st = (comp.get("status") or ev.get("status") or {}).get("type", {})
            events[ev["id"]] = {
                "date": ev.get("date"),
                "league": lg,
                "home": home["team"].get("shortDisplayName") or home["team"].get("displayName"),
                "away": away["team"].get("shortDisplayName") or away["team"].get("displayName"),
                "homeId": str(home["team"].get("id")),
                "homeScore": score(home), "awayScore": score(away),
                "state": st.get("state"),            # pre / in / post
                "completed": bool(st.get("completed")),
                "detail": st.get("shortDetail") or st.get("detail"),
            }

NAMES = {"eng.1": "Premier League", "eng.fa": "FA Cup", "eng.league_cup": "League Cup",
         "uefa.champions": "Champions League", "uefa.europa": "Europa League", "uefa.europa.conf": "Conference League"}
for e in events.values():
    e["competition"] = NAMES.get(e["league"], e["league"])

def when(e):
    return datetime.fromisoformat(e["date"].replace("Z", "+00:00"))

now = datetime.now(timezone.utc)
done = sorted((e for e in events.values() if e["completed"]), key=when)
ahead = sorted((e for e in events.values() if not e["completed"] and (e["state"] == "in" or when(e) > now)), key=when)
if not done and not ahead:
    sys.exit("No Newcastle games found; keeping the previous file")

out = {"next": ahead[0] if ahead else None, "last": done[-1] if done else None}
new = json.dumps(out, ensure_ascii=False, indent=1)
if OUT.exists() and OUT.read_text(encoding="utf-8") == new:
    print("No change")
else:
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(new, encoding="utf-8")
    print("Saved", new)
