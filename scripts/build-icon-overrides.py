#!/usr/bin/env python3
# ============================================================
# 离线生成 icon-overrides.json 初版
#
# 作用：
#   读取 configs/oaf/signatures.src，提取应用名，用内置品牌表
#   匹配"应用名 → 官方域名"，输出初版 icon-overrides.json。
#   与 gen-app-icons.py 的 load_overrides() 完全兼容（格式 {key: domain}）。
#
# 路径基准（重要）：
#   本脚本不依赖运行时 cwd。仓库根由脚本自身位置向上查找
#   包含 configs/ 的目录得到，因此从任何目录运行都能正确定位文件：
#     - 默认值（--src / --output / --extra）都基于仓库根
#     - 传入相对路径时，按仓库根解析
#     - 传入绝对路径时，原样使用
#
# 常用命令（单行，任何目录下都能运行）：
#
#   1) 用默认值生成初版覆盖表（最简）
#      python3 scripts/build-icon-overrides.py
#
#   2) 显式指定输出路径
#      python3 scripts/build-icon-overrides.py --output configs/oaf/icon-overrides.json
#
#   3) dry-run：只看统计和命中清单，不写文件
#      python3 scripts/build-icon-overrides.py --dry-run
#
#   4) 合并外部补充映射（extra 中 key 优先覆盖内置表）
#      python3 scripts/build-icon-overrides.py --extra configs/oaf/brand-extra.json
#
#   5) 自定义未匹配清单输出路径
#      python3 scripts/build-icon-overrides.py --unmatched-out configs/oaf/unmatched.txt
#
#   6) 查看帮助
#      python3 scripts/build-icon-overrides.py --help
#
# 流程建议：
#   ① 首次跑命令 1 生成初版
#   ② 打开 configs/oaf/icon-overrides-unmatched.txt 查看两类信息：
#        - "未匹配 key"    : 内置表里有但 signatures.src 中不存在的品牌
#        - "未覆盖的应用"  : signatures.src 里有但内置表未覆盖的应用
#   ③ 对图标抓取效果差的应用，往 configs/oaf/brand-extra.json 里补充
#   ④ 再次跑命令 4 合并输出，然后提交 icon-overrides.json
# ============================================================

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# ============================================================
# 路径基准：从脚本自身位置出发找到仓库根
# ============================================================
SCRIPT_DIR = Path(__file__).resolve().parent


def find_repo_root(start: Path) -> Path:
    """从 start 向上查找包含 configs/ 目录的父目录作为仓库根。"""
    for p in (start, *start.parents):
        if (p / "configs").is_dir():
            return p
    # 兜底：假设脚本在 scripts/ 下，仓库根为其父目录
    return start.parent


REPO_ROOT = find_repo_root(SCRIPT_DIR)


def resolve_path(p: Path | None, base: Path) -> Path | None:
    """相对路径基于 base 解析；绝对路径原样使用；None 保持 None。"""
    if p is None:
        return None
    return p if p.is_absolute() else (base / p)


# 默认路径（基于仓库根）
DEFAULT_SRC = REPO_ROOT / "configs" / "oaf" / "signatures.src"
DEFAULT_OUTPUT = REPO_ROOT / "configs" / "oaf" / "icon-overrides.json"
DEFAULT_EXTRA = REPO_ROOT / "configs" / "oaf" / "brand-extra.json"

