#!/usr/bin/env python3
import argparse
import hashlib
import re
import sys
import zipfile
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("--slug", required=True)
parser.add_argument("--bin-dir", required=True)
parser.add_argument("--build-num", required=True)
parser.add_argument("--output-dir", default="release")
parser.add_argument("--zwrt-sha", default="unknown")
parser.add_argument("--device-name", default="")
args = parser.parse_args()

bin_dir = Path(args.bin_dir)
output_dir = Path(args.output_dir)
output_dir.mkdir(parents=True, exist_ok=True)

slug = args.slug
slug_re = re.compile(rf"(?:^|[-_]){re.escape(slug)}(?:[-_.]|$)")

artifacts = []
for f in sorted(bin_dir.iterdir()):
    if not f.is_file():
        continue
    if f.suffix not in (".bin", ".itb", ".img", ".trx", ".tar", ".gz"):
        continue
    if not slug_re.search(f.name):
        continue
    artifacts.append(f)

if not artifacts:
    print(f"ERROR: 未找到 {slug} 的产物 in {bin_dir}", file=sys.stderr)
    for f in sorted(bin_dir.iterdir())[:20]:
        print(f"  {f.name}", file=sys.stderr)
    sys.exit(1)

sha_lines = []
for art in artifacts:
    digest = hashlib.sha256(art.read_bytes()).hexdigest()
    sha_lines.append(f"{digest}  {art.name}")
sha_file = output_dir / "SHA256SUMS"
sha_file.write_text("\n".join(sha_lines) + "\n")

readme = output_dir / "README.txt"
readme.write_text(
    f"Device: {args.device_name or slug}\n"
    f"Slug:   {slug}\n"
    f"ZWRT:   {args.zwrt_sha}\n"
    f"Build:  #{args.build_num}\n"
    f"\nFiles:\n" + "".join(f"  - {a.name}\n" for a in artifacts)
)

zip_name = f"{slug}-zwrt-{args.build_num}.zip"
zip_path = output_dir / zip_name

with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
    for art in artifacts:
        zf.write(art, arcname=art.name)
    zf.write(sha_file, arcname="SHA256SUMS")
    zf.write(readme, arcname="README.txt")

sha_file.unlink()
readme.unlink()

print(f"pack-firmware: {zip_path} ({zip_path.stat().st_size / 1024 / 1024:.2f} MiB)")