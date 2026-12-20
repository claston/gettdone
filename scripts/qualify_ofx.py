"""Offline EXP-034 diagnostic for synthetic OFX 102 files. Not a release gate."""
import argparse
import csv
import decimal
import hashlib
import io
import os
import re
import subprocess
import sys
import tempfile
import warnings
from pathlib import Path
from time import perf_counter
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
FDX = "e8de7cfbdf5d801ccd9ece4b3eeeb7e7620b6a16c16202fff5206ab54608a5f2"
MODES = ("raw", "entities", "unicode", "adapted")
sys.path.insert(0, str(ROOT / "backend"))
from tests.ofx_qualification import Case, cases, checked_body, guard, inspect_profile, prepare_body, snapshot_difference  # noqa: E402


def digest(data):
    return hashlib.sha256(data).hexdigest()


def stage(folder, index, raw):
    if b"<!" in raw or b"<?" in raw or b"\x00" in raw:
        raise ValueError("Declarations, processing instructions and NUL are prohibited")
    path = folder / f"{index}.ofx"
    path.write_bytes(raw)
    # Historical outputs include LF-only headers. Never skip a prefix of the body.
    parts = re.split(rb"\r?\n\r?\n", raw, maxsplit=1)
    if len(parts) != 2 or not parts[1].startswith(b"<OFX>") or b"<" in parts[0]:
        raise ValueError("Expected one header followed by OFX")
    body = parts[1]
    path.with_suffix(".raw").write_bytes(body)
    try:
        adapted = prepare_body(body)
    except UnicodeDecodeError:
        return path
    path.with_suffix(".unicode").write_bytes(body.decode("cp1252").encode())
    path.with_suffix(".entities").write_bytes(adapted.decode().encode("cp1252"))
    path.with_suffix(".adapted").write_bytes(adapted)
    return path


def external(folder, archive, deb):
    # Pin the entire archive, not just the top-level module. Never extract arbitrary paths.
    data = archive.read_bytes()
    if digest(data) != FDX:
        raise ValueError("Unexpected FDX 102 ZIP")
    with ZipFile(io.BytesIO(data)) as package:
        for name in ("MAIN", "BANK", "BILL", "INV", "MAIL", "PROF", "SIGN", "ACT"):
            (folder / f"ofx{name.lower()}.dtd").write_bytes(package.read(f"OFX{name}.DTD"))
    script = Path(__file__).with_suffix(".sh").read_text(encoding="utf8")
    command = ["sh", "-s", "--", str(deb.resolve())]
    if os.name == "nt":
        command = ["wsl.exe", "-d", "Ubuntu", "--", "sh", "-s", "--", deb.resolve().as_posix()]
        script = 'set -- "$(wslpath -u "$1")"\n' + script
    subprocess.run(command, input=script.encode(), cwd=folder, check=True, timeout=1800)


def compare_rows(raw, rows):
    """Compare occurrences against wire values, never against another parser."""
    try:
        text = raw.decode("cp1252")
    except UnicodeDecodeError:
        return "undecodable"

    def field(block, tag):
        match = re.search(rf"<{tag}>([^<\r\n]*)", block)
        value = match[1] if match else ""
        return value.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")

    blocks = re.findall(r"<STMTTRN>(.*?)</STMTTRN>", text, re.S)
    if not blocks or b"<FITID>" not in raw:
        return "-"
    if len(blocks) != len(rows):
        return "count"
    changed = set()
    for block, row in zip(blocks, rows, strict=True):
        for key, value in zip(("TRNAMT", "FITID", "MEMO", "REFNUM"), row, strict=True):
            expected = field(block, key)
            if key == "TRNAMT":
                try:
                    if decimal.Decimal(expected) != decimal.Decimal(str(value)):
                        changed.add(key)
                except decimal.InvalidOperation:
                    return "invalid_amount"
            elif expected != (value or ""):
                changed.add(key)
    return ",".join(sorted(changed)) or "equal"


def readers(raw):
    import ofxparse
    import ofxtools
    from app.application.errors import InvalidFileContentError
    from app.application.parsers.ofx import parse_ofx_document

    if (ofxtools.__version__, ofxparse.__version__) != ("1.2.0", "0.21"):
        raise RuntimeError("Expected ofxtools 1.2.0 and ofxparse 0.21")
    result = {"tools_fields": "-", "parse_fields": "-", "internal_fields": "-"}
    try:
        tree = ofxtools.OFXTree()
        tree.parse(io.BytesIO(raw))
        model = tree.convert()
        result["tools"] = "ok" if model.statements else "no_statement"
        result["tools_fields"] = compare_rows(raw, [
            (x.trnamt, x.fitid, x.memo, x.refnum)
            for account in model.statements for x in (account.banktranlist or []) if hasattr(x, "fitid")
        ])
    except (ValueError, decimal.InvalidOperation, ofxtools.Parser.ParseError, ofxtools.header.OFXHeaderError) as exc:
        result["tools"] = type(exc).__name__
    except (TypeError, AttributeError, IndexError, KeyError) as exc:
        result["tools"] = "error-" + type(exc).__name__
    try:
        accounts = ofxparse.OfxParser.parse(io.BytesIO(raw), fail_fast=True).accounts
        result["parse"] = "ok" if accounts else "no_statement"
        result["parse_fields"] = compare_rows(raw, [
            (x.amount, x.id, x.memo, getattr(x, "refnum", None)) for account in accounts for x in account.statement.transactions
        ])
    except (ofxparse.OfxParserException, ValueError) as exc:
        result["parse"] = type(exc).__name__
    except (TypeError, AttributeError, IndexError, KeyError) as exc:
        result["parse"] = "error-" + type(exc).__name__
    try:
        parsed = parse_ofx_document(raw)[0]
        result["internal"] = "ok" if parsed else "empty"
        result["internal_fields"] = compare_rows(raw, [
            (x.amount, source.get("fitid"), source.get("memo"), source.get("refnum"))
            for x in parsed for source in [x.statement_account["ofx_source"]]
        ])
    except InvalidFileContentError:
        result["internal"] = "reject"
    return result


