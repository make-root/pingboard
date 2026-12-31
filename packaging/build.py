"""Builds what does not need Linux: sources, recipes and the macOS/Windows app.

    python packaging/build.py source   dist/pingboard-VERSION.tar.gz and dist/recipes
    python packaging/build.py app      dist/Pingboard.app or dist/Pingboard (PyInstaller)
    python packaging/build.py pkg      dist/pingboard-VERSION-ARCH.pkg and a zip for Homebrew (macOS)
    python packaging/build.py cask     dist/recipes/homebrew/pingboard.rb, from both zips in dist

Linux packages: packaging/linux/build.sh, see packaging/README.md.
"""

import gzip
import hashlib
import io
import platform
import plistlib
import re
import shutil
import subprocess
import sys
import tarfile
import time
import tomllib
from email.utils import formatdate
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
SOURCES = ("src", "tests", "packaging", "pyproject.toml", "README.md", "LICENSE")
VERSION = re.search(r'"(.+)"', (ROOT / "src/pingboard/__init__.py").read_text())[1]
URL = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]["urls"]["Homepage"]


def source():
    """The same files always give the same archive, so its checksum is stable."""
    name = f"pingboard-{VERSION}"
    files = []
    for top in SOURCES:
        path = ROOT / top
        files += [path] if path.is_file() else [p for p in path.rglob("*") if p.is_file()]
    files = sorted(
        p for p in files
        if "__pycache__" not in p.parts and ".egg-info" not in str(p) and p.name != ".DS_Store"
    )
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for path in files:
            info = tarfile.TarInfo(f"{name}/{path.relative_to(ROOT).as_posix()}")
            info.size = path.stat().st_size
            script = path.suffix == ".sh" or path.name in ("rules", "preinstall")
            info.mode = 0o755 if script else 0o644
            info.mtime = 1767225600  # 2026-01-01
            with path.open("rb") as file:
                tar.addfile(info, file)
    DIST.mkdir(exist_ok=True)
    target = DIST / f"{name}.tar.gz"
    target.write_bytes(gzip.compress(data.getvalue(), mtime=0))
    recipes(hashlib.sha256(target.read_bytes()).hexdigest())
    print(target)


def recipes(sha256):
    """Fill in the version, address and checksum."""
    values = {"@VERSION@": VERSION, "@URL@": URL, "@SHA256@": sha256,
              "@DATE@": formatdate(time.time(), localtime=False),
              "@RPMDATE@": time.strftime("%a %b %d %Y", time.gmtime())}
    out = DIST / "recipes"
    shutil.rmtree(out, ignore_errors=True)
    for folder in ("debian", "rpm", "aur"):
        shutil.copytree(ROOT / "packaging" / folder, out / folder)
    for path in out.rglob("*"):
        if path.is_file():
            text = path.read_text("utf-8")
            for key, value in values.items():
                text = text.replace(key, value)
            path.write_text(text, "utf-8")


def app():
    subprocess.run(
        [sys.executable, "-m", "PyInstaller", "--noconfirm", "--distpath", str(DIST),
         "--workpath", str(ROOT / "build"), str(ROOT / "packaging/app/pingboard.spec")],
        check=True, cwd=ROOT,
    )


def pkg():
    app()
    root = ROOT / "build/pkgroot"
    shutil.rmtree(root, ignore_errors=True)
    (root / "Applications").mkdir(parents=True)
    (root / "usr/local/bin").mkdir(parents=True)
    # ditto keeps the links and signatures inside the bundle
    subprocess.run(["ditto", DIST / "Pingboard.app", root / "Applications/Pingboard.app"], check=True)
    (root / "usr/local/bin/pingboard").symlink_to(
        "/Applications/Pingboard.app/Contents/MacOS/pingboard")
    parts = ROOT / "build/components.plist"
    subprocess.run(["pkgbuild", "--analyze", "--root", root, parts], check=True)
    items = plistlib.loads(parts.read_bytes())
    for item in items:  # otherwise the installer may update a copy found elsewhere
        item["BundleIsRelocatable"] = False
    parts.write_bytes(plistlib.dumps(items))
    target = DIST / f"pingboard-{VERSION}-{platform.machine()}.pkg"
    subprocess.run(
        ["pkgbuild", "--root", root, "--component-plist", parts, "--scripts",
         ROOT / "packaging/app/scripts", "--identifier", "local.pingboard", "--version", VERSION, "--install-location", "/", target], check=True)
    print(target)
    archive = DIST / f"pingboard-{VERSION}-macos-{platform.machine()}.zip"
    subprocess.run(["ditto", "-c", "-k", "--keepParent", DIST / "Pingboard.app", archive], check=True)
    print(archive)


def cask():
    text = (ROOT / "packaging/homebrew/pingboard.rb").read_text("utf-8")
    values = {"@VERSION@": VERSION, "@URL@": URL}
    for key, machine in (("@SHA256_ARM@", "arm64"), ("@SHA256_INTEL@", "x86_64")):
        archive = DIST / f"pingboard-{VERSION}-macos-{machine}.zip"
        values[key] = hashlib.sha256(archive.read_bytes()).hexdigest()
    for key, value in values.items():
        text = text.replace(key, value)
    target = DIST / "recipes/homebrew/pingboard.rb"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, "utf-8")
    print(target)


if __name__ == "__main__":
    actions = {"source": source, "app": app, "pkg": pkg, "cask": cask}
    if len(sys.argv) != 2 or sys.argv[1] not in actions:
        sys.exit(__doc__)
    actions[sys.argv[1]]()
