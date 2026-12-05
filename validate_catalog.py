#!/usr/bin/env python3
"""目录仓库校验：catalog.json / version.json 的结构、字段、文件存在性。"""
import json
import os
import urllib.parse
import re
import sys

errors, warnings = [], []
REQUIRED = ["id", "name", "downloadUrl", "type"]
TYPES = {"ADDON", "RESOURCE", "BEHAVIOR", "WORLD", "SKIN"}
ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,63}$")


def fail(msg): errors.append(msg)
def warn(msg): warnings.append(msg)


def local_path(url):
    """转成仓库内路径；URL 里的 %XX 要解码后才能对应到真实文件名"""
    if not url:
        return None
    path = url[2:] if url.startswith("./") else None
    if path is None:
        m = re.match(r"https?://[^/]+/modhub-catalog/(.+)", url)
        path = m.group(1) if m else None
    if path is None:
        return None
    return urllib.parse.unquote(path.split("?")[0])


def check_catalog():
    if not os.path.exists("catalog.json"):
        fail("缺少 catalog.json")
        return
    try:
        data = json.load(open("catalog.json", encoding="utf-8"))
    except Exception as e:
        fail(f"catalog.json 不是合法 JSON：{e}")
        return

    packs = data.get("packs")
    if not isinstance(packs, list):
        fail("catalog.json 缺少 packs 数组")
        return

    seen_ids, seen_urls = set(), set()
    for i, p in enumerate(packs):
        where = f"packs[{i}]"
        if not isinstance(p, dict):
            fail(f"{where} 不是对象")
            continue
        for key in REQUIRED:
            if not p.get(key):
                fail(f"{where} 缺少字段 {key}")

        pid = p.get("id", "")
        if pid and not ID_RE.match(pid):
            fail(f"{where} id 格式不合规：{pid}")
        if pid in seen_ids:
            fail(f"{where} id 重复：{pid}")
        seen_ids.add(pid)

        ptype = p.get("type", "")
        if ptype and ptype not in TYPES:
            fail(f"{where} type 非法：{ptype}")

        if not (p.get("summary") or p.get("description")):
            warn(f"{where} 没有简介")

        url = p.get("downloadUrl", "")
        if url in seen_urls:
            fail(f"{where} downloadUrl 重复：{url}")
        seen_urls.add(url)

        for key in ("downloadUrl", "iconUrl"):
            path = local_path(p.get(key, ""))
            if path and not os.path.exists(path):
                fail(f"{where} {key} 指向的文件不存在：{path}")

    print(f"catalog.json：{len(packs)} 个条目")


def check_version():
    if not os.path.exists("version.json"):
        warn("没有 version.json")
        return
    try:
        v = json.load(open("version.json", encoding="utf-8"))
    except Exception as e:
        fail(f"version.json 不是合法 JSON：{e}")
        return

    for key in ("versionCode", "versionName", "apkUrl"):
        if not v.get(key):
            fail(f"version.json 缺少 {key}")

    if not isinstance(v.get("versionCode"), int):
        fail("version.json 的 versionCode 必须是整数")

    apk = v.get("apkUrl", "")
    if apk:
        path = local_path(apk)
        if path and not os.path.exists(path):
            fail(f"version.json 的 apkUrl 指向的文件不存在：{path}")

    print(f"version.json：{v.get('versionName')} ({v.get('versionCode')})")


def main():
    check_catalog()
    check_version()
    for w in warnings:
        print(f"::warning::{w}")
    for e in errors:
        print(f"::error::{e}")
    print(f"\n结果：{len(errors)} 个错误，{len(warnings)} 个提醒")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