def record(case, path):
    row = dict(case=case.name, category=case.category, sha256=digest(case.raw), movements=case.raw.count(b"<STMTTRN>"))
    try:
        guard.read_ofx_artifact(path)
        row["bytes"] = "ok"
    except ValueError:
        row["bytes"] = "reject"
    row["transport"] = "ok" if checked_body(path) is not None else "reject"
    row["profile"] = inspect_profile(path) if case.category != "corpus" else "-"
    row["guard"] = "-"
    if case.category == "financial":
        row["guard"] = "detected" if snapshot_difference(case.reference, case.raw) else "miss"
    for mode in MODES:
        file = path.with_suffix("." + mode)
        row[mode] = "undecodable"
        if file.exists():
            status = Path(str(file) + ".status").read_text().strip()
            row[mode] = {"0": "ok", "1": "reject"}[status]
            if mode == "adapted":
                errors = Path(str(file) + ".err").read_bytes()
                row["tags"] = ",".join(sorted(set(x.decode() for x in re.findall(rb'"([A-Z0-9]+)"', errors))))
    log = path.with_suffix(".log").read_bytes()
    dump = path.with_suffix(".dump").read_bytes()
    if b"LibOFX ERROR" in log:
        row["lib"] = "unsupported" if b"WRITEME" in log and b"otherError" not in log else "reject"
    else:
        row["lib"] = "ok" if b"ofx_proc_statement()" in dump else "no_statement"
    row["lib_exit"] = int(path.with_suffix(".exit").read_text())
    lines = dump.decode("utf8", errors="replace").split("ofx_proc_transaction():")[1:]
    row["dump_rows"] = len(lines)
    labels = ("Total money amount", "Financial institution's ID for this transaction", "Extra transaction information (memo)",
              "Reference number")
    values = [dict(line.strip().split(": ", 1) for line in block.splitlines() if ": " in line.strip()) for block in lines]
    row["lib_fields"] = compare_rows(case.raw, [tuple(fields.get(label, "") for label in labels) for fields in values])
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        row.update(readers(case.raw))
        row["warnings"] = ",".join(sorted({w.category.__name__ for w in caught}))
    if case.category == "positive" and case.name == "euro":
        if "Ação & Café <PIX> €".encode() not in path.with_suffix(".adapted.out").read_bytes():
            raise RuntimeError("OpenSP event stream lost text")
    if path.read_bytes() != case.raw:
        raise RuntimeError("Input changed")
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zip", type=Path, required=True)
    parser.add_argument("--deb", type=Path, required=True, help="Extracted Ubuntu packages, parent of usr/")
    parser.add_argument("--corpus", type=Path, help="Additional synthetic .ofx files only")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.suffix.lower() != ".csv" or args.output.exists():
        parser.error("Choose a new CSV path to preserve previous observations")
    samples = list(cases())
    if args.corpus:
        paths = sorted(args.corpus.glob("*.ofx"))
        if not paths or any(p.is_symlink() or not re.fullmatch(r"[a-zA-Z0-9_-]+", p.stem) for p in paths):
            parser.error("Expected synthetic files with simple identifiers")
        samples.extend(Case(p.stem, "corpus", p.read_bytes()) for p in paths)
    start = perf_counter()
    probe = readers(samples[0].raw)
    if any(probe[key] != "ok" for key in ("parse", "tools", "internal")):
        raise RuntimeError(f"Reader preflight failed: {probe}")
    (ROOT / "tmp").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / "tmp", prefix="ofx-") as tmp:
        folder = Path(tmp)
        staged = {}
        for sample in samples:
            if sample.raw not in staged:
                staged[sample.raw] = stage(folder, len(staged), sample.raw)
        files = [staged[sample.raw] for sample in samples]
        external(folder, args.zip, args.deb)
        native = perf_counter()
        rows = [record(case, path) for case, path in zip(samples, files, strict=True)]
    with args.output.open("x", newline="", encoding="utf8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(f"OpenSP 1.5.2 / libofx 0.10.9 {native - start:.2f}s, Python {perf_counter() - native:.2f}s, {len(rows)} observations")
    if any(value.startswith("error-") for row in rows for value in (row["tools"], row["parse"])):
        raise SystemExit("Reader exception(s) recorded as inconclusive")


if __name__ == "__main__":
    main()
