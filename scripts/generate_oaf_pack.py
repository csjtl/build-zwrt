#!/usr/bin/env python3
# ============================================================
# 生成 OAF 规则包（纯本地编译，不涉及网络）
#
# 前置条件（由 workflow 或用户本地准备）：
#   1. <zwrt-dir> 存在 ZWRT 源码，至少包含：
#        - package/zte/sqm-npu-policy/scripts/compile-oaf-db.py
#        - package/zte/luci-app-zte-sqm/tools/gen-app-icons.py
#   2. configs/oaf/ 存在 signatures.src（或 feature*.bin 备用）
#   3. configs/oaf/app_icons/ 存在本地图标库（可选，缺省则网络抓取）
#   4. configs/oaf/icon-overrides.json 存在纠错表（可选）
#
# 流程：
#   1. 加载 configs/oaf/ 下的源文件
#   2. 编译 ZOAF v2 oaf.db
#   3. 预加载本地图标到 icons/raw/<app_id>.png
#   4. 用 gen-app-icons.py 补齐剩余图标
#   5. 编译 ZOAF v3 oaf.db（含图标）
#   6. 生成 custom_oaf.cfg
#
# 用法（单行）：
#   python3 scripts/generate_oaf_pack.py --zwrt-dir zwrt --out-dir oaf-out
#   python3 scripts/generate_oaf_pack.py --zwrt-dir zwrt --out-dir oaf-out --offline-icons
#   python3 scripts/generate_oaf_pack.py --zwrt-dir zwrt --out-dir oaf-out --source f7005
#   python3 scripts/generate_oaf_pack.py --help
# ============================================================

from __future__ import annotations

import argparse
import io
import json
import re
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

# ============================================================
# 网络备用源（仅在本地文件全部缺失时使用）
# ============================================================
F7005_URL = (
    "https://raw.githubusercontent.com/ycl2006/F7005MV3-ZWRT-Build/main/custom_oaf.cfg"
)
OAF_CFG_URL = (
    "https://raw.githubusercontent.com/hdingmin/oaf-cfg/main/feature.cfg"
)

# ============================================================
# 路径基准：从脚本自身位置找仓库根
# ============================================================
SCRIPT_DIR = Path(__file__).resolve().parent


def find_repo_root(start: Path) -> Path:
    for p in (start, *start.parents):
        if (p / "configs").is_dir():
            return p
    return start.parent


REPO_ROOT = find_repo_root(SCRIPT_DIR)


def resolve_path(p: Path | None, base: Path) -> Path | None:
    if p is None:
        return None
    return p if p.is_absolute() else (base / p)


def log(msg: str) -> None:
    print(f"[oaf-pack] {msg}", file=sys.stderr, flush=True)


def normalize(name: str) -> str:
    name = name.strip()
    for sep in ("·", "/", "|"):
        if sep in name:
            return name.split(sep)[-1].strip()
    return name


def clean_host(raw: str) -> str | None:
    h = raw.lower().strip()
    h = re.sub(r"^https?://", "", h)
    h = h.split("/")[0].split(":")[0]
    h = h.strip(".")
    if h.startswith("*."):
        h = h[2:]
    if not h or "." not in h:
        return None
    if all(c.isdigit() or c == "." for c in h):
        return None
    if not re.fullmatch(r"[a-z0-9._-]+", h):
        return None
    if sum(1 for c in h if c.isalnum()) < 2:
        return None
    return h


def fetch_text(url: str, timeout: int = 30) -> str | None:
    for attempt in range(2):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "ZWRT-oaf-pack/1.0"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as e:
            log(f"fetch {url} attempt {attempt + 1}: {e}")
    return None


