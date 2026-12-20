# -*- mode: python ; coding: utf-8 -*-
"""Directory bundle. The Qt libraries stay separate and replaceable."""

from importlib.metadata import distribution
from importlib.util import find_spec
from pathlib import Path
import sys
from PyInstaller.utils.hooks import collect_delvewheel_libs_directory

root = Path(SPECPATH)
datas, binaries = collect_delvewheel_libs_directory("tesserocr")
datas += [(str(root / name), name) for name in ("assets", "licenses")]
if sys.platform == "win32":
    # Also make the redistributable runtime DLLs available to non-Qt extensions.
    qt_dir = Path(find_spec("PySide6").origin).parent
    binaries += [(str(p), ".") for p in qt_dir.glob("msvcp140*.dll")]

# Ship the binary distributions' notices in addition to the project's licenses.
for line in (root / "requirements.txt").read_text(encoding="utf-8").splitlines():
    if "==" not in line or ("win32" in line and sys.platform != "win32"):
        continue
    name = line.partition("==")[0]
    dist = distribution(name)
    for entry in dist.files or []:
        if ".." in entry.parts or not entry.name.lower().startswith(("copying", "license", "notice", "thirdpartynotices")):
            continue
        file = Path(dist.locate_file(entry))
        if file.is_file():
            datas.append((str(file), str(Path("licenses") / name / Path(entry).parent)))
python_license = Path(sys.base_prefix) / "LICENSE.txt"
if python_license.is_file():
    datas.append((str(python_license), "licenses/Python"))

a = Analysis(
    [str(root / "app.py")],
    pathex=[str(root)],
    binaries=binaries,
    datas=datas,
    hiddenimports=["mss.windows", "google.protobuf.internal.builder", "google._upb._message",
                   "onnx.onnx_cpp2py_export", "PySide6.QtSvg"],
    hookspath=[],
    runtime_hooks=[],
    excludes=["IPython", "tkinter", "matplotlib", "pandas", "pytest", "scipy", "torch",
              "onnx.backend.test", "onnx.test", "onnxruntime.tools", "numpy.testing"],
    noarchive=False,
)

pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [], exclude_binaries=True, name="DropDeskXP", console=False,
    debug=False, strip=False, upx=False, icon=str(root / "assets" / "DropDeskXP.ico"),
    disable_windowed_traceback=False,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="DropDeskXP")
