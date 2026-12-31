"""Consulta local de mecanismos por sintoma, símbolo, PF ou campo:termo."""
import argparse
import ast
import json
import re
import subprocess
import sys
import tomllib
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INDEX = "docs/mechanisms.toml"
CONTRACTS = "docs/financial-contracts.md"
DECISIONS = "docs/decisions/062.md"
ORACLE = "backend/tests/h3_finance/oracle.py"
LISTS = {"documentos", "codigo", "testes", "pf", "cf"}
FIELDS = LISTS | set(
    "id titulo etapa estado nivel alcance sintoma evidencia decisao evitar contraprova "
    "protecao lacuna destino fonte adr".split()
)


def load():
    with (ROOT / INDEX).open("rb") as stream:
        data = tomllib.load(stream)
    if set(data) != {"mecanismo"} or not isinstance(data["mecanismo"], list):
        raise ValueError("Esperado [[mecanismo]]")
    return data["mecanismo"]


def fold(text):
    plain = unicodedata.normalize("NFKD", text.casefold())
    return "".join(c for c in plain if not unicodedata.combining(c))


def definitions(name):
    tree = ast.parse((ROOT / name).read_text(encoding="utf-8"))
    return {n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}


def validate(cards):
    """Check anchors without importing readers, running tests or following external paths."""
    if not cards:
        raise ValueError("Catálogo vazio")
    contracts = set(re.findall(r"^## (CF-\d+) ", (ROOT / CONTRACTS).read_text(encoding="utf-8"), re.M))
    decisions = set(re.findall(r"^## ADR (\d+-\d+) ", (ROOT / DECISIONS).read_text(encoding="utf-8"), re.M))
    oracle = ast.parse((ROOT / ORACLE).read_text(encoding="utf-8"))
    properties = next(ast.literal_eval(n.value) for n in oracle.body if isinstance(n, ast.Assign)
                      and any(isinstance(t, ast.Name) and t.id == "CATALOG" for t in n.targets))
    seen = set()
    symbols = {}
    for card in cards:
        key = card.get("id", "?")
        if set(card) != FIELDS:
            raise ValueError(f"{key} campos divergentes: {sorted(set(card) ^ FIELDS)}")
        for field, value in card.items():
            items = value if field in LISTS else [value]
            if (not isinstance(items, list) or not items or not all(isinstance(x, str) and x.strip() for x in items)
                    or len(set(items)) != len(items)):
                raise ValueError(f"{key} conteúdo inválido ou repetido em {field}")
        for field in ("id", "titulo", "sintoma"):
            token = field, " ".join(fold(card[field]).split())
            if token in seen:
                raise ValueError(f"{key} duplicação de {field}")
            seen.add(token)
        if not re.fullmatch(r"M[0-9]{2,}", key):
            raise ValueError(f"{key} identificador inválido")
        for field, options in (
            ("estado", {"observação", "hipótese", "demonstrada"}),
            ("protecao", {"direta", "parcial", "correlata", "ausente"}),
            ("nivel", {"E0", "E1", "E2", "E3", "E4", "E5", "não medido"}),
            ("adr", decisions), ("cf", contracts), ("pf", properties),
        ):
            values = card[field] if field in LISTS else [card[field]]
            if not set(values).issubset(options):
                raise ValueError(f"{key} referência ou categoria inválida em {field}")
        if card["nivel"] in {"E4", "E5"} and card["estado"] != "demonstrada":
            raise ValueError(f"{key} equivalência causal sem demonstração")
        if (card["protecao"] == "ausente") != (card["testes"] == ["nenhum"]):
            raise ValueError(f"{key} proteção incompatível com os testes")
        for group in ("codigo", "testes"):
            for node in card[group]:
                if group == "testes" and card["protecao"] == "ausente" and node == "nenhum":
                    continue
                path, _, symbol = node.partition("::")
                if (not re.fullmatch(r"backend/(app|tests)/[\w/]+\.py", path)
                        or not (ROOT / path).resolve().is_relative_to(ROOT) or not (ROOT / path).is_file()
                        or (group == "testes" and not (path.startswith("backend/tests/test_") and symbol.startswith("test_")))):
                    raise ValueError(f"{key} caminho inválido em {group}: {node}")
                if path not in symbols:
                    symbols[path] = definitions(path)
                if symbol not in symbols[path]:
                    raise ValueError(f"{key} símbolo ausente: {node}")


def search(cards, terms, *, gaps=False, changed=None):
    ranked = []
    filters = []
    words = []
    for raw in terms:
        field, sep, term = fold(raw).partition(":")
        if sep and field in FIELDS:
            filters.append((field, term))
        else:
            words.append(fold(raw))
    ids = {word for word in words if re.fullmatch(r"m[0-9]{2,}", word)}
    for card in cards:
        if gaps and card["protecao"] == "direta":
            continue
        paths = {node.partition("::")[0] for node in card["codigo"] + card["testes"]}
        if changed is not None and not changed.intersection(paths | {CONTRACTS, DECISIONS, ORACLE}):
            continue
        fields = {k: fold(" ".join(v) if isinstance(v, list) else v) for k, v in card.items()}
        if ids and fields["id"] not in ids:
            continue
        if any(not term or term not in fields[field] for field, term in filters):
            continue
        score = 0
        for term in words:
            if term in fields["titulo"].split():
                score += 8
            elif any(term in fields[k] for k in ("sintoma", "titulo", "codigo", "documentos", "pf")):
                score += 4
            elif any(term in value for value in fields.values()):
                score += 1
        if score or not words:
            ranked.append((-score, card["id"], card))
    return [card for _, _, card in sorted(ranked)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("terms", nargs="*")
    parser.add_argument("--verificar", action="store_true", help="validar esquema e âncoras")
    parser.add_argument("--lacunas", action="store_true", help="proteções inferiores a direta")
    parser.add_argument("--desde", metavar="REV", help="rever âncoras alteradas desde uma revisão Git")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--limite", type=int, default=3)
    args = parser.parse_args()
    try:
        cards = load()
        if args.verificar:
            validate(cards)
            print(f"{len(cards)} mecanismos verificados")
            return
        changed = None
        if args.desde:
            result = subprocess.run(["git", "diff", "--name-only", "--no-renames", "-z", "--end-of-options", args.desde, "--"],
                                    cwd=ROOT, check=True, capture_output=True)
            changed = set(result.stdout.decode("utf-8").split("\0"))
        matches = search(cards, args.terms, gaps=args.lacunas, changed=changed)
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
    if args.limite <= 0:
        parser.error("Use limite positivo")
    subset = matches[:args.limite]
    if args.json:
        print(json.dumps(subset, ensure_ascii=False, indent=2))
        return
    print(f"{len(subset)} de {len(matches)} mecanismos. Consulte o ID para abrir a ficha.")
    for card in subset:
        print(f"{card['id']} · {card['titulo']} · {card['estado']} · {card['nivel']} · {card['protecao']} → {card['destino']}")
        if len(matches) == 1 or card["id"].lower() in [s.lower() for s in args.terms]:
            for k, v in card.items():
                if k not in {"id", "titulo", "estado", "nivel", "protecao", "destino"}:
                    print(f"  {k}: {', '.join(v) if isinstance(v, list) else v}")
        else:
            print(" ", card["lacuna"] if args.lacunas else card["sintoma"])


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
