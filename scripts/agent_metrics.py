"""Inspect technical metadata from a local Codex rollout for the current directory."""

import argparse
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

NA = "indisponível"
FIELDS = ("input_tokens", "cached_input_tokens", "output_tokens",
          "reasoning_output_tokens", "total_tokens")


def mapping(value):
    return value if isinstance(value, dict) else {}


def label(value):
    return value if isinstance(value, str) and value and value.isprintable() else None


def timestamp(value):
    try:
        dt = datetime.fromisoformat(value)
        if dt.tzinfo:
            return dt.astimezone(timezone.utc)
    except (TypeError, ValueError, OverflowError):
        pass
    return None


def decode(line):
    try:
        return mapping(json.loads(line))
    except (ValueError, UnicodeError, RecursionError):
        return {}


def header(line, project, *, primary_only=False):
    row = decode(line)
    meta = mapping(row.get("payload"))
    cwd = label(meta.get("cwd"))
    sid = label(meta.get("id"))
    if row.get("type") != "session_meta" or not cwd or not sid:
        return None
    if primary_only and "subagent" in mapping(meta.get("source")):
        return None
    if not Path(cwd).is_absolute() or Path(os.path.normpath(cwd)) != project:
        return None
    start = timestamp(meta.get("timestamp")) or timestamp(row.get("timestamp"))
    return sid, start, label(mapping(meta.get("git")).get("branch")), label(meta.get("cli_version"))


def select(directory, project, sid):
    # Only inspect the first line to check project membership. Never use mtime:
    # resuming an old conversation changes it without creating a new session.
    best = None
    pattern = f"rollout-*-{sid}.jsonl" if sid else "rollout-*.jsonl"
    # Native rollout names contain the local start time. Check newest first,
    # stopping after the first matching second (including ties).
    newest = None
    for path in sorted(directory.rglob(pattern), key=lambda p: p.name, reverse=True):
        stamp = path.name[8:27]
        if newest and stamp < newest:
            break
        if path.is_symlink() or not path.is_file():
            continue
        try:
            with path.open("rb") as stream:
                meta = header(stream.readline(), project, primary_only=not sid)
        except OSError:
            continue
        if not meta or (sid and meta[0] != sid):
            continue
        if sid:
            return path, meta
        if meta[1] and (best is None or meta[1] > best[1][1]):
            best = path, meta
            if re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d-\d\d-\d\d", stamp):
                newest = stamp
    return best


def counters(values):
    return {k: v for k, v in mapping(values).items()
            if k in FIELDS and type(v) is int and v >= 0}


class Tokens:
    def __init__(self):
        self.snapshot = {}
        self.snapshot_at = None
        self.turns = {}
        self.responses = {}
        self.seen = set()
        self.partial = False

    def update_snapshot(self, at, values):
        if at and self.snapshot_at and at < self.snapshot_at:
            return
        self.snapshot = counters(values)
        self.snapshot_at = at

    def add(self, p, at):
        response = label(p.get("response_id"))
        turn = label(p.get("turn_id"))
        if response:
            if response in self.seen:
                return
            self.seen.add(response)
        self.update_snapshot(at, p.get("thread_token_usage"))
        if turn and counters(p.get("turn_token_usage")):
            self.turns[turn] = counters(p["turn_token_usage"])
        if response and counters(p.get("usage")):
            self.responses[response] = counters(p["usage"])
        else:
            self.partial = True

    def result(self):
        if self.snapshot:
            return self.snapshot, "acumulado da sessão"
        if self.responses and not self.partial:
            values, source = self.responses.values(), "respostas distintas"
        elif self.turns:
            values, source = self.turns.values(), "acumulados por turno (cobertura incerta)"
        else:
            return {}, NA
        return {k: sum(v[k] for v in values) for k in FIELDS if all(k in v for v in values)}, source


def token_total(values):
    if "total_tokens" in values:
        return values["total_tokens"]
    if "input_tokens" in values and "output_tokens" in values:
        return values["input_tokens"] + values["output_tokens"]
    return None


def table(headers, rows):
    lines = [headers, *[[str(v) if v is not None else "—" for v in row] for row in rows]]
    widths = [max(map(len, column)) for column in zip(*lines)]
    print()
    for line in lines:
        print("  ".join(v.ljust(w) for v, w in zip(line, widths)).rstrip())


class Turn:
    def __init__(self):
        self.models = {}
        self.calls = set()
        self.snapshot = {}
        self.snapshot_at = None
        self.pieces = []
        self.missing_piece = False
        self.after_snapshot = False
        self.stopped = None

    def add_usage(self, p, at):
        snapshot = counters(p.get("turn_token_usage"))
        if snapshot and (not self.snapshot_at or not at or at >= self.snapshot_at):
            self.snapshot = snapshot
            self.snapshot_at = at
            self.after_snapshot = False
        elif not snapshot and self.snapshot and (not self.snapshot_at or not at or at >= self.snapshot_at):
            self.after_snapshot = True
        piece = counters(p.get("usage"))
        if piece and label(p.get("response_id")):
            self.pieces.append(piece)
        else:
            self.missing_piece = True

    def values(self):
        if self.snapshot or not self.pieces or self.missing_piece:
            return self.snapshot
        return {k: sum(v[k] for v in self.pieces)
                for k in FIELDS if all(k in v for v in self.pieces)}


