"""Run a single campaign operation. No network access or background process."""
import argparse
import json
from pathlib import Path
import re
import sqlite3
import sys

from .campaign import execute
from .cohort import instant, require
from .demo import rehearse, write_report
from .inventory import check_private

ACTIONS = ("check start update inventory status freeze lock cards checkpoint pending resume custody locate "
           "judge contaminate close dispose report receipt demo").split()


def load_file(root, name):
    require(name and re.fullmatch(r"[A-Za-z0-9_-]+\.json", name), "nome local obrigatório")
    path = root / name
    require(not path.is_reserved() and not path.is_symlink() and path.is_file()
            and path.stat().st_nlink == 1 and path.stat().st_size <= 8_000_000, "arquivo inseguro")
    return json.loads(path.read_text(encoding="utf-8-sig"))


def main(argv=None):
    parser = argparse.ArgumentParser(description="Campanha local de metadados. Simulação por padrão.")
    parser.add_argument("action", choices=ACTIONS, nargs="?", default="check")
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--authorized-metadata", action="store_true")
    parser.add_argument("--deadline", help="ISO 8601 com fuso, limite local da autorização")
    parser.add_argument("--input", help="Nome JSON dentro do laboratório")
    parser.add_argument("--case")
    parser.add_argument("--candidate")
    parser.add_argument("--independent", action="store_true", help="Exclusivo do custodiante independente")
    parser.add_argument("--confirm", action="store_true", help="Confirmar descarte lógico do estado")
    args = parser.parse_args(argv)
    op, root = args.action, args.root
    try:
        if op == "demo":
            require(not args.authorized_metadata, "somente simulação")
            data = rehearse(root)
        else:
            if args.authorized_metadata and op in ("update", "judge"):
                check_private(root)
            data = execute(root, op, simulation=not args.authorized_metadata,
                           deadline=instant(args.deadline) if args.deadline else None,
                           batch=load_file(root, args.input) if op == "update" else None,
                           card=load_file(root, args.input) if op == "judge" else None,
                           independent=args.independent, candidate=args.candidate,
                           case=args.case, confirmed=args.confirm)
            if op == "report":
                require(data, "faça checkpoint primeiro")
                dest = root / f"report-{len(data)}"
                dest.mkdir()
                write_report(dest, data)
                data = {"checkpoints": len(data), "folder": dest.name}
        print(json.dumps(data, indent=2, ensure_ascii=True))
        if op == "check" and not data["ready"]:
            return 1
        return 0
    except (ValueError, TypeError, KeyError, OSError, sqlite3.Error, MemoryError, OverflowError) as exc:
        # Do not print parser errors containing input or paths.
        print(f"Operação interrompida ({type(exc).__name__}). Confira modo, custódia, lote e fase.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