# ============================================================
# 内置品牌映射表：应用名片段 → 官方域名
# 只列那些"域名容易搞错"或"favicon 抓取效果差"的品牌；
# 其它应用由 gen-app-icons.py 自动抓取即可。
# ============================================================
BUILTIN: dict[str, str] = {
    # --- 社交通讯 ---
    "微信": "weixin.qq.com",
    "企业微信": "work.weixin.qq.com",
    "QQ": "qq.com",
    "TIM": "tim.qq.com",
    "钉钉": "dingtalk.com",
    "飞书": "feishu.cn",
    "Telegram": "telegram.org",
    "WhatsApp": "whatsapp.com",
    "Discord": "discord.com",
    "Slack": "slack.com",
    "LINE": "line.me",
    "微博": "weibo.com",
    "知乎": "zhihu.com",
    "小红书": "xiaohongshu.com",
    "抖音": "douyin.com",
    "TikTok": "tiktok.com",
    "快手": "kuaishou.com",
    # --- 影音流媒 ---
    "哔哩哔哩": "bilibili.com",
    "B站": "bilibili.com",
    "爱奇艺": "iqiyi.com",
    "优酷": "youku.com",
    "腾讯视频": "v.qq.com",
    "芒果TV": "mgtv.com",
    "搜狐视频": "tv.sohu.com",
    "YouTube": "youtube.com",
    "Netflix": "netflix.com",
    "Disney+": "disneyplus.com",
    "HBO": "hbo.com",
    "Amazon Prime Video": "primevideo.com",
    # --- 音乐 ---
    "QQ音乐": "y.qq.com",
    "网易云音乐": "music.163.com",
    "酷狗音乐": "kugou.com",
    "酷我音乐": "kuwo.cn",
    "咪咕音乐": "music.migu.cn",
    "Spotify": "spotify.com",
    "Apple Music": "music.apple.com",
    "YouTube Music": "music.youtube.com",
    # --- 直播 ---
    "虎牙": "huya.com",
    "斗鱼": "douyu.com",
    "Twitch": "twitch.tv",
    # --- 游戏 ---
    "Steam": "steampowered.com",
    "Epic Games": "epicgames.com",
    "Epic": "epicgames.com",
    "英雄联盟": "leagueoflegends.com",
    "LOL": "leagueoflegends.com",
    "王者荣耀": "pvp.qq.com",
    "和平精英": "gp.qq.com",
    "原神": "mihoyo.com",
    "崩坏": "mihoyo.com",
    "米哈游": "mihoyo.com",
    "Riot Games": "riotgames.com",
    "Blizzard": "blizzard.com",
    "暴雪": "blizzard.com",
    "战网": "battle.net",
    "Battle.net": "battle.net",
    "我的世界": "minecraft.net",
    "DOTA2": "dota2.com",
    "CS2": "counter-strike.net",
    "CSGO": "counter-strike.net",
    "守望先锋": "overwatch.blizzard.com",
    "魔兽世界": "worldofwarcraft.com",
    "炉石传说": "playhearthstone.com",
    "PUBG": "pubg.com",
    "无畏契约": "playvalorant.com",
    "Valorant": "playvalorant.com",
    # --- 办公协作 ---
    "腾讯会议": "tencentmeeting.com",
    "Zoom": "zoom.us",
    "GitHub": "github.com",
    "GitLab": "gitlab.com",
    "Notion": "notion.so",
    "Office": "office.com",
    # --- 云盘 / 同步 ---
    "百度网盘": "pan.baidu.com",
    "阿里云盘": "aliyundrive.com",
    "阿里云盘 Lite": "alipan.com",
    "OneDrive": "onedrive.live.com",
    "Dropbox": "dropbox.com",
    "Google Drive": "drive.google.com",
    "iCloud": "icloud.com",
    # --- 下载 / CDN ---
    "jsDelivr": "jsdelivr.net",
    "Cloudflare": "cloudflare.com",
    "CloudFront": "cloudfront.net",
    # --- 代理 / 隧道 ---
    "V2Ray": "v2fly.org",
    "Sing-Box": "sing-box.sagernet.org",
    # --- 系统 / DoH ---
    "NTP": "ntp.org",
    "DoH": "dns.google",
    # --- 搜索 / 门户 ---
    "百度": "baidu.com",
    "Google": "google.com",
    "谷歌": "google.com",
    "必应": "bing.com",
    "Bing": "bing.com",
    "搜狗": "sogou.com",
    "360搜索": "so.com",
    # --- 电商 / 生活 ---
    "淘宝": "taobao.com",
    "天猫": "tmall.com",
    "京东": "jd.com",
    "拼多多": "pinduoduo.com",
    "苏宁": "suning.com",
    "唯品会": "vip.com",
    "美团": "meituan.com",
    "饿了么": "ele.me",
    "大众点评": "dianping.com",
    "滴滴": "didiglobal.com",
    "高德地图": "amap.com",
    "百度地图": "map.baidu.com",
    "支付宝": "alipay.com",
    "云闪付": "95516.com",
    # --- 银行 ---
    "招商银行": "cmbchina.com",
    "工商银行": "icbc.com.cn",
    "建设银行": "ccb.com",
    "农业银行": "abchina.com",
    "中国银行": "boc.cn",
    # --- 云服务 ---
    "阿里云": "aliyun.com",
    "腾讯云": "cloud.tencent.com",
    "华为云": "huaweicloud.com",
    "AWS": "aws.amazon.com",
    "Azure": "azure.microsoft.com",
    "Google Cloud": "cloud.google.com",
    # --- 邮件 / 资讯 ---
    "网易邮箱": "mail.163.com",
    "网易新闻": "news.163.com",
    "新浪新闻": "news.sina.com.cn",
}