class TurnReport:
    def __init__(self):
        self.rows = {}
        self.active = set()
        self.responses = set()
        self.calls = set()
        self.unassigned = set()

    def observe(self, kind, p, at):
        name = p.get("type")
        tid = label(p.get("turn_id"))
        if kind == "event_msg" and name in ("task_started", "task_complete", "turn_aborted"):
            if not tid:
                self.unassigned.add("ciclo de turno")
                return
            row = self.rows.setdefault(tid, Turn())
            if name == "task_started":
                self.active.add(tid)
            else:
                self.active.discard(tid)
                row.stopped = at
            return
        call = kind == "response_item" and name in ("function_call", "custom_tool_call")
        if call:
            call_key = label(p.get("call_id")) or label(p.get("id")) or at
            if call_key in self.calls:
                return
            self.calls.add(call_key)
        if not call and kind not in ("turn_context", "token_usage_record"):
            return
        # Only context and tools can use the single open lifecycle interval.
        if not tid and kind != "token_usage_record" and len(self.active) == 1:
            if "ciclo de turno" not in self.unassigned:
                tid = next(iter(self.active))
        if not tid:
            self.unassigned.add("chamadas" if call else kind)
            return
        row = self.rows.setdefault(tid, Turn())
        if call:
            row.calls.add(call_key)
        elif kind == "turn_context":
            model = label(p.get("model"))
            effort = label(p.get("effort")) or label(p.get("reasoning_effort"))
            row.models[model, effort] = None
        else:
            rid = label(p.get("response_id"))
            if rid and rid in self.responses:
                return
            if rid:
                self.responses.add(rid)
            row.add_usage(p, at)

    def show(self, starts, ends, aborted, snapshot, warnings):
        timing, usage, totals = [], [], []
        reasons = []
        for i, (tid, row) in enumerate(self.rows.items(), 1):
            start = starts.get(tid)
            duration = ends.get(tid)
            if tid in aborted:
                state = "interrompido"
                if start and row.stopped and row.stopped >= start:
                    duration = row.stopped - start
            elif not start:
                state = "incompleto"
            elif tid in ends:
                state = "concluído"
            else:
                state = "em andamento ou incompleto"
            if state != "concluído":
                reasons.append("turno interrompido ou incompleto")
            if row.after_snapshot:
                reasons.append("há registros posteriores ao último acumulado do turno")
            calls = len(row.calls) if start or row.calls else None
            if "chamadas" in self.unassigned and not row.calls:
                calls = None
            contexts = list(row.models) or [(None, None)]
            timing.append((i, tid[:12], *contexts[0],
                           start.strftime("%Y-%m-%d %H:%M:%S") if start else None,
                           duration, state, calls))
            for model, effort in contexts[1:]:
                timing.append((i, "", model, effort, "", "", "", ""))
            values = row.values()
            incoming, cached, outgoing, reasoning = (values.get(k) for k in FIELDS[:4])
            valid = incoming is not None and cached is not None and cached <= incoming
            ratio = f"{cached / incoming:.2%}".replace(".", ",") if valid and incoming else None
            total = token_total(values)
            totals.append(total)
            usage.append((i, incoming, cached, incoming - cached if valid else None,
                          ratio, outgoing, reasoning, total))
        table(("#", "Turn ID", "Modelo", "Esforço", "Início (UTC)", "Duração", "Estado", "Chamadas"), timing)
        table(("#", "Entrada", "Em cache", "Sem cache", "Cache", "Saída", "Reasoning", "Total"), usage)
        print("— indica dado indisponível. IDs abreviados. Chamadas sem ID de turno usam o único turno aberto.")
        if self.unassigned:
            reasons.append("eventos sem associação segura (" + ", ".join(sorted(self.unassigned)) + ")")
        if warnings - {"há turno interrompido"}:
            reasons.append("há limitações nos registros da sessão")
        session = token_total(snapshot)
        counted = sum(totals) if totals and None not in totals else None
        diff = None
        if session is None or counted is None:
            reasons.append("faltam totais independentes da sessão ou dos turnos")
        else:
            diff = session - counted
        status = "inconclusiva" if reasons else ("divergente" if diff else "exata")
        print("Total consolidado da sessão:", session if session is not None else NA)
        print("Total nos turnos:", counted if counted is not None else NA)
        print("Diferença:", diff if diff is not None else NA)
        print("Reconciliação:", status)
        for reason in dict.fromkeys(reasons):
            print("Motivo:", reason)
        if status == "divergente":
            print("Os acumulados diferem. Causa não identificada nos registros.")


