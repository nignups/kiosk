"""Collect the lead headline from six news sites into ticker/headlines.json for the kiosk ticker.

Each source lists ways to find its lead story, tried in order: the site's front page
first where the lead can be picked out of the HTML, then the site's RSS feed (first item).
"""
import html, json, pathlib, re, sys, urllib.request, xml.etree.ElementTree as ET
from datetime import datetime, timezone

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15"
OUT = pathlib.Path("ticker/headlines.json")

def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en-GB,en;q=0.9"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode(r.headers.get_content_charset() or "utf-8", "replace")

def clean(t):
    t = re.sub(r"<[^>]+>", " ", t)
    t = html.unescape(re.sub(r"\s+", " ", t)).strip()
    return t

def rss_first(url):
    root = ET.fromstring(fetch(url).encode("utf-8"))
    for it in root.iter("item"):
        t = clean(it.findtext("title") or "")
        if t:
            return t
    for it in root.iter("{http://www.w3.org/2005/Atom}entry"):
        t = clean(it.findtext("{http://www.w3.org/2005/Atom}title") or "")
        if t:
            return t

def html_first(url, pattern, min_words=4):
    page = fetch(url)
    for m in re.finditer(pattern, page, re.S | re.I):
        t = clean(m.group(1))
        if len(t.split()) >= min_words and len(t) < 200:
            return t

SOURCES = [
    ("New York Times", [("rss", "https://rss.nytimes.com/services/xml/rss/nyt/HomePage.xml")]),
    ("BBC News", [("rss", "https://feeds.bbci.co.uk/news/rss.xml?edition=uk")]),
    ("Haaretz", [
        ("html", "https://www.haaretz.com/", r"<h1[^>]*>(.*?)</h1>"),
        ("html", "https://www.haaretz.com/", r"<h2[^>]*>(.*?)</h2>"),
        ("rss", "https://www.haaretz.com/srv/haaretz-latest-headlines"),
    ]),
    ("Sky Sports · Newcastle", [
        ("html", "https://www.skysports.com/newcastle-united-news", r'class="[^"]*news-list__headline-link[^"]*"[^>]*>(.*?)</a>'),
        ("html", "https://www.skysports.com/newcastle-united-news", r'class="[^"]*headline[^"]*"[^>]*>(.*?)</'),
    ]),
    ("CNN", [
        ("html", "https://lite.cnn.com/", r'<li[^>]*class="card--lite"[^>]*>\s*<a[^>]*>(.*?)</a>'),
        ("html", "https://lite.cnn.com/", r"<li[^>]*>\s*<a[^>]*>(.*?)</a>"),
    ]),
]

old = {}
if OUT.exists():
    try:
        old = {i["source"]: i for i in json.loads(OUT.read_text(encoding="utf-8")).get("items", [])}
    except Exception:
        pass

items = []
for name, ways in SOURCES:
    got = None
    for w in ways:
        try:
            got = rss_first(w[1]) if w[0] == "rss" else html_first(w[1], w[2])
        except Exception as exc:
            print(f"{name} via {w[1]}: {exc}")
            got = None
        if got:
            print(f"{name}: {got}   [{w[0]} {w[1]}]")
            break
    if got:
        items.append({"source": name, "title": got})
    elif name in old:
        print(f"{name}: kept previous headline")
        items.append(old[name])
    else:
        print(f"{name}: nothing found")

# Forex: dollar to shekel, European Central Bank reference rate (fallback: open.er-api.com)
rate = None
for url, path in (("https://api.frankfurter.dev/v1/latest?from=USD&to=ILS", ("rates", "ILS")),
                  ("https://open.er-api.com/v6/latest/USD", ("rates", "ILS"))):
    try:
        data = json.loads(fetch(url))
        rate = float(data[path[0]][path[1]])
        break
    except Exception as exc:
        print(f"Forex via {url}: {exc}")
if rate:
    items.append({"source": "Forex", "title": f"$1 = NIS {rate:.2f}"})
    print(f"Forex: $1 = NIS {rate:.2f}")
elif "Forex" in old:
    items.append(old["Forex"])

if not items:
    sys.exit("No headlines found; keeping the previous file")
prev_items = None
if OUT.exists():
    try:
        prev = json.loads(OUT.read_text(encoding="utf-8"))
        prev_items, prev_updated = prev.get("items"), prev.get("updated")
    except Exception:
        prev_updated = None
if items == prev_items:
    print("No change")
else:
    # "updated" records when the ticker's content last changed, in UTC
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps({"updated": stamp, "items": items}, ensure_ascii=False, indent=1), encoding="utf-8")
    print("Saved, updated", stamp)
