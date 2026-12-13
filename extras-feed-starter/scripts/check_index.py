"""Check the newly signed index before any upload."""
import base64
import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path
from zipfile import ZipFile

repo = Path("repo")
with tempfile.TemporaryDirectory() as temp, ZipFile(repo / "entry.jar") as jar:
    work = Path(temp)
    entries = jar.namelist()
    sig = [x for x in entries if x.startswith("META-INF/") and x.endswith(".RSA")]
    if len(sig) != 1:
        raise SystemExit("Expected one RSA repository signature")
    for name, dest in [(sig[0], "signature.der"), (sig[0][:-4] + ".SF", "signature.sf")]:
        (work / dest).write_bytes(jar.read(name))
    subprocess.run(["openssl", "cms", "-verify", "-binary", "-inform", "DER",
                    "-in", str(work / "signature.der"), "-content", str(work / "signature.sf"),
                    "-noverify", "-signer", str(work / "signer.pem"), "-out", os.devnull], check=True)
    pem = subprocess.check_output(["openssl", "x509", "-in", str(work / "signer.pem"), "-outform", "DER"])
    if hashlib.sha256(pem).hexdigest().upper() != os.environ["FINGERPRINT"]:
        raise SystemExit("Wrong repository signing key")
    file_manifest = jar.read("META-INF/MANIFEST.MF")
    signed_manifest = b"SHA-256-Digest-Manifest: " + base64.b64encode(hashlib.sha256(file_manifest).digest())
    entry = jar.read("entry.json")
    signed_entry = b"SHA-256-Digest: " + base64.b64encode(hashlib.sha256(entry).digest())
    manifest_sections = file_manifest.replace(b"\r\n", b"\n").split(b"\n\n")
    if (signed_manifest not in (work / "signature.sf").read_bytes().splitlines()
            or len(manifest_sections) < 2
            or not any(section.splitlines() == [b"Name: entry.json", signed_entry]
                       for section in manifest_sections[1:])):
        raise SystemExit("Signed entry integrity check failed")
    index_meta = json.loads(entry)["index"]
    raw = (repo / "index-v2.json").read_bytes()
    if (index_meta["name"] != "/index-v2.json" or index_meta["size"] != len(raw)
            or index_meta["sha256"] != hashlib.sha256(raw).hexdigest()):
        raise SystemExit("Signed index hash does not match its entry")
    index = json.loads(raw)
    expected = {r["package_id"]: r for r in json.loads(Path("releases.json").read_text())}
    if set(index["packages"]) != set(expected):
        raise SystemExit("Wrong apps in signed index")
    for package, row in expected.items():
        versions = index["packages"][package]["versions"]
        if set(versions) != {row["sha256"]}:
            raise SystemExit(f"Wrong APK digest in signed index for {package}")
    print(f"Verified Extras repository fingerprint and {len(expected)} APKs")