def inspect(stream, start, show_turns=False):
    report = TurnReport() if show_turns else None
    tokens = Tokens()
    last = start
    models = {}
    calls, messages = set(), set()
    starts, ends = {}, {}
    aborted = set()
    warnings = set()
    current = None
    for line in stream:
        row = decode(line)
        p = mapping(row.get("payload"))
        if not p:
            warnings.add("linha inválida ou parcial ignorada")
            continue
        at = timestamp(row.get("timestamp"))
        if at:
            last = max(at, last) if last else at
        else:
            warnings.add("registro sem horário válido")
        kind, name = row.get("type"), p.get("type")
        if report:
            report.observe(kind, p, at)
        if kind == "turn_context":
            model = label(p.get("model")) or NA
            effort = label(p.get("effort")) or label(p.get("reasoning_effort")) or NA
            models.setdefault(model, set()).add(effort)
        elif kind == "token_usage_record":
            tokens.add(p, at)
        elif kind == "response_item" and name in ("function_call", "custom_tool_call"):
            key = label(p.get("call_id")) or label(p.get("id"))
            if not key:
                warnings.add("chamada sem ID, deduplicação por horário")
            calls.add(key or at)
        elif kind == "event_msg":
            turn = label(p.get("turn_id"))
            if name == "user_message":
                messages.add(label(p.get("client_id")) or label(p.get("id")) or at)
            elif name == "task_started":
                current = turn or at
                starts.setdefault(current, at)
            elif name == "task_complete":
                key = turn or current or at
                ms = p.get("duration_ms")
                if type(ms) is int and 0 <= ms < 10**15:
                    ends[key] = timedelta(milliseconds=ms)
                elif starts.get(key) and at and at >= starts[key]:
                    ends[key] = at - starts[key]
                else:
                    ends.setdefault(key, None)
            elif name == "turn_aborted":
                aborted.add(turn or current or at)
            elif name == "token_count":
                snapshot = counters(mapping(p.get("info")).get("total_token_usage"))
                if snapshot:
                    tokens.update_snapshot(at, snapshot)

    turns = starts.keys() | ends.keys() | aborted
    if aborted:
        warnings.add("há turno interrompido")
    if not turns or turns - ends.keys() or ends.keys() - starts.keys() or warnings:
        print("Estado: em andamento ou incompleta")
    else:
        print("Estado: todos os turnos observados concluídos")
    print("Modelos e reasoning effort:")
    for model, efforts in models.items():
        print(f"  {model}: {', '.join(sorted(efforts))}")
    if not models:
        print(" ", NA)
    print("Início (UTC):", start or NA)
    print("Última atividade (UTC):", last or NA)
    print("Tempo decorrido:", last - start if start and last else NA)
    duration = sum(ends.values(), timedelta()) if None not in ends.values() and turns else NA
    print("Duração somada dos turnos concluídos:", duration)
    print("Tempos incluem esperas e não medem processamento ativo.")
    print("Turnos:", len(turns) if turns else NA)
    print("Mensagens do usuário:", len(messages) if messages or starts else NA)
    print("Chamadas de ferramentas:", len(calls) if calls or starts else NA)
    usage, source = tokens.result()
    print("Fonte dos tokens:", source)
    incoming, cached, outgoing, reasoning, total = (usage.get(k) for k in FIELDS)
    valid = incoming is not None and cached is not None and cached <= incoming
    total = token_total(usage)
    print("Entrada:", usage.get("input_tokens", NA))
    print("Entrada em cache:", usage.get("cached_input_tokens", NA))
    print("Entrada sem cache:", incoming - cached if valid else NA)
    print("Saída:", outgoing if outgoing is not None else NA)
    print("Reasoning:", reasoning if reasoning is not None else NA)
    print("Total de tokens:", total if total is not None else NA)
    print("Cache:", f"{cached / incoming:.2%}".replace(".", ",") if valid and incoming else NA)
    for warning in sorted(warnings):
        print("Limitação:", warning)
    print("Somente eventos registrados. Uma chamada pode agrupar várias operações.")
    if report:
        report.show(starts, ends, aborted, tokens.snapshot, warnings)


def main():
    if sys.platform == "win32" and not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    cmd = parser.add_subparsers(required=True).add_parser("inspect")
    cmd.add_argument("--turns", action="store_true", help="Detalhar turnos e reconciliar tokens")
    group = cmd.add_mutually_exclusive_group(required=True)
    group.add_argument("--latest", action="store_true", help="Sessão principal mais recente pelo início")
    group.add_argument("--session", metavar="ID")
    args = parser.parse_args()
    if args.session is not None and not re.fullmatch(r"[a-zA-Z0-9_-]+", args.session):
        parser.error("Identificador inválido.")
    directory = Path(os.getenv("CODEX_HOME") or Path.home() / ".codex").expanduser() / "sessions"
    project = Path.cwd()
    try:
        selected = select(directory, project, args.session)
        if not selected:
            parser.error("Nenhuma sessão legível encontrada para o diretório atual.")
        path, meta = selected
        with path.open("rb") as stream:
            if header(stream.readline(), project) != meta:
                parser.error("A sessão mudou durante a leitura.")
            sid, start, branch, version = meta
            print("Session ID:", sid)
            print("Diretório do projeto:", project)
            print("Branch inicial:", branch or NA)
            print("Codex:", version or NA)
            inspect(stream, start, args.turns)
    except OSError:
        sys.exit("Falha ao ler os registros locais do Codex.")


if __name__ == "__main__":
    main()
