#!/usr/bin/env python3
"""
自动生成 OAF 规则包：
  - rules.src（供 compile-oaf-db.py 编译）
  - oaf.db v2（中间产物）
  - icons/（sprite.webp + apps.json）
  - oaf.db v3（带图标）
  - custom_oaf.cfg（LuCI 可导入的文本规则）

规则源优先级（--source auto）：
  1. configs/feature3.0_cn_*.bin / feature*.cfg（本地预置，推荐）
  2. f7005 仓库 custom_oaf.cfg（网络备用）
  3. hdingmin/oaf-cfg（网络备用）

用法：
  python3 scripts/generate_oaf_pack.py --zwrt-dir zwrt --out-dir oaf-out
"""

from __future__ import annotations

import argparse
import io
import json
import re
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

F7005_URL = (
    "https://raw.githubusercontent.com/ycl2006/F7005MV3-ZWRT-Build/main/custom_oaf.cfg"
)
OAF_CFG_URL = (
    "https://raw.githubusercontent.com/hdingmin/oaf-cfg/main/feature.cfg"
)

DEFAULT_QUEUE = "@q4"
QUEUE_RULES: list[tuple[str, str]] = [
    ("游戏", "@game"), ("game", "@game"), ("电竞", "@game"),
    ("直播", "@q3"), ("live", "@q3"),
    ("影音", "@q4"), ("视频", "@q4"), ("video", "@q4"),
    ("音乐", "@q4"), ("music", "@q4"),
    ("社交", "@q2"), ("通讯", "@q2"), ("im", "@q2"), ("chat", "@q2"),
    ("网页", "@q3"), ("web", "@q3"), ("新闻", "@q3"),
    ("办公", "@q1"), ("office", "@q1"), ("会议", "@q1"), ("meeting", "@q1"),
    ("云盘", "@bulk"), ("cloud", "@bulk"), ("nas", "@bulk"),
    ("下载", "@bulk"), ("download", "@bulk"),
    ("代理", "@q3"), ("proxy", "@q3"), ("vpn", "@q3"),
    ("p2p", "@bt"), ("bt", "@bt"), ("雷区", "@bt"), ("torrent", "@bt"),
    ("系统", "@q0"), ("system", "@q0"), ("dns", "@q0"), ("ntp", "@q0"),
]


def log(msg: str) -> None:
    print(f"[oaf-pack] {msg}", file=sys.stderr, flush=True)


def fetch_text(url: str, timeout: int = 30) -> str | None:
    for attempt in range(2):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "ZWRT-oaf-pack/1.0"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as e:
            log(f"fetch {url} attempt {attempt + 1}: {e}")
    return None


def parse_oaf_feature_cfg(text: str) -> list[dict]:
    apps: list[dict] = []
    line_re = re.compile(
        r"^\s*(?:\[?(\d+)\]?\s+)?([^:\[\]]+?)\s*:\s*\[(.+)\](?:\s+(@?\S+))?\s*$"
    )
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith("//"):
            continue
        m = line_re.match(line)
        if not m:
            continue
        app_id = int(m.group(1)) if m.group(1) else None
        name = m.group(2).strip()
        specs_blob = m.group(3)
        target = m.group(4) or ""
        sub_specs = re.split(r"\]\s*,\s*\[", specs_blob)
        for spec in sub_specs:
            fields = (spec.split(";") + ["", "", "", "", "", ""])[:6]
            hosts = [h.strip().lower() for h in fields[3].split(",") if h.strip()]
            apps.append({
                "id": app_id,
                "name": name,
                "hosts": hosts,
                "proto": fields[0].strip().lower() or "any",
                "sport": fields[1].strip(),
                "dport": fields[2].strip(),
                "request": fields[4].strip(),
                "dict": fields[5].strip(),
                "target": target,
            })
    return apps


