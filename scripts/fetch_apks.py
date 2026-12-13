#!/usr/bin/env python3
"""Download the newest release APK for each repo in apps.txt."""
import hashlib
import json
import os
import re
import shutil
import urllib.request
from pathlib import Path

OWNER = os.environ.get("OWNER", "Victorious93")
TOKEN = os.environ.get("GH_TOKEN", "")
# GitHub Pages has a 1 GB site cap. Reserve space for icons and signed indexes.
MAX_PAGES_APK_BYTES = 975_000_000


def read_json(url, headers=None):
    request = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def pick(apks):
    names = [asset["name"].lower() for asset in apks]
    for preferred in (
        lambda name: "universal" in name,
        lambda name: not re.search(r"arm64|armeabi|x86|v7a|v8a", name),
        lambda name: "arm64" in name,
    ):
        for asset, name in zip(apks, names):
            if preferred(name):
                return asset
    return None


def latest_apk(releases):
    for release in releases:
        if release.get("draft"):
            continue
        apks = [asset for asset in release["assets"] if asset["name"].endswith(".apk")]
        if apks:
            return release["tag_name"], pick(apks)
    return None, None


def select_assets():
    headers = {"Accept": "application/vnd.github+json"}
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    assets = {}
    total_bytes = 0
    for line in Path("apps.txt").read_text(encoding="utf-8").splitlines():
        repo = line.strip()
        if not repo or repo.startswith("#"):
            continue
        releases = read_json(
            f"https://api.github.com/repos/{OWNER}/{repo}/releases?per_page=20", headers
        )
        tag, asset = latest_apk(releases)
        if asset is None:
            print(f"SKIP {repo}: no supported release APK")
            continue
        size = asset.get("size")
        if type(size) is not int or size <= 0:
            raise ValueError(f"Missing or invalid release asset size for {repo}")
        total_bytes += size
        if total_bytes > MAX_PAGES_APK_BYTES:
            raise ValueError(
                f"GitHub Pages APK budget exceeded: at least {total_bytes:,} bytes; "
                f"limit {MAX_PAGES_APK_BYTES:,}. Published repository left unchanged."
            )
        safe_tag = re.sub(r"[^A-Za-z0-9._-]", "_", tag)
        assets[f"{repo}-{safe_tag}.apk"] = {
            "id": asset["id"],
            "name": asset["name"],
            "url": asset["browser_download_url"],
            "digest": asset.get("digest"),
        }
    return assets


def matches_published(url, assets):
    try:
        return read_json(url) == assets
    except (OSError, ValueError) as error:
        print(f"Published APK list unavailable ({error}). Rebuilding the index.")
        return False


def download_assets(assets):
    directory = Path("repo")
    directory.mkdir(exist_ok=True)
    for filename, asset in assets.items():
        destination = directory / filename
        print(f"Download {asset['name']} as {filename}")
        with urllib.request.urlopen(asset["url"], timeout=90) as source, destination.open("wb") as target:
            shutil.copyfileobj(source, target)
        if asset["digest"]:
            with destination.open("rb") as apk:
                digest = hashlib.file_digest(apk, "sha256").hexdigest()
            if asset["digest"] != f"sha256:{digest}":
                raise ValueError(f"GitHub release digest mismatch for {filename}")


def build_required():
    assets = select_assets()
    if not assets:
        raise SystemExit("No eligible release APKs found")
    published_url = os.environ.get("PUBLISHED_RELEASES_URL")
    if published_url and matches_published(published_url, assets):
        print("The published F-Droid repo already has the selected release APKs.")
        return False
    download_assets(assets)
    site = Path("site")
    site.mkdir(exist_ok=True)
    (site / "release-assets.json").write_text(
        json.dumps(assets, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return True


if __name__ == "__main__":
    publish = "true" if build_required() else "false"
    output_path = os.environ.get("GITHUB_OUTPUT")
    if output_path:
        with Path(output_path).open("a", encoding="utf-8") as output:
            print(f"publish={publish}", file=output)
