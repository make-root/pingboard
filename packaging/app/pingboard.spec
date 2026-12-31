# PyInstaller: one folder with two programs, on macOS wrapped into an app.
import platform
import sys
from pathlib import Path

root = Path(SPECPATH).parent.parent
sys.path.insert(0, str(root / "src"))
from pingboard import __version__

mac, windows = sys.platform == "darwin", sys.platform == "win32"
icon = str(Path(SPECPATH) / ("pingboard.icns" if mac else "pingboard.ico"))

# Chosen by pystray at run time, so PyInstaller does not see it.
tray = ["pystray", "pystray._win32", "PIL.Image", "PIL.PngImagePlugin"] if windows else []
sounds = [(str(root / "src/pingboard/sounds"), "pingboard/sounds")]

a = Analysis(
    [str(Path(SPECPATH) / "console.py")],
    pathex=[str(root / "src")],
    datas=sounds,
    hiddenimports=["pingboard.gui", "pingboard.tui", "tkinter", "curses", "truststore", *tray],
)
g = Analysis([str(Path(SPECPATH) / "window.py")], pathex=[str(root / "src")], datas=sounds,
             hiddenimports=["truststore", *tray])
console = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name="pingboard",
              console=True, icon=icon)
window = EXE(PYZ(g.pure), g.scripts, exclude_binaries=True, name="pingboard-gui",
             console=False, icon=icon)
files = COLLECT(console, window, a.binaries, a.datas, g.binaries, g.datas, name="pingboard")

if mac:
    # Homebrew's Python works only on the macOS version it was built for.
    import subprocess
    lib = subprocess.run(["otool", "-l", sys.executable], capture_output=True, text=True).stdout
    minimum = next((x.split()[1] for x in lib.splitlines() if x.strip().startswith("minos")), "11.0")
    app = BUNDLE(
        files, name="pingboard.app", icon=icon, bundle_identifier="local.pingboard",
        version=__version__,
        info_plist={
            "CFBundleExecutable": "pingboard-gui",
            "LSMinimumSystemVersion": minimum,
            "NSHighResolutionCapable": True,
            "NSRequiresAquaSystemAppearance": False,
        },
    )