def parse_feature_blob(raw_bytes: bytes, hint_name: str = "") -> str | None:
    """尝试把 .bin/.zip/.tar.gz 里的 feature.cfg 提取成文本。"""
    # 尝试 tar.gz（含 .bin 伪装成 tar.gz）
    try:
        with tarfile.open(fileobj=io.BytesIO(raw_bytes), mode="r:gz") as tf:
            for member in tf.getmembers():
                if member.isfile() and member.name.endswith("feature.cfg"):
                    f = tf.extractfile(member)
                    if f is not None:
                        log(f"extracted {member.name} from tar.gz")
                        return f.read().decode("utf-8", "replace")
    except Exception:
        pass
    # 尝试 zip
    try:
        with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
            for nm in zf.namelist():
                if nm.endswith("feature.cfg"):
                    log(f"extracted {nm} from zip")
                    return zf.read(nm).decode("utf-8", "replace")
    except Exception:
        pass
    # 尝试当文本
    try:
        txt = raw_bytes.decode("utf-8")
        if ":[" in txt:
            log("treat as plain text")
            return txt
    except UnicodeDecodeError:
        pass
    log(f"unrecognized blob format: {hint_name}")
    return None


def load_source_text(args, repo_root: Path) -> tuple[str | None, str]:
    """返回 (text, source_label)。"""
    configs = repo_root / "configs"
    if configs.is_dir():
        for pat in ("feature3.0_cn_*.bin", "feature*.bin", "feature*.cfg", "feature*.txt"):
            for f in sorted(configs.glob(pat)):
                log(f"try local: {f}")
                raw = f.read_bytes()
                txt = parse_feature_blob(raw, f.name)
                if txt:
                    return txt, f"local:{f.name}"
    if args.source in ("f7005", "auto"):
        txt = fetch_text(F7005_URL)
        if txt:
            log(f"fetched {F7005_URL}")
            return txt, f"url:{F7005_URL}"
    if args.source in ("oaf-cfg", "auto"):
        txt = fetch_text(OAF_CFG_URL)
        if txt:
            log(f"fetched {OAF_CFG_URL}")
            return txt, f"url:{OAF_CFG_URL}"
    return None, "none"


def infer_queue(app_name: str, target: str = "") -> str:
    if target and target.startswith("@"):
        return target
    name_l = app_name.lower()
    for kw, q in QUEUE_RULES:
        if kw in name_l:
            return q
    return DEFAULT_QUEUE


def clean_host(raw: str) -> str | None:
    h = raw.strip().lower()
    h = re.sub(r"^https?://", "", h)
    h = h.split("/")[0]
    h = h.split(":")[0]
    h = h.strip(".")
    if not h:
        return None
    if re.fullmatch(r"\d+\.\d+\.\d+\.\d+", h):
        return None
    body = h[2:] if h.startswith("*.") else h
    if "." not in body or len(body) < 3:
        return None
    if not re.fullmatch(r"[a-z0-9._-]+", body):
        return None
    if sum(1 for c in body if c not in ".*") < 2:
        return None
    return h


def build_rules_src(apps: list[dict], out_path: Path) -> int:
    lines: list[str] = []
    seen: set[tuple[str, str]] = set()
    count = 0
    for app in apps:
        name = app["name"].strip() or "未知应用"
        target = infer_queue(name, app["target"])
        for raw_host in app["hosts"]:
            h = clean_host(raw_host)
            if not h:
                continue
            key = (h, target)
            if key in seen:
                continue
            seen.add(key)
            lines.append(f"domain {h} {target} {name}")
            count += 1
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    log(f"wrote {count} domain rules → {out_path}")
    return count


def write_custom_oaf_cfg(apps: list[dict], out_path: Path) -> int:
    lines = [
        "# ZTE NPU-SQM v5 自定义 OAF 规则库（自动生成）",
        "# 可直接导入 LuCI 规则中心，或在 /etc/sqm-npu/custom_oaf.cfg 热加载",
        "",
    ]
    next_id = 50001
    by_queue: dict[str, list[dict]] = {}
    for app in apps:
        q = infer_queue(app["name"], app["target"])
        by_queue.setdefault(q, []).append(app)

    queue_to_class = {
        "@game": "游戏对战",
        "@q0": "实时通话",
        "@q1": "办公协作",
        "@q2": "社交通讯",
        "@q3": "直播互动",
        "@q4": "影音流媒",
        "@q5": "音乐服务",
        "@bulk": "高速下载",
        "@bt": "P2P雷区",
    }

    for q, q_apps in by_queue.items():
        cls = queue_to_class.get(q, "其他")
        lines.append(f"#class {cls} {q}")
        seen_names: set[str] = set()
        for app in q_apps:
            name = app["name"].strip() or "未知应用"
            if name in seen_names:
                continue
            seen_names.add(name)

            hosts = [clean_host(h) for h in app["hosts"]]
            hosts = [h for h in hosts if h]

            if hosts:
                host_field = ",".join(hosts[:3])
                proto = app["proto"] or "tcp"
                dport = app["dport"] or ""
                req = app["request"] or ""
                dict_s = app["dict"] or ""
                lines.append(f"{next_id} {name}:[{proto};;{dport};{host_field};{req};{dict_s}] {q}")
                next_id += 1
            elif app["dport"]:
                proto = app["proto"] or "tcp"
                lines.append(f"{next_id} {name}:[{proto};;{app['dport']};;;] {q}")
                next_id += 1
        lines.append("")

    out_path.write_text("\n".join(lines), encoding="utf-8")
    n = next_id - 50001
    log(f"wrote custom_oaf.cfg ({n} entries) → {out_path}")
    return n


