#!/usr/bin/env python3
import fnmatch
import re
import sys
from pathlib import Path

if len(sys.argv) != 3:
    print("Usage: prune-kmods.py <exclusions.conf> <config>")
    sys.exit(1)

exclusions_file = Path(sys.argv[1])
config_file = Path(sys.argv[2])

if not exclusions_file.exists():
    print(f"prune-kmods: exclusions file not found: {exclusions_file}")
    sys.exit(0)

patterns = [
    line.strip()
    for line in exclusions_file.read_text().splitlines()
    if line.strip() and not line.strip().startswith("#")
]

if not patterns:
    print("prune-kmods: no exclusion patterns, skipping")
    sys.exit(0)

lines = config_file.read_text().splitlines(keepends=True)
removed = 0
new_lines = []
kmod_re = re.compile(r"^CONFIG_PACKAGE_(kmod-[^=]+)=m$")

for line in lines:
    m = kmod_re.match(line.strip())
    if m:
        pkg = m.group(1)
        if any(fnmatch.fnmatch(pkg, pat) for pat in patterns):
            new_lines.append(f"# CONFIG_PACKAGE_{pkg} is not set\n")
            removed += 1
            continue
    new_lines.append(line)

config_file.write_text("".join(new_lines))
print(f"prune-kmods: removed {removed} kmod entries")