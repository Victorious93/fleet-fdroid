"""Stage exactly the owner-approved public APKs; never execute APK contents."""
import hashlib
import json
import re
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import quote, urlsplit
from urllib.request import urlopen

BUDGET = 975_000_000
HEX = re.compile(r"[a-f0-9]{64}")
REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}")
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\.apk")
PACKAGE = re.compile(r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+")
ALLOWED_APPS = {
    "VictorSuite": "com.termux",
    "VictorLink64": "org.victoriousframework.victorlink64.debug",
    "victorops-zombies": "com.victorious.zombie",
}
ASSET_HOSTS = {"github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"}
FIELDS = {"repository", "tag", "filename", "url", "size", "sha256", "package_id",
          "version_code", "signer"}


def validate(records):
    if not isinstance(records, list) or len(records) != len(ALLOWED_APPS):
        raise ValueError("Expected the three reviewed APK sources")
    repos, names, packages = set(), set(), set()
    total = 0
    for row in records:
        if not isinstance(row, dict) or set(row) != FIELDS:
            raise ValueError("Invalid release record")
        for key in FIELDS - {"size", "version_code"}:
            if type(row[key]) is not str:
                raise ValueError("Invalid release record")
        repo, pkg, name, tag = (row[k] for k in ("repository", "package_id", "filename", "tag"))
        if (not REPO.fullmatch(repo) or pkg != ALLOWED_APPS.get(repo)
                or not PACKAGE.fullmatch(pkg) or not NAME.fullmatch(name) or not REPO.fullmatch(tag)
                or name in names or pkg in packages or repo in repos):
            raise ValueError("Unreviewed or duplicate APK source")
        repos.add(repo)
        names.add(name)
        packages.add(pkg)
        prefix = f"https://github.com/Victorious93/{repo}/releases/download/{quote(tag, safe='')}/"
        if not row["url"].startswith(prefix) or not NAME.fullmatch(row["url"][len(prefix):]):
            raise ValueError("Expected an exact GitHub release asset URL")
        if not HEX.fullmatch(row["sha256"]) or not HEX.fullmatch(row["signer"]):
            raise ValueError("Expected SHA-256 pins")
        if any(type(row[k]) is not int or row[k] <= 0 for k in ("size", "version_code")):
            raise ValueError("Invalid APK size or version")
        total += row["size"]
    if total > BUDGET:
        raise ValueError("GitHub Pages APK budget exceeded")
    return records


def verify_binary(row, path):
    sig = subprocess.run(["apksigner", "verify", "--print-certs", str(path)],
                         check=True, capture_output=True, text=True).stdout
    signers = re.findall(r"^Signer #\d+ certificate SHA-256 digest: ([a-f0-9]{64})$", sig, re.M)
    if signers != [row["signer"]]:
        raise ValueError(f"Unexpected signer for {row['repository']}")
    info = subprocess.run(["aapt", "dump", "badging", str(path)],
                          check=True, capture_output=True, text=True).stdout
    package = re.search(r"^package: name='([^']+)' versionCode='(\d+)'", info, re.M)
    if package is None or package.groups() != (row["package_id"], str(row["version_code"])):
        raise ValueError(f"Unexpected package or version for {row['repository']}")


def stage(records, output):
    records = validate(records)
    if output.exists() or output.is_symlink():
        raise ValueError("Staging output must not already exist")
    with tempfile.TemporaryDirectory(dir=output.parent) as directory:
        staged = Path(directory) / "repo"
        staged.mkdir()
        for row in records:
            path = staged / row["filename"]
            sha = hashlib.sha256()
            total = 0
            with urlopen(row["url"], timeout=120) as source, path.open("xb") as target:
                final = urlsplit(source.geturl())
                if final.scheme != "https" or final.hostname not in ASSET_HOSTS:
                    raise ValueError("Unexpected release redirect")
                while part := source.read(1024 * 1024):
                    total += len(part)
                    if total > row["size"]:
                        raise ValueError(f"APK exceeded its pinned size for {row['repository']}")
                    sha.update(part)
                    target.write(part)
            if total != row["size"] or sha.hexdigest() != row["sha256"]:
                raise ValueError(f"APK size or digest mismatch for {row['repository']}")
            verify_binary(row, path)
            print(f"Verified {row['repository']} {row['tag']}")
        staged.rename(output)


if __name__ == "__main__":
    stage(json.loads(Path("releases.json").read_text()), Path("repo"))
