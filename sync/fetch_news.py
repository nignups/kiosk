"""Gather top headlines for the kiosk's News Central panel into news/central.json.

Each section lists RSS feeds in order of preference. The section takes the top stories of
each feed in turn (feed order follows each site's own editorial ranking), drops duplicates,
and keeps the first few. A section that fails keeps its previous headlines.
"""
import email.utils, html, json, pathlib, re, urllib.request, xml.etree.ElementTree as ET
from datetime import datetime, timezone

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15"
OUT = pathlib.Path("news/central.json")
PER_SECTION = 5
MAX_AGE_H = 72  # ignore stories older than this
MEDIA = "{http://search.yahoo.com/mrss/}"

SECTIONS = [
    ("israel", "Israel", [
        ("Times of Israel", "https://www.timesofisrael.com/feed/"),
        ("Haaretz", "https://www.haaretz.com/srv/haaretz-latest-headlines"),
        ("Ynetnews", "https://www.ynetnews.com/Integration/StoryRss3089.xml"),
        ("Jerusalem Post", "https://www.jpost.com/rss/rssfeedsisraelnews.aspx"),
    ]),
    ("mideast", "Middle East", [
        ("BBC", "https://feeds.bbci.co.uk/news/world/middle_east/rss.xml"),
        ("Guardian", "https://www.theguardian.com/world/middleeast/rss"),
        ("Al Jazeera", "https://www.aljazeera.com/xml/rss/all.xml"),
    ]),
    ("uk", "UK", [
        ("BBC", "https://feeds.bbci.co.uk/news/uk/rss.xml"),
        ("Guardian", "https://www.theguardian.com/uk-news/rss"),
        ("Sky News", "https://feeds.skynews.com/feeds/rss/uk.xml"),
    ]),
    ("sport", "UK Sport", [
        ("BBC Sport", "https://feeds.bbci.co.uk/sport/rss.xml"),
        ("Guardian", "https://www.theguardian.com/uk/sport/rss"),
    ]),
    ("football", "Football", [
        ("BBC Sport", "https://feeds.bbci.co.uk/sport/football/rss.xml"),
        ("Guardian", "https://www.theguardian.com/football/rss"),
    ]),
    ("nufc", "Newcastle United", [
        ("BBC Sport", "https://feeds.bbci.co.uk/sport/football/teams/newcastle-united/rss.xml"),
        ("Chronicle", "https://www.chroniclelive.co.uk/all-about/newcastle-united-fc?service=rss"),
        ("Guardian", "https://www.theguardian.com/football/newcastleunited/rss"),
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

def read_feed(source, url):
    root = ET.fromstring(fetch(url))
    now = datetime.now(timezone.utc)
    out = []
    for it in root.iter("item"):
        title = clean(it.findtext("title"))
        link = (it.findtext("link") or "").strip()
        d = when(it.findtext("pubDate") or it.findtext("{http://purl.org/dc/elements/1.1/}date"))
        if not title or len(title) < 12:
            continue
        if d and (now - d).total_seconds() > MAX_AGE_H * 3600:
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

sections, taken_links = [], set()
for sid, name, feeds in SECTIONS:
    lists = []
    for source, url in feeds:
        try:
            items = read_feed(source, url)
            if sid == "sport":  # football has its own sections
                items = [i for i in items if "/football" not in i["link"]]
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
    # The lead story should carry a picture when one of the picks has it
    if picked and not picked[0].get("image"):
        for n, i in enumerate(picked[1:3], 1):
            if i.get("image"):
                picked.insert(0, picked.pop(n))
                break
    if picked:
        taken_links.update(i["link"] for i in picked)
        sections.append({"id": sid, "name": name, "items": picked})
    elif sid in old:
        print(f"{name}: kept previous headlines")
        sections.append(old[sid])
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
