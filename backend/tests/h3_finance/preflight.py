"""Fail before a long campaign if the interpreter, checkout or direct pins do not match."""

import importlib
import sys
from importlib.metadata import version
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parents[1]


def check_environment(deep=False):
    if sys.prefix == sys.base_prefix or sys.version_info[:2] != (3, 12):
        raise RuntimeError("use a Python 3.12 venv with backend/requirements.txt")
    if BACKEND != Path.cwd().resolve():
        raise RuntimeError(f"run from the intended backend directory, loaded {BACKEND}")
    for name in ("app", "tests.h3_finance", "synthetic_pdf_corpus.native_text_pdf"):
        path = Path(importlib.import_module(name).__file__).resolve()
        if not path.is_relative_to(BACKEND):
            raise RuntimeError(f"unexpected {name}: {path}")
    files = [BACKEND / "requirements.txt", BACKEND / "requirements-runtime.txt"]
    if deep:
        files.append(HERE / "requirements-h3.txt")
    pins = {}
    for file in files:
        for line in file.read_text(encoding="utf8").splitlines():
            if "==" in line:
                name, pin = line.strip().split("==")
                pins[name.split("[")[0]] = pin
    for dist, pin in pins.items():
        actual = version(dist)
        if actual != pin:
            raise RuntimeError(f"{dist}=={pin} required, found {actual} in {sys.executable}")
    for name in ["pypdf", "openpyxl", "pytest"] + (["hypothesis"] if deep else []):
        mod = importlib.import_module(name)
        if mod.__version__ != pins[name]:
            raise RuntimeError(f"{name} imported from {mod.__file__}: {mod.__version__}, expected {pins[name]}")
        print(name, mod.__version__, mod.__file__)
    print(sys.executable, sys.version.split()[0], BACKEND, f"{len(pins)} pins OK")
