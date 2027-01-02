#!/usr/bin/env python3
"""动态生成 Pages 站点（pages/index.html）。仓库中不存放 .html。"""
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

repo = os.environ["GITHUB_REPOSITORY"]
token = os.environ["GITHUB_TOKEN"]
zwrt_sha = os.environ.get("ZWRT_SHA", "")

api = f"https://api.github.com/repos/{repo}/releases"
req = urllib.request.Request(
    api,
    headers={
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
    },
)

try:
    with urllib.request.urlopen(req) as resp:
        releases = json.load(resp)
except Exception as e:
    print(f"gen-pages-site: fetch failed: {e}", file=sys.stderr)
    releases = []

firmware_re = re.compile(r"^(.+)-zwrt-(\d+)\.zip$")
oaf_re = re.compile(r"^oaf-bundle\.zip$")

items = []
for rel in releases:
    tag = rel.get("tag_name", "")
    assets = rel.get("assets", [])
    zips, oaf = [], None
    for a in assets:
        nm = a["name"]
        m = firmware_re.match(nm)
        if m:
            zips.append({
                "slug": m.group(1),
                "build": m.group(2),
                "url": a["browser_download_url"],
                "size": a.get("size", 0),
            })
        elif oaf_re.match(nm):
            oaf = {
                "url": a["browser_download_url"],
                "size": a.get("size", 0),
            }
    if zips or oaf:
        items.append({
            "tag": tag,
            "published_at": rel.get("published_at", ""),
            "zips": zips,
            "oaf": oaf,
        })

items.sort(key=lambda x: x["published_at"], reverse=True)

data = {"current_zwrt_sha": zwrt_sha, "releases": items}
data_json = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")

HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>ZWRT 固件中心</title>
  <style>
    :root { color-scheme: light dark; --fg:#1a1a1a; --bg:#fff; --muted:#666; --line:#e5e5e5; --accent:#2563eb; }
    @media (prefers-color-scheme: dark) {
      :root { --fg:#e8e8e8; --bg:#141414; --muted:#999; --line:#2a2a2a; --accent:#60a5fa; }
    }
    * { box-sizing: border-box; }
    body { max-width: 900px; margin: 0 auto; padding: 2rem 1.5rem 4rem;
      font-family: -apple-system, "Segoe UI", Roboto, sans-serif;
      color: var(--fg); background: var(--bg); line-height: 1.6; }
    h1 { font-size: 1.5rem; margin: 0 0 .25rem; }
    .sub { color: var(--muted); font-size: .9rem; margin-bottom: 2rem; }
    .card { border: 1px solid var(--line); border-radius: 10px;
      padding: 1rem 1.25rem; margin-bottom: 1.25rem; }
    .card h2 { font-size: 1rem; margin: 0 0 .75rem; font-weight: 600; }
    .sha { font-family: ui-monospace, monospace; font-size: .85rem; color: var(--muted); }
    .rel { border-top: 1px solid var(--line); padding: 1rem 0; }
    .rel:first-child { border-top: none; }
    .tag { font-weight: 600; font-family: ui-monospace, monospace; }
    .zips { margin: .5rem 0 0; padding: 0; list-style: none; display: flex; flex-wrap: wrap; gap: .5rem; }
    .zips a { display: inline-block; padding: .25rem .7rem; border-radius: 6px;
      border: 1px solid var(--line); text-decoration: none; color: var(--fg); font-size: .85rem; }
    .zips a:hover { border-color: var(--accent); color: var(--accent); }
    .empty { color: var(--muted); font-size: .9rem; padding: 1rem 0; }
    .dot { display: inline-block; width: .5rem; height: .5rem; border-radius: 50%;
      margin-right: .35rem; background: #22c55e; }
  </style>
</head>
<body>
<h1>ZWRT 固件中心</h1>
<p class="sub">GitHub Actions 自动构建 · 页面动态生成</p>

<div class="card">
  <h2>当前构建状态</h2>
  <div id="status"><span class="sha">加载中…</span></div>
</div>

<div class="card">
  <h2>固件下载</h2>
  <div id="releases"><div class="empty">正在加载…</div></div>
</div>

<script>
window.__ZWRT_DATA__ = __DATA_JSON__;
(function () {
  const data = window.__ZWRT_DATA__ || { current_zwrt_sha:"", releases: [] };
  const esc = s => String(s).replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
  const sha = data.current_zwrt_sha || '未知';
  document.getElementById('status').innerHTML =
    '<span class="dot"></span> 当前构建基于 <span class="sha">ZWRT@' + esc(sha) + '</span>';

  const list = data.releases || [];
  const relEl = document.getElementById('releases');
  if (!list.length) { relEl.innerHTML = '<div class="empty">暂无发布。</div>'; return; }

  relEl.innerHTML = list.map(r => {
    const zips = r.zips.map(z => {
      const mb = (z.size / 1024 / 1024).toFixed(1);
      return '<li><a href="' + esc(z.url) + '">' + esc(z.slug) + ' (' + mb + ' MB)</a></li>';
    }).join('');
    const oaf = r.oaf
      ? '<li><a href="' + esc(r.oaf.url) + '">oaf-bundle.zip (' +
        (r.oaf.size / 1024 / 1024).toFixed(1) + ' MB)</a></li>'
      : '';
    return '<div class="rel"><div class="tag">' + esc(r.tag) + '</div>' +
           '<ul class="zips">' + zips + oaf + '</ul></div>';
  }).join('');
})();
</script>
</body>
</html>
"""

html = HTML_TEMPLATE.replace("__DATA_JSON__", data_json)
out = Path("pages/index.html")
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(html, encoding="utf-8")
print(f"gen-pages-site: wrote {out} ({len(items)} releases)")