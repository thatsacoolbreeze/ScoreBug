"""Build the Windows installer: one file, no Python needed on the other PC.

    python tools/installer/build.py [out_folder] [path/to/ISCC.exe]

Use an environment of its own with requirements.txt, pyinstaller and pillow in it. It needs
Inno Setup 6 (https://jrsoftware.org). The result is not signed, so Windows may warn about it.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from scorebug import __version__  # noqa: E402

ISCC = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno Setup 6" / "ISCC.exe"
# software drawing for 3D, Qt's own translations and test displays: ScoreBug uses none of them
UNUSED = ("opengl32sw.dll", "translations", "plugins/platforms/qdirect2d.dll",
          "plugins/platforms/qminimal.dll", "plugins/generic")
SIZES = (16, 20, 24, 32, 48, 64, 128, 256)


def draw_icon(path: Path) -> None:
    """The tray icon as a Windows icon file."""
    from io import BytesIO

    from PIL import Image
    from PySide6.QtCore import QBuffer
    from PySide6.QtWidgets import QApplication

    from scorebug.ui.tray import app_icon
    app = QApplication.instance() or QApplication([])  # noqa: F841
    pictures = []
    for size in SIZES:
        buffer = QBuffer()
        buffer.open(QBuffer.OpenModeFlag.WriteOnly)
        app_icon().pixmap(size, size).save(buffer, "PNG")
        pictures.append(Image.open(BytesIO(bytes(buffer.data()))).convert("RGBA"))
    pictures[-1].save(path, sizes=[(s, s) for s in SIZES], append_images=pictures[:-1])


def version_file(path: Path) -> None:
    """What Windows shows under Properties > Details."""
    numbers = tuple(int(n) for n in __version__.split(".")) + (0,)
    texts = {"ProductName": "ScoreBug", "FileDescription": "ScoreBug", "FileVersion": __version__,
             "ProductVersion": __version__, "LegalCopyright": "MIT License",
             "OriginalFilename": "ScoreBug.exe"}
    lines = ", ".join(f"StringStruct({k!r}, {v!r})" for k, v in texts.items())
    path.write_text(f"VSVersionInfo(ffi=FixedFileInfo(filevers={numbers}, prodvers={numbers}), "
                    f"kids=[StringFileInfo([StringTable('040904B0', [{lines}])]), "
                    "VarFileInfo([VarStruct('Translation', [1033, 1200])])])", "utf-8")


def build(out: Path, iscc: Path) -> Path:
    with tempfile.TemporaryDirectory(prefix="scorebug-build-") as folder:
        work = Path(folder)
        draw_icon(work / "ScoreBug.ico")
        version_file(work / "version.txt")
        subprocess.run(
            [sys.executable, "-m", "PyInstaller", "--noconfirm", "--windowed", "--log-level", "WARN",
             "--name", "ScoreBug", "--icon", str(work / "ScoreBug.ico"),
             "--version-file", str(work / "version.txt"), "--paths", str(ROOT),
             "--add-data", f"{ROOT / 'scorebug' / 'assets'}{os.pathsep}scorebug/assets",
             "--exclude-module", "tkinter", "--exclude-module", "PIL",
             "--distpath", str(work / "dist"), "--workpath", str(work / "work"),
             "--specpath", str(work), str(HERE / "start_scorebug.py")], check=True)
        files = work / "dist" / "ScoreBug"
        for name in UNUSED:
            path = files / "_internal" / "PySide6" / name
            if path.is_dir():
                shutil.rmtree(path)
            else:
                path.unlink(missing_ok=True)
        shutil.copy(work / "ScoreBug.ico", files)
        shutil.copy(ROOT / "LICENSE", files / "LICENSE.txt")
        licenses = files / "licenses"
        shutil.copytree(HERE / "licenses", licenses)
        shutil.copy(ROOT / "scorebug" / "assets" / "fonts" / "OFL.txt", licenses)
        shutil.copy(Path(sys.base_prefix) / "LICENSE.txt", licenses / "PYTHON.txt")
        out.mkdir(parents=True, exist_ok=True)
        subprocess.run([str(iscc), "/Q", f"/DVersion={__version__}", f"/DFiles={files}",
                        f"/DOut={out}", str(HERE / "scorebug.iss")], check=True)
    return out / f"ScoreBug-{__version__}-Setup.exe"


if __name__ == "__main__":
    result = build(Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "dist").resolve(),
                   Path(sys.argv[2]) if len(sys.argv) > 2 else ISCC)
    print(result, round(result.stat().st_size / 1e6, 1), "MB")
