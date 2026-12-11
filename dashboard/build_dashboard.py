"""Inject output/dashboard_data.json into dashboard/template.html -> site/index.html."""
import json
from pathlib import Path

root = Path(__file__).resolve().parents[1]
data = json.loads((root / "output" / "dashboard_data.json").read_text(encoding="utf-8"))
payload = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
html = (root / "dashboard" / "template.html").read_text(encoding="utf-8").replace("__DATA__", payload)
out = root / "site" / "index.html"
out.parent.mkdir(exist_ok=True)
out.write_text(html, encoding="utf-8")
print(f"Dashboard -> {out} ({len(html) // 1024} KB)")
