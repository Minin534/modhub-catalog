#!/usr/bin/env python3
"""
扫描 GitHub 上的开源基岩版附加包，和现有目录比对，生成 scan-report.md。
只调用 GitHub 公共 API，不下载包本体。
"""
import datetime
import json
import os
import re
import urllib.parse
import urllib.error
import urllib.request

UA = "MODHub-Scanner"
TOKEN = os.environ.get("GH_TOKEN", "").strip()
HEADERS = {"User-Agent": UA, "Accept": "application/vnd.github+json"}
if TOKEN:
    HEADERS["Authorization"] = f"Bearer {TOKEN}"

RATE_LIMITED = False
EXTS = (".mcpack", ".mcaddon", ".mcworld")

QUERIES = [
    "bedrock addon",
    "bedrock addons",
    "topic:bedrock-addon",
    "topic:mcaddon",
    "minecraft bedrock addon",
]

SKIP = re.compile(
    r"server|launcher|proxy|plugin|anticheat|sdk|tool|editor|compiler|loader|wiki|"
    r"template|schema|website|docs|bot|library|api$",
    re.I,
)


def api(url, timeout=25):
    global RATE_LIMITED
    req = urllib.request.Request(url, headers=HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        if e.code in (403, 429):
            RATE_LIMITED = True
        raise


def normalize(name):
    return re.sub(r"[^a-z0-9\u4e00-\u9fa5]+", "", (name or "").lower())


def main():
    catalog = {"packs": []}
    if os.path.exists("catalog.json"):
        with open("catalog.json", encoding="utf-8") as f:
            catalog = json.load(f)

    known_urls = {p.get("downloadUrl", "") for p in catalog["packs"]}
    known_names = {normalize(p.get("name", "")) for p in catalog["packs"]}

    repos = {}
    for q in QUERIES:
        try:
            data = api(
                "https://api.github.com/search/repositories?q="
                + urllib.parse.quote(q)
                + "&sort=stars&per_page=30"
            )
        except Exception as e:
            print("search failed:", q, e)
            continue
        for it in data.get("items", []):
            repos[it["full_name"]] = it.get("stargazers_count", 0)

    candidates = [r for r in repos if not SKIP.search(r.split("/")[1])]
    candidates.sort(key=lambda r: -repos[r])
    print(f"候选仓库 {len(candidates)} 个")

    found, budget = [], 55
    for repo in candidates:
        if budget <= 0:
            break
        budget -= 1
        try:
            rels = api(f"https://api.github.com/repos/{repo}/releases?per_page=2")
        except Exception:
            if RATE_LIMITED:
                break
            continue
        for rel in rels[:1]:
            assets = [a for a in rel.get("assets", []) if a["name"].lower().endswith(EXTS)]
            if not assets:
                continue
            a = max(assets, key=lambda x: x["size"])
            found.append({
                "repo": repo,
                "name": a["name"],
                "size": a["size"],
                "url": a["browser_download_url"],
                "published": (rel.get("published_at") or "")[:10],
                "downloads": a.get("download_count", 0),
            })
            break

    new_items, updates = [], []
    for f in found:
        if f["url"] in known_urls:
            continue
        stem = normalize(os.path.splitext(f["name"])[0])
        if any(stem and stem in n for n in known_names if n):
            updates.append(f)
        else:
            new_items.append(f)

    lines = ["# 开源模组库扫描报告", ""]
    lines.append(f"扫描时间：{datetime.datetime.now():%Y-%m-%d %H:%M}")
    lines.append(f"候选仓库 {len(candidates)} 个，含发布包的 {len(found)} 个")
    if RATE_LIMITED:
        lines.append("")
        lines.append("> ⚠️ 扫描途中触发 GitHub API 限流，结果可能不完整。"
                     "Actions 里带令牌运行不会出现这个问题。")
    lines.append("")

    lines.append(f"## 新增候选（{len(new_items)}）")
    lines.append("")
    if not new_items:
        lines.append("暂无。")
    for f in sorted(new_items, key=lambda x: -x["downloads"])[:20]:
        lines.append(
            f"- **{f['name']}** · {f['size'] / 1048576:.1f} MB · {f['published']} · "
            f"[{f['repo']}](https://github.com/{f['repo']})"
        )
        lines.append(f"  - 直链：{f['url']}")
    lines.append("")

    lines.append(f"## 可能已更新（{len(updates)}）")
    lines.append("")
    if not updates:
        lines.append("暂无。")
    for f in updates[:20]:
        lines.append(f"- {f['name']} · {f['published']} · {f['repo']}")
        lines.append(f"  - 直链：{f['url']}")

    lines.append("")
    lines.append("---")
    lines.append("在 App「设置 → 发布模组」里发布选中的包。")

    with open("scan-report.md", "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"新增 {len(new_items)}，更新 {len(updates)}")


if __name__ == "__main__":
    main()