def parse_feature_blob(raw_bytes: bytes, hint_name: str = "") -> str | None:
    try:
        with tarfile.open(fileobj=io.BytesIO(raw_bytes), mode="r:gz") as tf:
            for member in tf.getmembers():
                if member.isfile() and member.name.endswith(
                    ("feature.cfg", "signatures.src", ".cfg", ".src")
                ):
                    f = tf.extractfile(member)
                    if f:
                        log(f"extracted {member.name} from tar.gz")
                        return f.read().decode("utf-8", "replace")
    except Exception:
        pass
    try:
        with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
            for nm in zf.namelist():
                if nm.endswith(("feature.cfg", "signatures.src", ".cfg", ".src")):
                    log(f"extracted {nm} from zip")
                    return zf.read(nm).decode("utf-8", "replace")
    except Exception:
        pass
    try:
        txt = raw_bytes.decode("utf-8")
        if ":[" in txt or txt.lstrip().startswith(("domain ", "sig ", "#class")):
            log("treat as plain text")
            return txt
    except UnicodeDecodeError:
        pass
    log(f"unrecognized blob: {hint_name}")
    return None


def looks_like_oaf_text(txt: str) -> bool:
    if not txt:
        return False
    for line in txt.splitlines()[:300]:
        s = line.strip()
        if not s or s.startswith(("#", "//")):
            continue
        if ":[" in s:
            return True
        if s.startswith(("domain ", "sig ", "#class ")):
            return True
    return False


def load_source_text(args, repo_root: Path) -> tuple[str | None, str]:
    """
    加载 OAF 规则源文件。
    优先 configs/oaf/ 下的本地文件；全部缺失时（--source auto）回退到网络。
    """
    candidates = [repo_root / "configs" / "oaf", repo_root / "configs"]
    search_dir = None
    for d in candidates:
        if d.is_dir() and any(d.iterdir()):
            search_dir = d
            break

    if search_dir is not None:
        log(f"搜索目录: {search_dir}")
        for pat in ("signatures.src", "feature*.cfg", "feature*.txt", "*.src"):
            for f in sorted(search_dir.glob(pat)):
                log(f"try text: {f.name}")
                try:
                    txt = f.read_text(encoding="utf-8", errors="replace")
                    if looks_like_oaf_text(txt):
                        return txt, f"local:{f.relative_to(repo_root)}"
                except Exception as e:
                    log(f"  read failed: {e}")
        for pat in ("feature*.bin", "*.bin"):
            for f in sorted(search_dir.glob(pat)):
                log(f"try bin: {f.name}")
                raw = f.read_bytes()
                txt = parse_feature_blob(raw, f.name)
                if txt and looks_like_oaf_text(txt):
                    return txt, f"local:{f.relative_to(repo_root)}"

    if args.source in ("f7005", "auto"):
        txt = fetch_text(F7005_URL)
        if txt and looks_like_oaf_text(txt):
            return txt, f"url:{F7005_URL}"
    if args.source in ("oaf-cfg", "auto"):
        txt = fetch_text(OAF_CFG_URL)
        if txt and looks_like_oaf_text(txt):
            return txt, f"url:{OAF_CFG_URL}"

    return None, "none"


def locate_overrides(repo_root: Path) -> Path | None:
    for cand in (
        repo_root / "configs" / "oaf" / "icon-overrides.json",
        repo_root / "configs" / "icon-overrides.json",
    ):
        if not cand.is_file():
            continue
        try:
            raw = cand.read_text(encoding="utf-8").strip()
        except Exception:
            continue
        if not raw or raw in ("{}", "{ }"):
            continue
        try:
            data = json.loads(raw)
            if isinstance(data, dict) and data:
                log(f"使用图标覆盖表: {cand.relative_to(repo_root)} ({len(data)} 条)")
                return cand
        except Exception:
            continue
    return None


def parse_oaf_db_apps(db_path: Path) -> dict[int, str]:
    """解析 oaf.db 的 kind=3 记录，返回 app_id → name 映射。"""
    data = db_path.read_bytes()
    if len(data) < 28 or data[:4] != b"ZOAF":
        log(f"无效的 oaf.db: {db_path}")
        return {}
    payload = data[28:]
    apps: dict[int, str] = {}
    off = 0
    while off < len(payload):
        kind = payload[off]
        if kind == 3:
            if off + 5 > len(payload):
                break
            aid = int.from_bytes(payload[off + 2 : off + 4], "little")
            llen = payload[off + 4]
            if off + 5 + llen > len(payload):
                break
            name = payload[off + 5 : off + 5 + llen].decode("utf-8", "replace")
            apps[aid] = name
            off += 5 + llen
        elif kind == 1:
            if off + 6 > len(payload):
                break
            slen = payload[off + 5]
            off += 6 + slen
        elif kind == 2:
            if off + 18 > len(payload):
                break
            nl, dl, rl, hl = payload[off + 14 : off + 18]
            off += 18 + nl + dl + rl + hl
        else:
            break
    return apps


