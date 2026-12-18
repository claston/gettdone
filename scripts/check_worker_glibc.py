"""Verify corrected official glibc files and the library actually in use."""
from __future__ import annotations

import ctypes
import hashlib
import json
import locale
import socket
import sys
from pathlib import Path

EXPECTED_PACKAGE = "2.43-10"
EXPECTED_RUNTIME = "2.43"
CONVERTERS = ("CP1255", "CP1258")
REQUIRED_FILES = {
    "libc6": [f"usr/lib/x86_64-linux-gnu/{name}" for name in (
        "libc.so.6", "ld-linux-x86-64.so.2", "libresolv.so.2", "libm.so.6",
    )],
    "libc-gconv-modules-extra": [
        f"usr/lib/x86_64-linux-gnu/gconv/{name}.so" for name in ("IBM850", *CONVERTERS)
    ],
}


def verify_inventory(root: Path = Path("/")) -> None:
    status_dir = root / "var/lib/dpkg/status.d"
    records = [path.read_text() for path in status_dir.iterdir() if not path.name.endswith(".md5sums")]
    for package, required in REQUIRED_FILES.items():
        matching = [record for record in records if f"Package: {package}\n" in record]
        if len(matching) != 1 or f"Version: {EXPECTED_PACKAGE}\n" not in matching[0]:
            raise RuntimeError(f"Expected one corrected official {package} package record")
        checksums = dict(line.split(maxsplit=1)[::-1] for line in
                         (status_dir / f"{package}.md5sums").read_text().splitlines() if line.strip())
        checksums = {name.strip(): digest for name, digest in checksums.items()}
        if not set(required) <= checksums.keys():
            raise RuntimeError(f"Missing required {package} library inventory")
        for relative, digest in checksums.items():
            target = root / relative
            if not target.is_file() or hashlib.md5(target.read_bytes(), usedforsecurity=False).hexdigest() != digest:
                raise RuntimeError(f"File does not match official {package} inventory: {relative}")


def verify_loaded_file(relative: str) -> None:
    expected = Path("/") / relative
    paths = {line.split(maxsplit=5)[-1] for line in Path("/proc/self/maps").read_text().splitlines()
             if f"/{expected.name}" in line}
    if paths != {str(expected)}:
        raise RuntimeError(f"Unexpected mappings for {expected}: {paths}")


def verify_locale() -> str:
    # C.utf8 belongs to builder-only libc-bin. CPython uses UTF-8 mode in C.
    ctype = locale.setlocale(locale.LC_CTYPE)
    if locale.getpreferredencoding(False).lower() != "utf-8" or sys.getfilesystemencoding() != "utf-8":
        raise RuntimeError(f"Expected UTF-8 for Python text and filenames under {ctype}")
    return ctype


def verify_converters(libc) -> None:
    # Use glibc directly. Python's own codecs do not exercise Debian gconv.
    libc.iconv_open.argtypes = [ctypes.c_char_p, ctypes.c_char_p]
    libc.iconv_open.restype = ctypes.c_void_p
    libc.iconv_close.argtypes = [ctypes.c_void_p]
    for name in CONVERTERS:
        handle = libc.iconv_open(name.encode("ascii"), b"UTF-8")
        if handle == ctypes.c_void_p(-1).value:
            raise RuntimeError(f"Could not open {name} converter")
        try:
            verify_loaded_file(f"usr/lib/x86_64-linux-gnu/gconv/{name}.so")
        finally:
            libc.iconv_close(handle)


def main() -> None:
    verify_inventory()
    libc = ctypes.CDLL(None)
    libc.gnu_get_libc_version.restype = ctypes.c_char_p
    version = libc.gnu_get_libc_version().decode("ascii")
    if version != EXPECTED_RUNTIME:
        raise RuntimeError(f"Unexpected loaded glibc: {version}")
    for name in ("libc.so.6", "ld-linux-x86-64.so.2"):
        verify_loaded_file(f"usr/lib/x86_64-linux-gnu/{name}")
    ctype = verify_locale()
    verify_converters(libc)
    # Exercise the resolver/NSS path without contacting an external service.
    if not socket.getaddrinfo("localhost", 443, type=socket.SOCK_STREAM):
        raise RuntimeError("Local hostname resolution failed")
    print(json.dumps({"package": EXPECTED_PACKAGE, "runtime": version,
                      "inventory": "passed", "localhost_resolution": "passed",
                      "loaded_files": "passed", "locale": ctype, "python_encoding": "utf-8",
                      "converters": CONVERTERS}))


if __name__ == "__main__":
    main()