def run(cmd: list[str]) -> None:
    log("$ " + " ".join(cmd))
    r = subprocess.run(cmd)
    if r.returncode != 0:
        raise SystemExit(f"command failed ({r.returncode}): {' '.join(cmd)}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--zwrt-dir", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, default=Path("./oaf-out"))
    ap.add_argument("--source", choices=["auto", "f7005", "oaf-cfg"], default="auto")
    ap.add_argument("--tile", type=int, default=16)
    ap.add_argument("--cols", type=int, default=24)
    ap.add_argument("--timeout", type=int, default=8)
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--offline-icons", action="store_true")
    args = ap.parse_args()

    zwrt = args.zwrt_dir.resolve()
    out = args.out_dir.resolve()
    out.mkdir(parents=True, exist_ok=True)
    repo_root = Path.cwd()

    compile_script = zwrt / "package/zte/sqm-npu-policy/scripts/compile-oaf-db.py"
    icon_script = zwrt / "package/zte/luci-app-zte-sqm/tools/gen-app-icons.py"
    for p in (compile_script, icon_script):
        if not p.is_file():
            raise SystemExit(f"missing script: {p}")

    # ---------- 1. 拉取规则源 ----------
    text, src_label = load_source_text(args, repo_root)
    if not text:
        raise SystemExit(
            "未找到任何 OAF 规则源。请将 feature3.0_cn_*.bin 放到 configs/，或检查网络。"
        )
    apps = parse_oaf_feature_cfg(text)
    log(f"source={src_label}, apps={len(apps)}")
    if not apps:
        raise SystemExit("解析出的应用数为 0，无法继续")

    # ---------- 2. 生成 rules.src ----------
    rules_src = out / "rules.src"
    n = build_rules_src(apps, rules_src)
    if n == 0:
        raise SystemExit("rules.src 为空")

    # ---------- 3. 编译 ZOAF v2 ----------
    oaf_v2 = out / "oaf.db"
    run([sys.executable, str(compile_script), "-i", str(rules_src), "-o", str(oaf_v2)])

    # ---------- 4. 生成图标包 ----------
    icons_dir = out / "icons"
    icon_cmd = [
        sys.executable, str(icon_script),
        "--db", str(oaf_v2),
        "--out", str(icons_dir),
        "--tile", str(args.tile),
        "--cols", str(args.cols),
        "--timeout", str(args.timeout),
        "--workers", str(args.workers),
    ]
    if args.offline_icons:
        icon_cmd.append("--offline")
    overrides = repo_root / "configs/icon-overrides.json"
    if overrides.is_file() and overrides.stat().st_size > 3:
        icon_cmd += ["--overrides", str(overrides)]
    run(icon_cmd)

    # ---------- 5. 编译 ZOAF v3 ----------
    oaf_v3 = out / "oaf-v3.db"
    run([
        sys.executable, str(compile_script),
        "-i", str(rules_src),
        "-o", str(oaf_v3),
        "--icons-dir", str(icons_dir),
    ])
    # 用 v3 覆盖默认输出名
    if oaf_v3.exists():
        oaf_v3.replace(out / "oaf.db")

    # ---------- 6. 生成 custom_oaf.cfg ----------
    write_custom_oaf_cfg(apps, out / "custom_oaf.cfg")

    log("=" * 50)
    log(f"source     : {src_label}")
    log(f"rules.src  : {rules_src}")
    log(f"oaf.db v3  : {out / 'oaf.db'}")
    log(f"icons      : {icons_dir}")
    log(f"custom_oaf : {out / 'custom_oaf.cfg'}")
    log("done.")
    return 0


if __name__ == "__main__":
    sys.exit(main())