def preload_local_icons(
    local_dir: Path,
    db_path: Path,
    icons_raw_dir: Path,
) -> int:
    """将 configs/oaf/app_icons/ 下的图标复制为 icons/raw/<app_id>.png。"""
    if not local_dir.is_dir():
        log(f"本地图标目录不存在: {local_dir}")
        return 0
    apps = parse_oaf_db_apps(db_path)
    if not apps:
        log("无法从 oaf.db 解析应用映射")
        return 0
    icons_raw_dir.mkdir(parents=True, exist_ok=True)

    name_to_id: dict[str, int] = {}
    for aid, name in apps.items():
        key = normalize(name).lower()
        name_to_id[key] = aid

    copied = 0
    for f in sorted(local_dir.glob("*")):
        if f.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp"):
            continue
        stem = f.stem
        key = normalize(stem).lower()
        aid = name_to_id.get(key)
        if aid is None:
            for name_key, id_val in name_to_id.items():
                if key in name_key or name_key in key:
                    aid = id_val
                    break
        if aid is not None:
            dest = icons_raw_dir / f"{aid}.png"
            if f.suffix.lower() == ".png":
                shutil.copy2(f, dest)
            else:
                try:
                    from PIL import Image
                    im = Image.open(f)
                    im.save(dest, "PNG")
                except Exception:
                    continue
            copied += 1
    log(f"从 {local_dir} 预加载了 {copied} 个图标")
    return copied


def write_custom_oaf_cfg(source_text: str, out_path: Path) -> int:
    header = [
        "# ZTE NPU-SQM v5 自定义 OAF 规则库（自动生成）",
        "# 来源：configs/oaf/signatures.src",
        "# 优先级高于 /etc/sqm-npu/oaf.db，两者不要同时使用",
        "# 可导入 LuCI 规则中心，或放到 /etc/sqm-npu/custom_oaf.cfg 热加载",
        "",
    ]
    lines = source_text.splitlines()
    out_path.write_text("\n".join(header + lines) + "\n", encoding="utf-8")
    rule_count = sum(
        1 for l in lines if l.strip() and not l.strip().startswith(("#", "//"))
    )
    log(f"wrote custom_oaf.cfg ({rule_count} rules) → {out_path}")
    return rule_count


def run(cmd: list[str]) -> None:
    log("$ " + " ".join(cmd))
    r = subprocess.run(cmd)
    if r.returncode != 0:
        raise SystemExit(f"command failed ({r.returncode}): {' '.join(cmd)}")


