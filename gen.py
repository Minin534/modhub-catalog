#!/usr/bin/env python3
"""扫描仓库里的附加包，生成 catalog.json 和 icons/。由 GitHub Actions 自动调用。"""
import hashlib, io, json, os, re, urllib.error, urllib.parse, urllib.request, zipfile

EXTS = (".mcaddon", ".mcpack", ".mcworld")
COLORS = ["#7E57C2", "#26A69A", "#8D6E63", "#EF5350", "#FFA726", "#42A5F5", "#AB47BC", "#66BB6A"]
base = os.environ.get("BASE_URL", "").rstrip("/")


def clean(t):
    return re.sub(r"§.", "", t or "").strip()


def slug(n):
    s = re.sub(r"[^a-z0-9]+", "-", n.lower()).strip("-")
    if len(s) < 3:                      # 纯中文名会变成空，用哈希兜底
        s = "pack-" + hashlib.md5(n.encode("utf-8")).hexdigest()[:8]
    return s[:40]


def pick_name(header_name, filename):
    """manifest 里写 pack.name 这种本地化 key 时，退回文件名。"""
    name = clean(header_name)
    if not name or "pack.name" in name or name.lower() == "pack.name":
        name = os.path.splitext(os.path.basename(filename))[0]
    return name


def read_manifest(raw, depth=0):
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
    except Exception:
        return None, None
    names = z.namelist()
    mani = next((n for n in names if n.endswith("manifest.json")), None)
    icon = next((n for n in names if n.lower().endswith("pack_icon.png")), None)
    if mani:
        try:
            return json.loads(z.read(mani).decode("utf-8-sig")), (z.read(icon) if icon else None)
        except Exception:
            return None, None
    if depth < 2:
        nested = next((n for n in names if n.lower().endswith(".mcpack")), None)
        if nested:
            return read_manifest(z.read(nested), depth + 1)
    return None, None


def scan_releases(repo, token):
    """扫描 GitHub Releases 的附件：大文件（>25MB）只能放这里"""
    if not repo or not token:
        print("跳过 Releases 扫描（缺少仓库或令牌）")
        return []

    def api(url):
        req = urllib.request.Request(url, headers={
            "Authorization": "Bearer " + token,
            "Accept": "application/vnd.github+json",
            "User-Agent": "modhub-gen",
        })
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)

    try:
        releases = api(f"https://api.github.com/repos/{repo}/releases?per_page=30")
    except Exception as e:
        print("读取 Releases 失败：", e)
        return []

    found = []
    for rel in releases:
        tag = rel.get("tag_name") or ""
        for asset in rel.get("assets", []):
            name = asset.get("name", "")
            if not name.lower().endswith(EXTS):
                continue
            url = asset.get("browser_download_url", "")
            size = asset.get("size", 0)
            found.append((name, url, size, tag))
            print(f"release: {name}  {size/1048576:.1f} MB  ({tag})")
    return found


def main():
    overrides = {}
    if os.path.exists("overrides.json"):
        with open("overrides.json", encoding="utf-8") as f:
            overrides = json.load(f)

    os.makedirs("icons", exist_ok=True)
    packs, used = [], set()

    for dirpath, dirnames, filenames in os.walk("."):
        dirnames[:] = [d for d in dirnames if d not in (".git", "icons", "tools", ".github")]
        for fn in sorted(filenames):
            if not fn.lower().endswith(EXTS):
                continue
            path = os.path.join(dirpath, fn)
            rel = os.path.relpath(path, ".").replace(os.sep, "/")
            with open(path, "rb") as f:
                data = f.read()
            manifest, icon = read_manifest(data)
            if not manifest:
                print("跳过（无 manifest）：" + rel)
                continue

            header = manifest.get("header", {})
            modules = [m.get("type") for m in manifest.get("modules", [])]

            def ver(key, default):
                v = header.get(key)
                if isinstance(v, list) and len(v) >= 3:
                    return ".".join(str(x) for x in v[:3])
                return str(v) if v else default

            name = pick_name(header.get("name"), fn)
            ov = overrides.get(fn, {})
            pid = ov.get("id") or slug(name)
            while pid in used:
                pid += "-2"
            used.add(pid)

            icon_url = ""
            if icon:
                with open(os.path.join("icons", pid + ".png"), "wb") as f:
                    f.write(icon)
                icon_url = "./icons/" + pid + ".png"

            pack_type = ov.get("type") or (
                "RESOURCE" if "resources" in modules and "data" not in modules else "ADDON"
            )

            packs.append({
                "id": pid,
                "name": ov.get("name") or name,
                "summary": ov.get("summary") or clean(header.get("description"))[:60],
                "description": ov.get("description") or clean(header.get("description")),
                "author": ov.get("author") or "",
                "type": pack_type,
                "color": ov.get("color") or COLORS[len(packs) % len(COLORS)],
                "downloads": 0,
                "updatedAt": "",
                "sizeBytes": len(data),
                "minEngineVersion": ver("min_engine_version", "1.21.0"),
                "version": ver("version", "1.0.0"),
                "changelog": "",
                "downloadUrl": (base + "/" + urllib.parse.quote(rel)) if base else urllib.parse.quote(rel),
                "iconUrl": icon_url,
                "demo": False,
                "experimental": "script" in modules,
            })
            print("+ " + pid + "  " + name)

    # ---- Releases 里的附件 ----
    repo = os.environ.get("GH_REPO", "").strip()
    token = os.environ.get("GH_TOKEN", "").strip()
    for name, url, size, tag in scan_releases(repo, token):
        data = None
        try:
            with urllib.request.urlopen(url, timeout=120) as r:
                data = r.read()
        except Exception as e:
            print("下载失败（只记元数据）：", name, e)

        manifest, icon = (read_manifest(data) if data else (None, None))
        header = (manifest or {}).get("header", {})
        modules = [m.get("type") for m in (manifest or {}).get("modules", [])]

        def rver(key, default):
            v = header.get(key)
            if isinstance(v, list) and len(v) >= 3:
                return ".".join(str(x) for x in v[:3])
            return str(v) if v else default

        display = pick_name(header.get("name"), name)
        ov = overrides.get(name, {})
        pid = ov.get("id") or slug(display)
        while pid in used:
            pid += "-2"
        used.add(pid)

        icon_url = ""
        if icon:
            with open(os.path.join("icons", pid + ".png"), "wb") as f:
                f.write(icon)
            icon_url = "./icons/" + pid + ".png"

        packs.append({
            "id": pid,
            "name": ov.get("name") or display,
            "summary": ov.get("summary") or clean(header.get("description"))[:60],
            "description": ov.get("description") or clean(header.get("description")),
            "author": ov.get("author") or "",
            "type": ov.get("type") or (
                "RESOURCE" if "resources" in modules and "data" not in modules else "ADDON"
            ),
            "color": ov.get("color") or COLORS[len(packs) % len(COLORS)],
            "downloads": 0,
            "updatedAt": "",
            "sizeBytes": size,
            "minEngineVersion": rver("min_engine_version", "1.21.0"),
            "version": rver("version", "1.0.0"),
            "changelog": "",
            "downloadUrl": url,
            "iconUrl": icon_url,
            "demo": False,
            "experimental": "script" in modules,
        })
        print("+ release " + pid + "  " + display)

    packs.sort(key=lambda p: p["name"])
    with open("catalog.json", "w", encoding="utf-8") as f:
        json.dump({"version": 2, "packs": packs}, f, ensure_ascii=False, indent=2)
    print("packs:", len(packs))


if __name__ == "__main__":
    main()
