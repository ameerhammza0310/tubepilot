"""Build tubepilot/assets/anim/icons.json.gz from the Tabler Icons npm package (MIT licence).

    npm pack @tabler/icons && tar xzf tabler-icons-*.tgz
    python3 tools/build_icons.py package/

Each icon: outline paths ("o", 24x24 grid, stroke drawn), filled paths ("f", when Tabler has a filled
version), search tags ("t") and category ("c").
"""
from __future__ import annotations

import gzip
import json
import sys
from pathlib import Path

src = Path(sys.argv[1])
meta = json.loads((src / "icons.json").read_text())
outline = json.loads((src / "tabler-nodes-outline.json").read_text())
filled = json.loads((src / "tabler-nodes-filled.json").read_text())
out = {}
for name, nodes in outline.items():
    m = meta.get(name, {})
    item = {"o": [a["d"] for tag, a in nodes if tag == "path" and a.get("d")],
            "t": [t for t in m.get("tags", []) if isinstance(t, str)][:14], "c": m.get("category", "")}
    if name in filled:
        item["f"] = [a["d"] for tag, a in filled[name] if tag == "path" and a.get("d")]
    out[name] = item
dest = Path(__file__).resolve().parent.parent / "tubepilot" / "assets" / "anim" / "icons.json.gz"
dest.write_bytes(gzip.compress(json.dumps(out, separators=(",", ":")).encode(), 9))
print(f"{len(out)} icons -> {dest} ({dest.stat().st_size // 1024} KB)")
