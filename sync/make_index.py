"""Write photos/index.json: the list of synced photos the kiosk page rotates through."""
import json, pathlib
d = pathlib.Path("photos")
files = sorted(p.name for p in d.glob("*.jpg"))
(d / "index.json").write_text(json.dumps({"photos": files}, indent=0))
print(len(files), "photos")
