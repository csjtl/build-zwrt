#!/usr/bin/env python3
"""
从 OpenWrt 构建产物目录挑选属于某个 slug 的文件，生成单一 zip 整合包。

zip 内部结构：
    <firmware files>   # sysupgrade.bin / initramfs.itb / 等
    SHA256SUMS
    README.txt

用法：
    pack-firmware.py --slug SLUG --bin-dir DIR --build-num N \
                     --output-dir release --zwrt-sha SHA --device-name "NAME"
"""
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
# 匹配 "[-_]<slug>[-_.]" 形式的文件名（避免 zte_g7615 误匹配 zte_g7615v2）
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
    print(f"ERROR: 未在 {bin_dir} 中找到 {slug} 的产物", file=sys.stderr)
    print("目录内容示例:", file=sys.stderr)
    for f in sorted(bin_dir.iterdir())[:20]:
        print(f"  {f.name}", file=sys.stderr)
    sys.exit(1)

print(f"pack-firmware: {slug} → {len(artifacts)} 个产物")
for a in artifacts:
    print(f"  + {a.name}")

# 生成 SHA256SUMS
sha_lines = []
for art in artifacts:
    digest = hashlib.sha256(art.read_bytes()).hexdigest()
    sha_lines.append(f"{digest}  {art.name}")

sha_file = output_dir / "SHA256SUMS"
sha_file.write_text("\n".join(sha_lines) + "\n")

# README
readme = output_dir / "README.txt"
readme.write_text(
    f"Device: {args.device_name or slug}\n"
    f"Slug:   {slug}\n"
    f"ZWRT:   {args.zwrt_sha}\n"
    f"Build:  #{args.build_num}\n"
    f"\n"
    f"Files:\n"
    + "".join(f"  - {a.name}\n" for a in artifacts)
)

# 打包 zip
zip_name = f"{slug}-zwrt-{args.build_num}.zip"
zip_path = output_dir / zip_name

with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
    for art in artifacts:
        zf.write(art, arcname=art.name)
    zf.write(sha_file, arcname="SHA256SUMS")
    zf.write(readme, arcname="README.txt")

# 清理临时文件
sha_file.unlink()
readme.unlink()

print(f"pack-firmware: 已生成 {zip_path} ({zip_path.stat().st_size / 1024 / 1024:.2f} MiB)")