def log(msg: str) -> None:
    print(f"[icon-overrides] {msg}", file=sys.stderr, flush=True)


def extract_app_names(text: str) -> set[str]:
    """
    从 signatures.src 中提取所有应用名。

    支持三种语法：
      1. [id] 名:[proto;sport;dport;host;req;dict] [@target]
      2. domain <host> <target> [分类·]name
      3. sig <name> <proto> <sport> <dport> <dict> <target> [req] [host]
    """
    names: set[str] = set()

    oaf_re = re.compile(
        r"^(?:\[?(\d+)\]?\s+)?([^:\[\]]+?)\s*:\s*\[.+\](?:\s+@?\S+)?$"
    )

    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith(("#", "//")):
            continue

        m = oaf_re.match(s)
        if m:
            name = m.group(2).strip()
            if name:
                names.add(name)
            continue

        parts = s.split()
        if not parts:
            continue

        if parts[0] == "domain":
            for i, p in enumerate(parts):
                if p.startswith("@"):
                    if i + 1 < len(parts):
                        label = " ".join(parts[i + 1:]).strip()
                        if label:
                            names.add(label)
                    break
            continue

        if parts[0] == "sig":
            if len(parts) >= 2:
                names.add(parts[1])
            continue

    return names


def normalize(name: str) -> str:
    name = name.strip()
    for sep in ("·", "/", "|"):
        if sep in name:
            return name.split(sep)[-1].strip()
    return name


def find_matches(key: str, app_names: set[str]) -> list[str]:
    key_l = key.lower()
    exact: list[str] = []
    contains: list[str] = []
    for nm in app_names:
        nm_l = nm.lower()
        short_l = normalize(nm).lower()
        if nm_l == key_l or short_l == key_l:
            exact.append(nm)
        elif key_l in nm_l:
            contains.append(nm)
    return exact or contains


def load_extra(path: Path | None) -> dict[str, str]:
    if path is None or not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        log(f"读取 --extra 失败: {e}")
        return {}
    if not isinstance(raw, dict):
        log("--extra 必须是 JSON 对象")
        return {}
    return {k: v for k, v in raw.items() if isinstance(k, str) and isinstance(v, str)}


