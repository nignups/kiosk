"""Gather top headlines for the kiosk's News Central panel into news/central.json.

Each section lists RSS feeds in order of preference. The section takes the top stories of
each feed in turn (feed order follows each site's own editorial ranking), drops duplicates,
and keeps the first few. A section that fails keeps its previous headlines.
"""
import email.utils, html, json, pathlib, re, urllib.request, xml.etree.ElementTree as ET
from datetime import datetime, timezone

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15"
OUT = pathlib.Path("news/central.json")
PER_SECTION = 8
MAX_AGE_H = 2  # Simon: no headline more than 2 hours old (the page also re-checks)
MEDIA = "{http://search.yahoo.com/mrss/}"

SECTIONS = [
    ("israel", "Israel & Middle East", [
        ("Haaretz", "https://www.haaretz.com/srv/haaretz-latest-headlines"),
        ("BBC", "https://feeds.bbci.co.uk/news/world/middle_east/rss.xml"),
        ("Jerusalem Post", "https://www.jpost.com/rss/rssfeedsisraelnews.aspx"),
        ("Guardian", "https://www.theguardian.com/world/middleeast/rss"),
    ]),
    ("uspol", "US Politics", [
        ("New York Times", "https://rss.nytimes.com/services/xml/rss/nyt/Politics.xml"),
        ("Politico", "https://rss.politico.com/politics-news.xml"),
        ("NPR", "https://feeds.npr.org/1014/rss.xml"),
    ]),
    ("uk", "UK", [
        ("BBC", "https://feeds.bbci.co.uk/news/uk/rss.xml"),
        ("Guardian", "https://www.theguardian.com/uk-news/rss"),
        ("Sky News", "https://feeds.skynews.com/feeds/rss/uk.xml"),
    ]),
    ("football", "Football", [
        ("BBC Sport", "https://feeds.bbci.co.uk/sport/football/rss.xml"),
        ("Guardian", "https://www.theguardian.com/football/rss"),
    ]),
    ("nufc", "Newcastle United", [
        ("BBC Sport", "https://feeds.bbci.co.uk/sport/football/teams/newcastle-united/rss.xml"),
        ("Guardian", "https://www.theguardian.com/football/newcastleunited/rss"),
        ("Chronicle", "https://www.chroniclelive.co.uk/all-about/newcastle-united-fc?service=rss"),
        ("Sky Sports", "https://www.skysports.com/rss/11678"),
    ]),
]

def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en-GB,en;q=0.9"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()

def clean(t):
    t = re.sub(r"<[^>]+>", " ", t or "")
    return html.unescape(re.sub(r"\s+", " ", t)).strip()

def when(s):
    if not s:
        return None
    try:
        d = email.utils.parsedate_to_datetime(s)
    except Exception:
        try:
            d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except Exception:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc)

def image(it):
    best, best_w = None, -1
    for tag in (MEDIA + "thumbnail", MEDIA + "content"):
        for m in it.iter(tag):
            u = m.get("url")
            if not u or (m.get("medium") not in (None, "image") and tag.endswith("content")):
                continue
            w = int(m.get("width") or 0)
            if w > best_w and (w <= 800 or best is None):
                best, best_w = u, w
    if not best:
        e = it.find("enclosure")
        if e is not None and (e.get("type") or "").startswith("image"):
            best = e.get("url")
    return best

def read_feed(source, url, max_age_h=None):
    max_age_h = MAX_AGE_H if max_age_h is None else max_age_h
    root = ET.fromstring(fetch(url))
    now = datetime.now(timezone.utc)
    out = []
    for it in root.iter("item"):
        title = clean(it.findtext("title"))
        link = (it.findtext("link") or "").strip()
        d = when(it.findtext("pubDate") or it.findtext("{http://purl.org/dc/elements/1.1/}date"))
        if not title or len(title) < 12:
            continue
        if not d or (now - d).total_seconds() > max_age_h * 3600:
            continue
        out.append({"title": title, "source": source, "link": link,
                    "time": d.strftime("%Y-%m-%dT%H:%M:%SZ") if d else None, "image": image(it)})
    return out

def key(t):
    return re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()[:60]

old = {}
if OUT.exists():
    try:
        old = {s["id"]: s for s in json.loads(OUT.read_text(encoding="utf-8")).get("sections", [])}
    except Exception:
        pass

def nufc_section(name, feeds):
    """Newcastle is the exception to the 2-hour rule (Simon): every story from the last
    2 hours, plus the latest story from each source that has nothing that recent."""
    now = datetime.now(timezone.utc)
    fresh, fallback, seen = [], [], set()
    for source, url in feeds:
        try:
            items = read_feed(source, url, max_age_h=24 * 30)
        except Exception as exc:
            print(f"{name} / {source}: {exc}")
            continue
        # Skip general roundups that are only tagged Newcastle (e.g. Guardian "10 talking points")
        items = [i for i in items if re.search(r"newcastle|magpies|nufc|st james", i["title"], re.I)]
        items.sort(key=lambda i: i["time"], reverse=True)
        print(f"{name} / {source}: {len(items)} items")
        got_fresh = False
        for i in items:
            k = key(i["title"])
            if k in seen:
                continue
            age_h = (now - datetime.fromisoformat(i["time"].replace("Z", "+00:00"))).total_seconds() / 3600
            if age_h <= MAX_AGE_H:
                fresh.append(i); seen.add(k); got_fresh = True
        if not got_fresh and items and key(items[0]["title"]) not in seen:
            fallback.append(items[0]); seen.add(key(items[0]["title"]))
    fresh.sort(key=lambda i: i["time"], reverse=True)
    fallback.sort(key=lambda i: i["time"], reverse=True)
    return (fresh + fallback)[:PER_SECTION]

sections, taken_links = [], set()
for sid, name, feeds in SECTIONS:
    if sid == "nufc":
        picked = nufc_section(name, feeds)
        sections.append({"id": sid, "name": name, "items": picked})
        for i in picked:
            print("   ", i["source"], "|", i["time"], "|", i["title"])
        continue
    lists = []
    for source, url in feeds:
        try:
            items = read_feed(source, url)
            print(f"{name} / {source}: {len(items)} items")
            lists.append(items)
        except Exception as exc:
            print(f"{name} / {source}: {exc}")
    picked, seen = [], set()
    depth = 0
    while len(picked) < PER_SECTION and any(depth < len(l) for l in lists):
        for l in lists:
            if depth < len(l) and len(picked) < PER_SECTION:
                i = l[depth]
                k = key(i["title"])
                if k in seen or i["link"] in taken_links:
                    continue
                seen.add(k)
                picked.append(i)
        depth += 1
    taken_links.update(i["link"] for i in picked)
    sections.append({"id": sid, "name": name, "items": picked})
    for i in picked:
        print("   ", i["source"], "|", i["title"])

if sections:
    prev = None
    if OUT.exists():
        try:
            prev = json.loads(OUT.read_text(encoding="utf-8")).get("sections")
        except Exception:
            pass
    if sections == prev:
        print("No change")
    else:
        OUT.parent.mkdir(exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        OUT.write_text(json.dumps({"updated": stamp, "sections": sections}, ensure_ascii=False, indent=1), encoding="utf-8")
        print("Saved", stamp)
