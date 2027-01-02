#!/usr/bin/env python3
"""读取 devices.json，根据 --select 生成 GitHub Actions matrix。"""
import argparse
import json
import sys

parser = argparse.ArgumentParser()
parser.add_argument("--devices-json", required=True)
parser.add_argument("--select", default="all")
args = parser.parse_args()

with open(args.devices_json) as f:
    data = json.load(f)

devices = data["devices"]

if args.select == "all":
    selected = devices
else:
    slugs = [s.strip() for s in args.select.split(",") if s.strip()]
    by_slug = {d["slug"]: d for d in devices}
    selected, missing = [], []
    for s in slugs:
        if s in by_slug:
            selected.append(by_slug[s])
        else:
            missing.append(s)
    if missing:
        print(f"Unknown device slug(s): {', '.join(missing)}", file=sys.stderr)
        print(f"Available: {', '.join(sorted(by_slug))}", file=sys.stderr)
        sys.exit(1)

matrix = {
    "include": [
        {
            "slug": d["slug"],
            "name": d["name"],
            "has_sysupgrade": d["has_sysupgrade"],
            "wifi_builtin": d.get("wifi_builtin", ""),
        }
        for d in selected
    ]
}

print(json.dumps(matrix))