"""Fetch the BBC News feed and save the latest headlines as news/headlines.json for the kiosk."""
import json, pathlib, sys, urllib.request, xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

# The video-and-audio front page feed asked for first; BBC's main front page feed if that one is gone.
FEEDS = [
    "https://feeds.bbci.co.uk/news/video_and_audio/news_front_page/rss.xml?edition=uk",
    "https://feeds.bbci.co.uk/news/rss.xml?edition=uk",
]
OUT = pathlib.Path("news/headlines.json")

root = used = None
for url in FEEDS:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (kiosk headline fetcher)"})
        with urllib.request.urlopen(req, timeout=30) as r:
            root = ET.fromstring(r.read())
        used = url
        break
    except Exception as exc:
        print(f"{url}: {exc}")
if root is None:
    sys.exit("No feed could be read; keeping the previous file")
print("Using", used)

items = []
for it in root.iter("item"):
    title = (it.findtext("title") or "").strip()
    if not title:
        continue
    when = None
    pub = it.findtext("pubDate")
    if pub:
        try:
            when = parsedate_to_datetime(pub).isoformat()
        except (TypeError, ValueError):
            pass
    items.append({"title": title, "published": when, "link": (it.findtext("link") or "").strip()})
    if len(items) >= 12:
        break

if not items:
    sys.exit("Feed had no headlines; keeping the previous file")

new = json.dumps({"source": "BBC News", "feed": used, "items": items}, ensure_ascii=False, indent=1)
if OUT.exists() and OUT.read_text(encoding="utf-8") == new:
    print("No change")
else:
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(new, encoding="utf-8")
    print(f"Saved {len(items)} headlines")
