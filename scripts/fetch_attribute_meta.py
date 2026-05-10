#!/usr/bin/env python3
"""
Fetch SC2 attribute metadata from sc2arcade.com and bake into static lookup files.

SC2 replays store game/player attributes as compact 4-byte codes (e.g., "Fasr" for
"Faster" game speed). This script fetches the attribute definitions — human-readable
names, descriptions, and all possible values with labels — from the sc2arcade.com API
and merges them into a single lookup table.

The output files live in s2repdump/data/ and are checked into version control. They
enable downstream consumers to resolve attribute codes to meaningful names without
making API calls at runtime.

When to re-run this script:
  - A new Star Battle map variant is published on Battle.net
  - An existing map adds or renames lobby attributes
  - You want to refresh the metadata after a game patch

How to add a new map:
  1. Find the map on sc2arcade.com (e.g., https://sc2arcade.com/map/2/12345)
  2. Note its regionId (1=US, 2=EU) and bnetId from the URL
  3. Add a (label, regionId, bnetId) tuple to SOURCES below
  4. Run: python scripts/fetch_attribute_meta.py

Usage:
    cd s2repdump
    python scripts/fetch_attribute_meta.py
"""

import json
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

API_BASE = "https://sc2arcade.com/api/maps"

# Each tuple is (human_label, regionId, bnetId).
# regionId: 1=US, 2=EU. bnetId: the map/mod's Battle.net document ID.
SOURCES: List[Tuple[str, int, int]] = [
    # --- Blizzard core mods (namespace 999) ---
    # These define the base game attributes shared by all SC2 arcade maps:
    # controller type (Human/Computer), game speed, teams, game mode, privacy, etc.
    # All three are needed because each mod may extend the attribute set.
    ("Core.SC2Mod",     1, 1),
    ("Liberty.SC2Mod",  1, 2),
    ("Swarm.SC2Mod",    1, 18),

    # --- Star Battle Reloaded ---
    # The actively maintained SBR map. Each region has its own bnetId and publishes
    # its own attribute namespace (distinct from the core 999 namespace).
    ("SBR (US)",        1, 333771),
    ("SBR (EU)",        2, 235210),
    ("SBR Test (EU)",   2, 260279),

    # --- Star Battle Omega ---
    # A Star Battle variant with its own attribute namespace.
    ("SB Omega (US)",   1, 293068),
    ("SB Omega (EU)",   2, 204864),

    # --- Star Battle 3.1 ---
    # Legacy Star Battle variant, still played occasionally.
    ("SB 3.1 (EU)",     2, 253580),
    ("SB 3.1 (EU alt)", 2, 175904),
]

OUTPUT_DIR = Path(__file__).resolve().parent.parent / "s2repdump" / "data"


def fetch_map_details(region_id: int, bnet_id: int) -> Dict[str, Any]:
    url = f"{API_BASE}/{region_id}/{bnet_id}/details"
    req = urllib.request.Request(url, headers={
        "Accept": "application/json",
        "User-Agent": "s2repdump/dev (attribute metadata fetcher)",
    })
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read())


def extract_attributes(details: Dict[str, Any]) -> List[Dict[str, Any]]:
    return details.get("info", {}).get("attributes", [])


def merge_attribute(
    merged: Dict[str, Dict[str, Any]],
    attr: Dict[str, Any],
    source_label: str,
) -> None:
    """Merge a single attribute definition into the combined dict.

    Key is "namespace/attrid". Values dicts are unioned. Name/tip take any
    non-null value (they should be consistent across sources for the same attr).
    """
    ns = attr["instance"]["namespace"]
    aid = attr["instance"]["id"]
    key = f"{ns}/{aid}"

    name = (attr.get("visual") or {}).get("text")
    tip = (attr.get("visual") or {}).get("tip")

    values: Dict[str, str] = {}
    for v in attr.get("values", []):
        code = v["value"]
        label = (v.get("visual") or {}).get("text", "")
        values[code] = label

    if key not in merged:
        merged[key] = {
            "name": name,
            "tip": tip,
            "values": values,
            "sources": [source_label],
        }
    else:
        existing = merged[key]
        if name and not existing["name"]:
            existing["name"] = name
        if tip and not existing["tip"]:
            existing["tip"] = tip
        existing["values"].update(values)
        if source_label not in existing["sources"]:
            existing["sources"].append(source_label)


def write_json(merged: Dict[str, Dict[str, Any]], source_urls: List[str]) -> Path:
    out = OUTPUT_DIR / "attribute_meta.json"
    data = {
        "_generated": datetime.now(timezone.utc).isoformat(),
        "_sources": source_urls,
        "attributes": merged,
    }
    out.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    return out


def _json_to_python_literal(obj: Any, indent: int = 0) -> str:
    """Convert a JSON-compatible object to a Python literal string."""
    prefix = "    " * indent
    if obj is None:
        return "None"
    if isinstance(obj, bool):
        return "True" if obj else "False"
    if isinstance(obj, (int, float)):
        return repr(obj)
    if isinstance(obj, str):
        return repr(obj)
    if isinstance(obj, list):
        if not obj:
            return "[]"
        items = ", ".join(_json_to_python_literal(v) for v in obj)
        return f"[{items}]"
    if isinstance(obj, dict):
        if not obj:
            return "{}"
        lines = ["{"]
        for k, v in obj.items():
            val_str = _json_to_python_literal(v, indent + 1)
            lines.append(f"{prefix}    {repr(k)}: {val_str},")
        lines.append(f"{prefix}}}")
        return "\n".join(lines)
    return repr(obj)


def write_python(merged: Dict[str, Dict[str, Any]]) -> Path:
    out = OUTPUT_DIR / "attribute_meta.py"
    content = _json_to_python_literal(merged)
    lines = [
        "# AUTO-GENERATED by scripts/fetch_attribute_meta.py — DO NOT EDIT",
        "",
        f"ATTRIBUTE_META = {content}",
        "",
    ]
    out.write_text("\n".join(lines))
    return out


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    merged: Dict[str, Dict[str, Any]] = {}
    source_urls: List[str] = []

    for label, region_id, bnet_id in SOURCES:
        url = f"{API_BASE}/{region_id}/{bnet_id}/details"
        source_urls.append(url)
        print(f"Fetching {label} ({url}) ...", end=" ", flush=True)
        try:
            details = fetch_map_details(region_id, bnet_id)
            attrs = extract_attributes(details)
            for attr in attrs:
                merge_attribute(merged, attr, label)
            print(f"OK ({len(attrs)} attributes)")
        except Exception as e:
            print(f"FAILED: {e}", file=sys.stderr)
            sys.exit(1)
        time.sleep(0.5)

    json_path = write_json(merged, source_urls)
    py_path = write_python(merged)

    print()
    print(f"Merged {len(merged)} unique attributes")
    print(f"  JSON: {json_path}")
    print(f"  Python: {py_path}")


if __name__ == "__main__":
    main()