def main() -> int:
    ap = argparse.ArgumentParser(
        description="生成 OAF 规则包（纯本地编译，不涉及网络资源获取）"
    )
    ap.add_argument(
        "--zwrt-dir", type=Path, required=True,
        help="ZWRT 源码目录（必须已包含 compile-oaf-db.py 与 gen-app-icons.py）",
    )
    ap.add_argument(
        "--out-dir", type=Path, default=Path("./oaf-out"),
        help="输出目录（默认 ./oaf-out）",
    )
    ap.add_argument(
        "--source", choices=["auto", "f7005", "oaf-cfg"], default="auto",
        help="本地找不到签名源时的网络回退源（默认 auto）",
    )
    ap.add_argument("--tile", type=int, default=16, help="图标瓦片边长")
    ap.add_argument("--cols", type=int, default=24, help="雪碧图列数")
    ap.add_argument("--timeout", type=int, default=8, help="favicon 抓取超时秒数")
    ap.add_argument("--workers", type=int, default=16, help="并发抓取线程数")
    ap.add_argument(
        "--offline-icons", action="store_true",
        help="禁用 gen-app-icons.py 的联网抓取，只用 icons/raw/ 已有图标",
    )
    ap.add_argument(
        "--local-icons-dir", type=Path,
        default=None,
        help="本地图标库目录（默认 configs/oaf/app_icons）",
    )
    args = ap.parse_args()

    zwrt = resolve_path(args.zwrt_dir, REPO_ROOT)
    out = resolve_path(args.out_dir, REPO_ROOT)
    out.mkdir(parents=True, exist_ok=True)

    # ---------- 检查 ZWRT 脚本 ----------
    compile_script = zwrt / "package/zte/sqm-npu-policy/scripts/compile-oaf-db.py"
    icon_script = zwrt / "package/zte/luci-app-zte-sqm/tools/gen-app-icons.py"

    missing = []
    if not compile_script.is_file():
        missing.append(str(compile_script))
    if not icon_script.is_file():
        missing.append(str(icon_script))

    if missing:
        log("缺少 ZWRT 编译脚本：")
        for m in missing:
            log(f"  - {m}")
        raise SystemExit(
            f"\n请先在本地克隆 ZWRT 源码（或由 workflow 处理）：\n"
            f"  git clone --depth 1 -b master https://github.com/fxfall/ZWRT.git {args.zwrt_dir}\n"
        )

    log(f"ZWRT 脚本就绪：")
    log(f"  compile-oaf-db.py: {compile_script}")
    log(f"  gen-app-icons.py : {icon_script}")

    # ---------- 1. 加载源文件 ----------
    source_text, src_label = load_source_text(args, REPO_ROOT)
    if not source_text:
        raise SystemExit(
            "未找到 OAF 源文件。请把 signatures.src 或 feature3.0_cn_*.bin "
            "放到 configs/oaf/ 目录。"
        )
    log(f"source: {src_label}")

    # ---------- 2. 保存为 signatures.src ----------
    rules_src = out / "signatures.src"
    rules_src.write_text(source_text, encoding="utf-8")
    log(f"wrote {rules_src} ({len(source_text)} bytes)")

    # ---------- 3. 编译 ZOAF v2 ----------
    oaf_v2 = out / "oaf.db"
    run([sys.executable, str(compile_script), "-i", str(rules_src), "-o", str(oaf_v2)])

    # ---------- 4. 预加载本地图标 ----------
    icons_dir = out / "icons"
    icons_raw_dir = icons_dir / "raw"
    local_icons_dir = resolve_path(args.local_icons_dir, REPO_ROOT) if args.local_icons_dir \
        else (REPO_ROOT / "configs" / "oaf" / "app_icons")

    if local_icons_dir and local_icons_dir.is_dir() and any(local_icons_dir.iterdir()):
        preload_local_icons(local_icons_dir, oaf_v2, icons_raw_dir)
    else:
        log(f"本地图标目录不存在或为空: {local_icons_dir}")

    # ---------- 5. 生成图标包 ----------
    icon_cmd = [
        sys.executable,
        str(icon_script),
        "--db", str(oaf_v2),
        "--out", str(icons_dir),
        "--tile", str(args.tile),
        "--cols", str(args.cols),
        "--timeout", str(args.timeout),
        "--workers", str(args.workers),
    ]
    if args.offline_icons:
        icon_cmd.append("--offline")
    overrides = locate_overrides(REPO_ROOT)
    if overrides is not None:
        icon_cmd += ["--overrides", str(overrides)]
    run(icon_cmd)

    # ---------- 6. 编译 ZOAF v3 ----------
    oaf_v3 = out / "oaf-v3.db"
    run(
        [
            sys.executable,
            str(compile_script),
            "-i", str(rules_src),
            "-o", str(oaf_v3),
            "--icons-dir", str(icons_dir),
        ]
    )
    if oaf_v3.exists():
        oaf_v3.replace(out / "oaf.db")

    # ---------- 7. 生成 custom_oaf.cfg ----------
    write_custom_oaf_cfg(source_text, out / "custom_oaf.cfg")

    log("=" * 50)
    log(f"source     : {src_label}")
    log(f"oaf.db v3  : {out / 'oaf.db'}")
    log(f"custom_cfg : {out / 'custom_oaf.cfg'}")
    log("done.")
    return 0


if __name__ == "__main__":
    sys.exit(main())