def main() -> int:
    ap = argparse.ArgumentParser(
        description="从 signatures.src 生成 icon-overrides.json 初版"
    )
    ap.add_argument(
        "--src",
        type=Path,
        default=DEFAULT_SRC,
        help=f"signatures.src 路径（默认 {DEFAULT_SRC}）",
    )
    ap.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help=f"输出文件（默认 {DEFAULT_OUTPUT}）",
    )
    ap.add_argument(
        "--extra",
        type=Path,
        default=DEFAULT_EXTRA,
        help=f"额外品牌映射 JSON（默认 {DEFAULT_EXTRA}，存在时才使用）",
    )
    ap.add_argument(
        "--unmatched-out",
        type=Path,
        default=None,
        help="未匹配应用清单输出路径（默认同目录下 icon-overrides-unmatched.txt）",
    )
    ap.add_argument(
        "--dry-run", action="store_true", help="只打印统计，不写文件"
    )
    args = ap.parse_args()

    # ---------- 相对路径按仓库根解析 ----------
    src = resolve_path(args.src, REPO_ROOT)
    output = resolve_path(args.output, REPO_ROOT)
    extra_path = resolve_path(args.extra, REPO_ROOT)
    unmatched_out = resolve_path(args.unmatched_out, REPO_ROOT)

    log(f"REPO_ROOT  : {REPO_ROOT}")
    log(f"src        : {src}")
    log(f"output     : {output}")
    log(f"extra      : {extra_path}")

    if not src.is_file():
        raise SystemExit(f"源文件不存在: {src}")

    source_text = src.read_text(encoding="utf-8", errors="replace")
    app_names = extract_app_names(source_text)
    log(f"从 {src} 提取到 {len(app_names)} 个应用名")

    if not app_names:
        raise SystemExit(
            "未提取到任何应用名。请检查 signatures.src 格式（是否含 :[...] 或 domain/sig 行）"
        )

    extra = load_extra(extra_path)
    if extra:
        log(f"合并 --extra 补充映射 {len(extra)} 条")
    merged = dict(BUILTIN)
    merged.update(extra)

    matched: dict[str, str] = {}
    unmatched_keys: list[str] = []

    for key, domain in merged.items():
        hits = find_matches(key, app_names)
        if hits:
            matched[key] = domain
        else:
            unmatched_keys.append(key)

    matched_app_set: set[str] = set()
    for key in matched:
        matched_app_set.update(find_matches(key, app_names))
    uncovered_apps = sorted(app_names - matched_app_set)

    print(f"[icon-overrides] 应用总数         : {len(app_names)}")
    print(f"[icon-overrides] 内置品牌总数     : {len(merged)}")
    print(f"[icon-overrides] 成功匹配 key 数  : {len(matched)}")
    print(f"[icon-overrides] 未匹配 key 数    : {len(unmatched_keys)}")
    print(f"[icon-overrides] 已覆盖应用数     : {len(matched_app_set)}")
    print(f"[icon-overrides] 未覆盖应用数     : {len(uncovered_apps)}")

    if args.dry_run:
        print("\n=== 命中的 key → domain ===")
        for k in sorted(matched):
            print(f"  {k} → {matched[k]}")
        if uncovered_apps:
            print(f"\n=== 未覆盖的应用（前 50 个） ===")
            for nm in uncovered_apps[:50]:
                print(f"  {nm}")
        return 0

    ordered = {k: matched[k] for k in sorted(matched)}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(ordered, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"[icon-overrides] 已写入 {output} ({len(ordered)} 条)")

    unmatched_path = unmatched_out or (
        output.parent / "icon-overrides-unmatched.txt"
    )
    lines = [
        "# 未匹配的品牌 key（说明 signatures.src 中没有对应应用，可考虑从 BUILTIN 中删除）",
        "# 或（如果你想保留此 key 供未来应用使用，可以忽略）",
        "",
        "## 未匹配 key",
    ]
    lines += [f"  - {k}" for k in sorted(unmatched_keys)] or ["  （无）"]
    lines += ["", "## 未覆盖的应用（前 200 个）"]
    lines += [f"  - {nm}" for nm in uncovered_apps[:200]] or ["  （无）"]

    unmatched_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"[icon-overrides] 未匹配清单 → {unmatched_path}")

    if unmatched_keys:
        print(
            f"[icon-overrides] 提示：{len(unmatched_keys)} 个内置 key 未匹配任何应用；"
            f"说明 signatures.src 里的应用名和 BUILTIN 表有差异，可自行调整。"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())