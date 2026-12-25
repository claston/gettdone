"""Inspect technical metadata from a local Codex rollout for the current directory."""

import argparse
import csv
import json
import os
import re
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import mean, median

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
    if not Path(cwd).is_absolute() or Path(os.path.normpath(cwd)) not in project:
        return None
    start = timestamp(meta.get("timestamp")) or timestamp(row.get("timestamp"))
    git = mapping(meta.get("git"))
    commit = label(git.get("commit_hash"))
    if not commit or not re.fullmatch(r"[0-9a-fA-F]{40}(?:[0-9a-fA-F]{24})?", commit) or not int(commit, 16):
        commit = None
    return sid, start, label(git.get("branch")), label(meta.get("cli_version")), commit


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
        self.snapshot_missing_after = False
        self.last_record_at = None
        self.alternative = {}
        self.alternative_at = None
        self.turns = {}
        self.turn_times = {}
        self.turn_missing_after = set()
        self.responses = {}
        self.missing_responses = set()
        self.unidentified_response = False
        self.conflicting_responses = False

    def update_snapshot(self, at, values):
        values = counters(values)
        if not values or (at and self.snapshot_at and at < self.snapshot_at):
            return
        self.snapshot = values
        self.snapshot_at = at
        self.snapshot_missing_after = False

    def update_alternative(self, at, values):
        values = counters(values)
        if not values or (at and self.alternative_at and at < self.alternative_at):
            return
        self.alternative = values
        self.alternative_at = at

    def add(self, p, at):
        response = label(p.get("response_id"))
        turn = label(p.get("turn_id"))
        if at and (self.last_record_at is None or at > self.last_record_at):
            self.last_record_at = at
        if counters(p.get("thread_token_usage")):
            self.update_snapshot(at, p["thread_token_usage"])
        elif self.snapshot and (not at or not self.snapshot_at or at >= self.snapshot_at):
            self.snapshot_missing_after = True
        turn_values = counters(p.get("turn_token_usage"))
        if turn and turn_values and (turn not in self.turn_times or not at or not self.turn_times[turn]
                                     or at >= self.turn_times[turn]):
            self.turns[turn] = turn_values
            self.turn_times[turn] = at
            self.turn_missing_after.discard(turn)
        elif turn and not turn_values and turn in self.turns and (
                not at or not self.turn_times[turn] or at >= self.turn_times[turn]):
            self.turn_missing_after.add(turn)
        piece = counters(p.get("usage"))
        if response and piece:
            if response in self.responses and self.responses[response] != piece:
                self.conflicting_responses = True
            else:
                self.responses[response] = piece
            self.missing_responses.discard(response)
        elif response:
            if response not in self.responses:
                self.missing_responses.add(response)
        elif piece:
            self.unidentified_response = True

    def summed(self, values):
        values = list(values)
        if not values or any(token_total(value) is None for value in values):
            return {}
        return {k: sum(token_total(v) if k == "total_tokens" else v[k] for v in values)
                for k in FIELDS if k == "total_tokens" or all(k in v for v in values)}

    def incremental(self):
        if self.missing_responses or self.unidentified_response or self.conflicting_responses:
            return {}
        return self.summed(self.responses.values())

    def final_turns(self, expected=()):
        if self.turn_missing_after or (expected and not set(expected) <= self.turns.keys()):
            return {}
        return self.summed(self.turns.values())

    def result(self, expected_turns=()):
        if token_total(self.snapshot) is not None and not self.snapshot_missing_after:
            return self.snapshot, "thread_token_usage"
        if self.turns:
            values = self.final_turns(expected_turns)
            if values:
                return values, "turn_token_usage (cobertura incerta)"
        values = self.incremental()
        if values:
            return values, "usage por response_id (cobertura incerta)"
        if self.alternative:
            return self.alternative, "token_count.total_token_usage (fonte alternativa)"
        return {}, NA

    def alternative_outdated(self):
        if not self.alternative or not self.alternative_at or not self.last_record_at:
            return None
        return self.alternative_at < self.last_record_at

    def summary_state(self, starts, ends, aborted, warnings):
        thread = token_total(self.snapshot)
        turns = token_total(self.final_turns(starts.keys() | ends.keys() | aborted))
        incremental = token_total(self.incremental())
        if (not starts or starts.keys() != ends.keys() or aborted or warnings
                or self.snapshot_missing_after or thread is None or turns is None
                or incremental is None or self.conflicting_responses):
            return "inconclusivo"
        if thread != turns or (incremental is not None and incremental != thread):
            return "inconclusivo"
        return "reconciliado"


def token_total(values):
    if "total_tokens" in values:
        return values["total_tokens"]
    if "input_tokens" in values and "output_tokens" in values:
        return values["input_tokens"] + values["output_tokens"]
    return None


class HumanMessages:
    def __init__(self):
        self.identities = []
        self.unidentified = False

    def add(self, item):
        aliases = {(field, value) for field in ("client_id", "id")
                   if (value := label(item.get(field)))}
        if not aliases:
            self.unidentified = True
            return
        matches = [known for known in self.identities if known & aliases]
        if not matches:
            self.identities.append(aliases)
            return
        merged = aliases | set().union(*matches)
        self.identities = [known for known in self.identities if known not in matches]
        self.identities.append(merged)

    def count(self):
        return None if self.unidentified else len(self.identities)


class Compactions:
    def __init__(self):
        self.events = {}
        self.items = []

    def add(self, payload, order):
        latest = mapping(payload.get("latest_token_usage_record"))
        response = label(payload.get("compaction_response_id")) or label(latest.get("response_id"))
        key = response or label(payload.get("window_id")) or order
        self.events.setdefault(key, (order, label(latest.get("turn_id")), response, latest))

    def add_item(self, payload, order):
        self.items.append((order, label(payload.get("turn_id"))))

    def result(self, tokens):
        events = sorted(self.events.values())
        matched = set()
        unmatched = 0
        for order, turn in self.items:
            candidates = [(index, event) for index, event in enumerate(events)
                          if index not in matched and event[0] <= order and event[1] == turn]
            if candidates:
                matched.add(candidates[-1][0])
            else:
                unmatched += 1
        count = len(events) + unmatched
        if not count:
            return 0, {field: 0 for field in FIELDS}, False
        usages = []
        unverified = bool(unmatched)
        for _, _, response, latest in events:
            if response and response in tokens.responses:
                usages.append(tokens.responses[response])
            elif response and label(latest.get("response_id")) == response and counters(latest.get("usage")):
                usages.append(counters(latest["usage"]))
                unverified = True
            else:
                unverified = True
        return count, tokens.summed(usages) if len(usages) == count else {}, unverified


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

    def add_usage(self, p, at, *, include_piece=True):
        snapshot = counters(p.get("turn_token_usage"))
        if snapshot and (not self.snapshot_at or not at or at >= self.snapshot_at):
            self.snapshot = snapshot
            self.snapshot_at = at
            self.after_snapshot = False
        elif not snapshot and self.snapshot and (not self.snapshot_at or not at or at >= self.snapshot_at):
            self.after_snapshot = True
        piece = counters(p.get("usage"))
        if piece and label(p.get("response_id")) and include_piece:
            self.pieces.append(piece)
        elif not piece or not label(p.get("response_id")):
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
            include_piece = not rid or rid not in self.responses
            if rid:
                self.responses.add(rid)
            row.add_usage(p, at, include_piece=include_piece)

    def reconcile(self, starts, ends, aborted, tokens, warnings, *, display=False):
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
        if self.unassigned:
            reasons.append("eventos sem associação segura (" + ", ".join(sorted(self.unassigned)) + ")")
        if warnings - {"há turno interrompido"}:
            reasons.append("há limitações nos registros da sessão")
        if tokens.snapshot_missing_after:
            reasons.append("o acumulado da sessão não foi atualizado no último registro de consumo")
        session = token_total(tokens.snapshot)
        counted = sum(totals) if totals and None not in totals else None
        diff = None
        if session is None or counted is None:
            reasons.append("faltam totais independentes da sessão ou dos turnos")
        else:
            diff = session - counted
        status = "inconclusiva" if reasons else ("divergente" if diff else "exata")
        incremental = token_total(tokens.incremental())
        final_turns = token_total(tokens.final_turns(starts.keys() | ends.keys() | aborted))
        alternative = token_total(tokens.alternative)
        if (reasons or session is None or final_turns is None or not starts
                or starts.keys() != ends.keys() or aborted):
            principal = "inconclusiva"
        else:
            principal = "exata" if session == final_turns else "divergente"
        if not display:
            return principal
        table(("#", "Turn ID", "Modelo", "Esforço", "Início (UTC)", "Duração", "Estado", "Chamadas"), timing)
        table(("#", "Entrada", "Em cache", "Sem cache", "Cache", "Saída", "Reasoning", "Total"), usage)
        print("— indica dado indisponível. IDs abreviados. Chamadas sem ID de turno usam o único turno aberto.")
        print("Total consolidado da sessão:", session if session is not None else NA)
        print("Total nos turnos:", counted if counted is not None else NA)
        print("Diferença:", diff if diff is not None else NA)
        print("Reconciliação:", status)
        print("Soma incremental deduplicada:", incremental if incremental is not None else NA)
        print("Soma dos acumulados finais dos turnos:", final_turns if final_turns is not None else NA)
        print("Total thread_token_usage:", session if session is not None else NA)
        print("Total token_count.total_token_usage:", alternative if alternative is not None else NA)
        for name, value in (("incrementais", incremental), ("turnos", final_turns),
                            ("token_count", alternative)):
            difference = session - value if session is not None and value is not None else None
            print(f"Diferença thread - {name}:", difference if difference is not None else NA)
        print("Reconciliação principal:", principal)
        outdated = tokens.alternative_outdated()
        print("Fonte alternativa desatualizada:",
              "sim" if outdated is True else "não" if outdated is False else NA)
        for reason in dict.fromkeys(reasons):
            print("Motivo:", reason)
        if status == "divergente":
            print("Os acumulados diferem. Causa não identificada nos registros.")


@dataclass
class Summary:
    start: datetime | None
    last: datetime | None
    models: dict
    metrics: dict
    reconciliation: str
    state: str
    incomplete: bool
    version: str | None = None


def collect(stream, start, *, display=False, show_turns=False):
    report = TurnReport() if show_turns or not display else None
    tokens = Tokens()
    compactions = Compactions()
    last = start if display else None
    models = {}
    calls, messages = set(), HumanMessages()
    starts, ends = {}, {}
    aborted = set()
    warnings = set()
    current = None
    for order, line in enumerate(stream):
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
        elif kind == "compacted":
            compactions.add(p, order)
        elif kind == "response_item" and name in ("function_call", "custom_tool_call"):
            key = label(p.get("call_id")) or label(p.get("id"))
            if not key:
                warnings.add("chamada sem ID, deduplicação por horário")
            calls.add(key or at)
        elif kind == "event_msg":
            turn = label(p.get("turn_id"))
            if name == "user_message":
                messages.add(p)
            elif name == "item_completed":
                item = mapping(p.get("item"))
                if item.get("type") == "UserMessage":
                    messages.add(item)
                elif item.get("type") == "ContextCompaction":
                    compactions.add_item(p, order)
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
                    tokens.update_alternative(at, snapshot)

    turns = starts.keys() | ends.keys() | aborted
    if aborted:
        warnings.add("há turno interrompido")
    incomplete = bool(not turns or starts.keys() != ends.keys() or aborted or warnings)
    duration = sum(ends.values(), timedelta()) if None not in ends.values() and turns else NA
    message_count = messages.count()
    usage, source = tokens.result(turns)
    incoming, cached, outgoing, reasoning, total = (usage.get(k) for k in FIELDS)
    valid = incoming is not None and cached is not None and cached <= incoming
    total = token_total(usage)
    compaction_count, compaction_usage, unverified_compactions = compactions.result(tokens)
    compaction_input = compaction_usage.get("input_tokens")
    compaction_cached = compaction_usage.get("cached_input_tokens")
    compaction_uncached = (compaction_input - compaction_cached
                           if compaction_input is not None and compaction_cached is not None
                           and compaction_cached <= compaction_input else None)
    if not display:
        metrics = {
            "Turnos": len(turns) or None,
            "Mensagens do usuário": message_count if message_count or starts else None,
            "Chamadas de ferramentas": len(calls) if calls or starts else None,
            "Duração somada dos turnos concluídos": duration if ends and duration != NA else None,
            "Entrada": incoming,
            "Entrada em cache": cached,
            "Entrada sem cache": incoming - cached if valid else None,
            "Saída": outgoing,
            "Reasoning": reasoning,
            "Total de tokens": total,
            "Compactações": compaction_count if turns or compaction_count else None,
            "Total em compactações": token_total(compaction_usage)
            if (turns or compaction_count) and not unverified_compactions else None,
        }
        return Summary(start, last, models, metrics,
                       report.reconcile(starts, ends, aborted, tokens, warnings),
                       tokens.summary_state(starts, ends, aborted, warnings), incomplete)

    if incomplete:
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
    print("Duração somada dos turnos concluídos:", duration)
    print("Tempos incluem esperas e não medem processamento ativo.")
    print("Turnos:", len(turns) if turns else NA)
    print("Mensagens do usuário:", message_count if message_count is not None and (message_count or starts) else NA)
    print("Chamadas de ferramentas:", len(calls) if calls or starts else NA)
    print("Fonte dos tokens:", source)
    print("Entrada:", usage.get("input_tokens", NA))
    print("Entrada em cache:", usage.get("cached_input_tokens", NA))
    print("Entrada sem cache:", incoming - cached if valid else NA)
    print("Saída:", outgoing if outgoing is not None else NA)
    print("Reasoning:", reasoning if reasoning is not None else NA)
    print("Total de tokens:", total if total is not None else NA)
    print("Estado do total:", tokens.summary_state(starts, ends, aborted, warnings))
    print("Cache:", f"{cached / incoming:.2%}".replace(".", ",") if valid and incoming else NA)
    print("Compactações:", compaction_count)
    print("Total em compactações:", token_total(compaction_usage) if compaction_usage else NA)
    print("Entrada em cache nas compactações:", compaction_cached if compaction_cached is not None else NA)
    print("Entrada sem cache nas compactações:", compaction_uncached if compaction_uncached is not None else NA)
    print("Saída nas compactações:", compaction_usage.get("output_tokens", NA))
    if messages.unidentified:
        print("Limitação: há mensagem humana sem identificador para deduplicação segura")
    if tokens.conflicting_responses:
        print("Limitação: registros de consumo divergentes para o mesmo response_id")
    if unverified_compactions:
        print("Limitação: há compactação sem consumo associado a uma resposta registrada")
    for warning in sorted(warnings):
        print("Limitação:", warning)
    print("Somente eventos registrados. Uma chamada pode agrupar várias operações.")
    if report:
        report.reconcile(starts, ends, aborted, tokens, warnings, display=True)


CATEGORIES = ("parser", "backend", "frontend", "infrastructure", "investigation",
              "documentation", "harness", "other")
COMPLEXITIES = ("low", "medium", "high", "unknown")
OUTCOMES = ("pending", "accepted", "rejected", "blocked", "interrupted")
PRIVACY = "Não registre dados reais de clientes, credenciais ou informações financeiras sensíveis."
REVIEW_FIELDS = {
    "human_minutes": ("--human-minutes", "Tempo humano ativo", "minutos inteiros ≥ 0"),
    "human_interventions": ("--interventions", "Intervenções corretivas", "inteiro ≥ 0"),
    "ci_attempts": ("--ci-attempts", "Tentativas de CI", "inteiro ≥ 0"),
    "rework": ("--rework", "Retrabalho", "yes/no"),
    "outcome": ("--outcome", "Resultado", "/".join(OUTCOMES)),
    "acceptance_first_pass": ("--first-pass", "Aprovação na primeira entrega", "yes/no"),
    "notes": ("--notes", "Observações", "até 500 caracteres"),
}
EMPTY_REVIEW = {**dict.fromkeys(REVIEW_FIELDS), "outcome": "pending"}
EVIDENCE_FIELDS = {
    "mechanism": "slug",
    "intervention": ("direct", "routing", "containment"),
    "equivalence": ("E0", "E1", "E2", "E3", "E4", "E5"),
    "original": ("unavailable", "available", "validated", "inconclusive"),
    "recovery": ("partial", "full", "none", "inconclusive"),
    "minutes_repro": int, "minutes_e4": int, "minutes_recovery": int, "minutes_e5": int,
    "early_review": bool, "findings": int, "post_release_regressions": int,
}


def validate_evidence(data):
    if not isinstance(data, dict) or data.keys() - EVIDENCE_FIELDS.keys():
        raise ValueError("Estrutura de evidência inválida.")
    for key, value in data.items():
        kind = EVIDENCE_FIELDS[key]
        if kind is int:
            valid = type(value) is int and value >= 0
        elif kind is bool:
            valid = isinstance(value, bool)
        elif kind == "slug":
            valid = isinstance(value, str) and re.fullmatch("[a-z][a-z-]{0,47}", value)
        else:
            valid = value in kind
        if not valid:
            raise ValueError(f"Evidência inválida para {key}.")
    level = data.get("equivalence")
    if level == "E5" and (
        data.get("original") != "validated" or data.get("intervention") == "containment" or data.get("recovery") == "none"
    ):
        raise ValueError("E5 exige transferência da correção e validação do original.")
    if data.get("recovery") in ("partial", "full") and level != "E5":
        raise ValueError("Recuperação do original exige E5 e correção.")
    if ("minutes_e4" in data and level not in ("E4", "E5")) or ("minutes_e5" in data and level != "E5"):
        raise ValueError("Marco temporal sem equivalência correspondente.")
    times = [data[k] for k in ("minutes_repro", "minutes_e4", "minutes_e5") if k in data]
    if times != sorted(times):
        raise ValueError("Confira a ordem de reprodução, E4 e E5.")
    if "findings" in data and data.get("early_review") is not True:
        raise ValueError("Achados antecipados exigem revisão antecipada.")


def record_evidence(path, args):
    changes = {k: vars(args)[k] for k in EVIDENCE_FIELDS if k in vars(args)}
    if not changes:
        raise ValueError("Informe pelo menos um campo de evidência.")
    with edit_registry(path) as data:
        if args.task not in data:
            raise ValueError("Atividade não encontrada.")
        row = data[args.task]
        updated = row.get("evidence", {}).copy()
        for key, raw in changes.items():
            if raw == "null":
                updated.pop(key, None)
            elif EVIDENCE_FIELDS[key] is int and re.fullmatch("[0-9]+", raw):
                updated[key] = int(raw)
            elif EVIDENCE_FIELDS[key] is bool:
                updated[key] = {"yes": True, "no": False}.get(raw, raw)
            else:
                updated[key] = raw
        validate_evidence(updated)
        row["evidence"] = updated
    print(f"Evidência técnica salva para {args.task}.")


def validate_field(key, value):
    if key == "outcome":
        valid = value in OUTCOMES
    elif value is None:
        return
    elif key == "notes":
        valid = label(value) and len(value) <= 500
    elif key in ("rework", "acceptance_first_pass"):
        valid = isinstance(value, bool)
    else:
        valid = type(value) is int and value >= 0
    if not valid:
        _, name, hint = REVIEW_FIELDS[key]
        raise ValueError(f"{name} — informe {hint}.")


def parse_field(key, raw):
    value = raw.strip()
    if value == "null":
        value = None
    elif key in ("rework", "acceptance_first_pass"):
        value = {"yes": True, "no": False, "sim": True, "não": False}.get(value.lower(), value)
    elif key not in ("notes", "outcome") and re.fullmatch("[0-9]+", value):
        value = int(value)
    validate_field(key, value)
    return value


def validate_review(review):
    if not isinstance(review, dict):
        raise ValueError("Avaliação inválida no cadastro.")
    for key in REVIEW_FIELDS:
        validate_field(key, review.get(key))
    if review.get("production_confirmed") is not None and not isinstance(review["production_confirmed"], bool):
        raise ValueError("Confirmação humana inválida.")
    if review.get("rework") and review.get("acceptance_first_pass"):
        raise ValueError("Aprovação na primeira entrega é incompatível com retrabalho.")


def formatted(review, key):
    value = review.get(key, EMPTY_REVIEW[key])
    if value is None:
        return NA
    if isinstance(value, bool):
        return "sim" if value else "não"
    return f"{value} min" if key == "human_minutes" else str(value)


def print_review(review):
    for key, (_, name, _) in REVIEW_FIELDS.items():
        print(name + ":", formatted(review, key))


def prompt_review(row):
    print("Título:", row["title"])
    print("Enter mantém o valor atual. Use null para limpar campos opcionais.")
    print(PRIVACY)
    draft = {**EMPTY_REVIEW, **row.get("review", {})}
    try:
        for key, (_, name, hint) in REVIEW_FIELDS.items():
            while True:
                raw = input(f"{name} ({hint}) [{formatted(draft, key)}]: ")
                try:
                    value = parse_field(key, raw) if raw.strip() else draft[key]
                    if key == "acceptance_first_pass":
                        validate_review({**draft, key: value})
                    draft[key] = value
                    break
                except ValueError as exc:
                    print(exc)
        print("Resumo da avaliação")
        print_review(draft)
        if input("Salvar? [s/N] ").strip().lower() in ("s", "sim", "yes"):
            return draft
    except (EOFError, KeyboardInterrupt):
        pass
    return None


def identifier(value):
    return isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9_-]+", value)


def repository():
    def git(*args):
        return subprocess.check_output(["git", *args], stderr=subprocess.DEVNULL).decode("utf-8")

    common = Path(git("rev-parse", "--path-format=absolute", "--git-common-dir").rstrip("\r\n"))
    projects = set()
    for entry in git("worktree", "list", "--porcelain", "-z").split("\0\0"):
        fields = entry.split("\0")
        if not fields[0].startswith("worktree ") or any(f.startswith("prunable") for f in fields):
            continue
        root = Path(fields[0][9:])
        if root.is_dir() and "bare" not in fields:
            projects.add(root)
    if Path.cwd() not in projects:
        raise ValueError("Execute na raiz de um worktree do projeto.")
    return common / "agent-metrics" / "activities.json", projects


def unique_fields(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Campo repetido no cadastro.")
    return result


def registry(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_fields)
    except FileNotFoundError:
        return {}
    except (ValueError, RecursionError):
        raise ValueError("Cadastro ilegível. Verifique activities.json.") from None
    seen = set()
    for task, item in mapping(data).items():
        row = mapping(item)
        ids = row.get("sessions")
        if not (identifier(task) and label(row.get("title")) and timestamp(row.get("registered_at"))
                and row.get("category") in CATEGORIES and row.get("complexity") in COMPLEXITIES
                and isinstance(ids, list) and ids and all(map(identifier, ids))
                and len(set(ids)) == len(ids) and seen.isdisjoint(ids)):
            raise ValueError("Cadastro inválido ou com sessões repetidas.")
        if row.get("harness_version") is not None and not identifier(row["harness_version"]):
            raise ValueError("Versão de harness inválida.")
        seen.update(ids)
        if "evidence" in row:
            validate_evidence(row["evidence"])
        if "review" in row:
            validate_review(row["review"])
            if not timestamp(row["review"].get("updated_at")):
                raise ValueError("Data de avaliação inválida no cadastro.")
    if not isinstance(data, dict):
        raise ValueError("Cadastro inválido.")
    return data


@contextmanager
def edit_registry(path):
    path.parent.mkdir(exist_ok=True)
    lock = path.with_suffix(".lock")
    try:
        lock.touch(exist_ok=False)
    except FileExistsError:
        raise ValueError("Cadastro bloqueado. Verifique se há outra gravação em andamento.") from None
    try:
        data = registry(path)
        original = json.dumps(data, ensure_ascii=False, indent=2)
        yield data
        updated = json.dumps(data, ensure_ascii=False, indent=2)
        if updated == original:
            return
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
            temp = Path(tmp.name)
        try:
            temp.write_text(updated + "\n", encoding="utf-8")
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)
    finally:
        lock.unlink()


def associate(path, args, sid, commit):
    with edit_registry(path) as data:
        if args.command == "register":
            if args.task in data:
                raise ValueError("Atividade já cadastrada.")
            data[args.task] = dict(title=args.title, category=args.category, complexity=args.complexity,
                                   registered_at=datetime.now(timezone.utc).isoformat(), sessions=[])
            if args.harness:
                data[args.task]["harness_version"] = args.harness
            if commit:
                data[args.task]["reference_commit"] = commit
        if args.task not in data:
            raise ValueError("Atividade não encontrada.")
        if any(sid in row["sessions"] for row in data.values()):
            raise ValueError("Sessão já associada a uma atividade.")
        data[args.task]["sessions"].append(sid)
    print(f"Atividade {args.task} — sessão associada: {sid}")


def review_task(path, args):
    changes = {key: parse_field(key, vars(args)[key]) for key in REVIEW_FIELDS if key in vars(args)}
    if args.production_confirmed:
        changes["production_confirmed"] = {"yes": True, "no": False, "null": None}[args.production_confirmed]
    snapshot = None
    if not changes and not args.harness:
        if not sys.stdin.isatty():
            raise ValueError("Informe ao menos um campo de avaliação fora do terminal interativo.")
        snapshot = registry(path).get(args.task)
        if snapshot is None:
            raise ValueError("Atividade não encontrada.")
        changes = prompt_review(snapshot)
        if changes is None:
            print("Avaliação cancelada.")
            return
    with edit_registry(path) as data:
        if args.task not in data:
            raise ValueError("Atividade não encontrada.")
        row = data[args.task]
        if snapshot is not None and row != snapshot:
            raise ValueError("A atividade mudou durante a avaliação. Confira os dados e tente novamente.")
        if args.harness:
            row["harness_version"] = args.harness
        if changes:
            current = row.get("review", {})
            updated = {**EMPTY_REVIEW, **current, **changes}
            validate_review(updated)
            if updated != current:
                updated["updated_at"] = datetime.now(timezone.utc).isoformat()
                row["review"] = updated
            elif not args.harness:
                print("Avaliação sem alterações.")
                return
    print(f"Atividade {args.task} salva." if args.harness else f"Avaliação salva para {args.task}.")


@dataclass
class ActivitySummary:
    sessions: dict
    models: dict
    totals: dict
    ratio: float | None
    elapsed: timedelta | None
    overlap: str | None
    reconciliation: str
    total_status: str


def consolidate(row, directory, projects):
    sessions = {}
    summaries = []
    models = {}
    for sid in row["sessions"]:
        selected = select(directory, projects, sid)
        result = None
        if selected:
            path, meta = selected
            try:
                with path.open("rb") as stream:
                    if header(stream.readline(), projects) == meta:
                        result = collect(stream, meta[1])
                        result.version = meta[3]
            except OSError:
                pass
        sessions[sid] = result
        if result is None:
            continue
        summaries.append(result)
        for model, efforts in result.models.items():
            models.setdefault(model, set()).update(efforts)
    complete = len(summaries) == len(row["sessions"])
    totals = {}
    template = summaries[0] if summaries else collect([], None)
    for key in template.metrics:
        values = [s.metrics[key] for s in summaries]
        if complete and None not in values:
            totals[key] = sum(values[1:], values[0])
        else:
            totals[key] = None
    incoming = totals["Entrada"]
    ratio = totals["Entrada em cache"] / incoming if incoming and totals["Entrada sem cache"] is not None else None
    elapsed = overlap = None
    if complete and all(s.start and s.last and s.start <= s.last for s in summaries):
        intervals = sorted((s.start, s.last) for s in summaries)
        elapsed = max(end for _, end in intervals) - intervals[0][0]
        overlap = "sim" if any(b[0] < a[1] for a, b in zip(intervals, intervals[1:])) else "não"
    states = {s.reconciliation for s in summaries}
    status = "divergente" if "divergente" in states else "exata"
    if not complete or "inconclusiva" in states:
        status = "inconclusiva"
    valid = complete and all(s.state == "reconciliado" for s in summaries)
    return ActivitySummary(sessions, models, totals, ratio, elapsed, overlap, status,
                           "reconciliado" if valid else "inconclusivo")


def show(task, row, directory, projects):
    print("Atividade:", task)
    print("Título:", row["title"])
    print("Categoria:", row["category"])
    print("Complexidade:", row["complexity"])
    print("Harness:", row.get("harness_version") or NA)
    print("Commit de referência:", row.get("reference_commit") or NA)
    print("Registro (UTC):", row["registered_at"])
    print("Sessões:", len(row["sessions"]))
    print("Métricas calculadas a partir do estado atual das sessões.")
    summary = consolidate(row, directory, projects)
    for sid, result in summary.sessions.items():
        if result is None:
            print(sid, "— sessão ausente, ilegível ou fora do projeto")
        else:
            print(sid, "—", result.reconciliation,
                  "(em andamento ou incompleta)" if result.incomplete else "")
    models = summary.models
    print("Modelos e reasoning effort observados:")
    for model, efforts in models.items():
        print(f"  {model}: {', '.join(sorted(efforts))}")
    if not models:
        print(" ", NA)
    for key, value in summary.totals.items():
        print(key + ":", NA if value is None else value)
    print("Cache:", NA if summary.ratio is None else f"{summary.ratio:.2%}".replace(".", ","))
    print("Tempo cronológico:", NA if summary.elapsed is None else summary.elapsed)
    print("Sobreposição entre sessões:", summary.overlap or NA)
    print("Os tempos podem incluir esperas. A soma dos turnos inclui sobreposições.")
    print("Reconciliação principal:", summary.reconciliation)
    print("Estado do total:", summary.total_status)
    if row.get("evidence"):
        print("\nEvidência técnica declarada")
        for key, value in row["evidence"].items():
            print(key + ":", value)
    review = row.get("review", {})
    print("\nAvaliação humana")
    print_review(review)
    if review.get("production_confirmed") is not None:
        print("Confirmação humana em produção:", "sim" if review["production_confirmed"] else "não")
    print("Última avaliação (UTC):", review.get("updated_at", NA))
    print("O tempo humano pode coincidir com o tempo cronológico e a duração dos turnos. Não some os três.")


CSV_METRICS = {
    "turn_count": "Turnos", "user_message_count": "Mensagens do usuário",
    "tool_call_count": "Chamadas de ferramentas",
    "completed_turn_seconds": "Duração somada dos turnos concluídos",
    "input_tokens": "Entrada", "cached_input_tokens": "Entrada em cache",
    "uncached_input_tokens": "Entrada sem cache", "output_tokens": "Saída",
    "reasoning_tokens": "Reasoning", "total_tokens": "Total de tokens",
    "compaction_count": "Compactações", "compaction_tokens": "Total em compactações",
}
CSV_REVIEW = ("human_minutes", "human_interventions", "ci_attempts", "rework", "outcome", "acceptance_first_pass")
CSV_COLUMNS = (
    "schema_version", "exported_at_utc", "task_id", "title", "category", "complexity",
    "registered_at_utc", "reviewed_at_utc", "session_count", "models", "reasoning_efforts",
    "codex_versions", *CSV_METRICS, "elapsed_seconds", "session_overlap", "cache_percentage",
    *CSV_REVIEW, "reconciliation_status", "total_status", "data_completeness", "harness_version",
)


def csv_cell(value):
    if isinstance(value, bool):
        return "sim" if value else "não"
    if isinstance(value, timedelta):
        return f"{value.total_seconds():.6f}".rstrip("0").rstrip(".").replace(".", ",")
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def observed(values):
    return " | ".join(sorted(set(values) - {None, NA})) or None


def configuration(values):
    distinct = set(values) - {None, NA}
    return "Mista" if len(distinct) > 1 else next(iter(distinct), NA)


def snapshot(task, row, summary):
    review = row.get("review", EMPTY_REVIEW)
    sessions = summary.sessions.values()
    efforts = {effort for group in summary.models.values() for effort in group}
    values = {
        "task_id": task, "title": row["title"], "category": row["category"], "complexity": row["complexity"],
        "registered_at_utc": timestamp(row["registered_at"]).isoformat(),
        "reviewed_at_utc": timestamp(review["updated_at"]).isoformat() if "updated_at" in review else None,
        "session_count": len(summary.sessions), "models": observed(summary.models),
        "reasoning_efforts": observed(efforts), "codex_versions": observed(s.version for s in sessions if s),
        **{key: summary.totals[name] for key, name in CSV_METRICS.items()},
        "elapsed_seconds": summary.elapsed, "session_overlap": summary.overlap,
        "cache_ratio": summary.ratio,
        **{key: review.get(key) for key in CSV_REVIEW},
        "reconciliation_status": summary.reconciliation, "total_status": summary.total_status,
    }
    incomplete = (
        None in values.values() or review["outcome"] == "pending" or row["complexity"] == "unknown"
        or summary.reconciliation != "exata" or summary.total_status != "reconciliado"
        or NA in summary.models or NA in efforts
        or any(not s or s.incomplete or not s.version or not s.models for s in sessions)
    )
    values["data_completeness"] = "incompleta" if incomplete else "completa"
    values["harness_version"] = row.get("harness_version")
    values["model"] = configuration(summary.models)
    values["reasoning"] = configuration(efforts)
    values["harness"] = values["harness_version"] or "Sem versão"
    return values


def snapshots(data, args, directory, projects):
    for task, row in sorted(data.items()):
        outcome = row.get("review", EMPTY_REVIEW)["outcome"]
        if ((args.task and task != args.task) or (args.category and row["category"] != args.category)
                or (args.complexity and row["complexity"] != args.complexity)
                or (args.outcome and outcome != args.outcome)):
            continue
        yield snapshot(task, row, consolidate(row, directory, projects))


def export_csv(data, args, directory, projects):
    now = datetime.now(timezone.utc)
    output = args.output or Path("local/agent-metrics/exports") / f"metrics-{now:%Y%m%dT%H%M%S%fZ}.csv"
    columns = CSV_COLUMNS
    if args.include_evidence:
        columns += (*EVIDENCE_FIELDS, "production_confirmed")
    if args.include_notes:
        print("Aviso de privacidade: as observações podem conter dados sensíveis. Revise o arquivo antes de compartilhar.")
        columns += ("notes",)
    count = incomplete = 0
    try:
        output.parent.mkdir(parents=True, exist_ok=True)
        stream = output.open("x", encoding="utf-8-sig", newline="")
    except FileExistsError:
        raise ValueError("O destino já existe. Escolha outro arquivo com --output.") from None
    except OSError:
        raise ValueError("Não foi possível criar o CSV. Verifique o destino e as permissões.") from None
    try:
        with stream:
            writer = csv.DictWriter(stream, fieldnames=columns, delimiter=";")
            writer.writeheader()
            for values in snapshots(data, args, directory, projects):
                task = values["task_id"]
                if args.include_evidence:
                    values.update({k: data[task].get("evidence", {}).get(k) for k in EVIDENCE_FIELDS})
                    values["production_confirmed"] = data[task].get("review", {}).get("production_confirmed")
                ratio = values["cache_ratio"]
                values.update(schema_version=1, exported_at_utc=now.isoformat(),
                              cache_percentage=None if ratio is None else f"{ratio * 100:.2f}".replace(".", ","))
                if args.include_notes:
                    values["notes"] = data[task].get("review", {}).get("notes")
                writer.writerow({key: csv_cell(values[key]) for key in columns})
                count += 1
                incomplete += values["data_completeness"] == "incompleta"
                status, total = values["reconciliation_status"], values["total_status"]
                if status != "exata" or total != "reconciliado":
                    print(f"Aviso {task} — reconciliação {status}, total {total}.")
    except BaseException:
        output.unlink(missing_ok=True)
        raise
    print("Arquivo:", output.absolute())
    print("Atividades exportadas:", count)
    print("Dados incompletos:", incomplete)


def known(rows, key):
    return [row[key] for row in rows if row[key] is not None]


def total(rows, key):
    values = known(rows, key)
    return sum(values) if len(values) == len(rows) else NA


def rate(n, d):
    percent = f"{n / d:.2%}".replace(".", ",") if d else NA
    return f"{percent} ({n}/{d})"


def acceptance(rows):
    counts = Counter(row["outcome"] for row in rows)
    return rate(counts["accepted"], counts["accepted"] + counts["rejected"])


def number(value):
    return f"{value:.2f}".rstrip("0").rstrip(".").replace(".", ",")


def minutes(value):
    return f"{number(value)} min"


def effort(rows):
    closed = [r for r in rows if r["outcome"] in ("accepted", "rejected", "interrupted")]
    times = known(closed, "human_minutes")
    accepted = sum(r["outcome"] == "accepted" for r in closed)
    if len(times) != len(closed) or not accepted:
        return NA
    return minutes(sum(times) / accepted)


def statistics_line(title, rows, key, formatter=number, include_total=True):
    values = known(rows, key)
    if key == "completed_turn_seconds":
        values = [duration.total_seconds() for duration in values]
    parts = []
    if include_total:
        parts.append("total " + (formatter(sum(values)) if values else NA))
    for name, fn in (("média", mean), ("mediana", median)):
        parts.append(name + " " + (formatter(fn(values)) if values else NA))
    parts.append(f"cobertura {len(values)}/{len(rows)}")
    print(title + ":", " | ".join(parts))


def report_groups(rows, field):
    groups = defaultdict(list)
    for row in rows:
        groups[row[field]].append(row)
    table([field, "N", "Aceite final", "Esforço/aceita", "Tokens", "Parciais"],
          [(name, len(group), acceptance(group), effort(group), total(group, "total_tokens"),
            sum(r["data_completeness"] == "incompleta" for r in group))
           for name, group in sorted(groups.items())])
    if any(len(group) < 5 for group in groups.values()):
        print("Amostra pequena nos grupos com N < 5. Resultados apenas descritivos.")


def report(rows, group_by):
    if not rows:
        print("Nenhuma atividade para os filtros selecionados.")
        return
    n = len(rows)
    counts = Counter(r["outcome"] for r in rows)
    accepted = [r for r in rows if r["outcome"] == "accepted"]
    print("Volume")
    print(f"Atividades: {n} | Sessões: {total(rows, 'session_count')} | Turnos: {total(rows, 'turn_count')}")
    print(f"Aceitas: {counts['accepted']} | Pendentes: {counts['pending']} | Rejeitadas: {counts['rejected']}")
    print(f"Bloqueadas: {counts['blocked']} | Interrompidas: {counts['interrupted']}")

    print("\nQualidade")
    print("Aceite final:", acceptance(rows))
    for title, key in (("Primeira entrega", "acceptance_first_pass"), ("Retrabalho", "rework")):
        values = known(rows, key)
        print(f"{title}: {rate(sum(values), len(values))} | cobertura {len(values)}/{n}")
    corrections = known(accepted, "human_interventions")
    print(f"Sem intervenção: {rate(corrections.count(0), len(corrections))} | cobertura {len(corrections)}/{len(accepted)}")
    statistics_line("CI", rows, "ci_attempts")

    print("\nSupervisão humana")
    times = known(rows, "human_minutes")
    print(f"Tempo humano conhecido: {minutes(sum(times)) if times else NA} | cobertura {len(times)}/{n}")
    statistics_line("Aceitas", accepted, "human_minutes", minutes, include_total=False)
    statistics_line("Intervenções", rows, "human_interventions")
    per_delivery = effort(rows)
    print("Esforço por entrega aceita:", per_delivery)
    if per_delivery == NA:
        print("É preciso ter um aceite e tempo informado em todas as tentativas encerradas.")

    print("\nConsumo")
    print("Por atividade, somente valores conhecidos. Turnos concluídos podem incluir esperas.")
    statistics_line("Duração dos turnos", rows, "completed_turn_seconds", lambda s: str(timedelta(seconds=s)))
    statistics_line("Chamadas de ferramentas", rows, "tool_call_count")
    print(f"Entrada: {total(rows, 'input_tokens')} | Em cache: {total(rows, 'cached_input_tokens')} | "
          f"Sem cache: {total(rows, 'uncached_input_tokens')}")
    print(f"Saída: {total(rows, 'output_tokens')} | Reasoning: {total(rows, 'reasoning_tokens')} | "
          f"Total de tokens: {total(rows, 'total_tokens')}")
    incoming, cached = total(rows, "input_tokens"), total(rows, "cached_input_tokens")
    cache = NA if NA in (incoming, cached, total(rows, "uncached_input_tokens")) else rate(cached, incoming)
    print("Cache ponderado:", cache)
    print(f"Compactações: {total(rows, 'compaction_count')} | Tokens em compactações: {total(rows, 'compaction_tokens')}")

    print("\nQualidade da telemetria")
    complete = sum(r["data_completeness"] == "completa" for r in rows)
    states = Counter(r["reconciliation_status"] for r in rows)
    print(f"Completas: {complete} | Parciais: {n - complete} | Sem avaliação: {n - len(known(rows, 'reviewed_at_utc'))}")
    print(f"Divergentes: {states['divergente']} | Inconclusivas: {states['inconclusiva']}")
    if n != complete:
        print("Dados parciais. Confira as coberturas e a reconciliação em show antes de comparar.")
    if group_by:
        report_groups(rows, group_by)
    elif n < 5:
        print("Amostra pequena (N < 5). Resultados apenas descritivos.")


def main():
    if sys.platform == "win32":
        for stream in (sys.stdout, sys.stderr):
            if not stream.isatty():
                stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("inspect", "register", "attach", "show", "list", "review", "export", "report", "evidence"):
        cmd = commands.add_parser(name)
        if name == "export":
            cmd.add_argument("--include-evidence", action="store_true", help="Incluir evidência técnica e confirmação humana")
            cmd.add_argument("--format", required=True, choices=["csv"])
            cmd.add_argument("--output", type=Path)
            cmd.add_argument("--include-notes", action="store_true", help="Incluir observações privadas")
        if name == "report":
            cmd.add_argument("--group-by", choices=("category", "complexity", "model", "harness", "reasoning"))
        if name in ("register", "review"):
            cmd.add_argument("--harness", help="Versão experimental definida pelo responsável, como H0")
        if name in ("report", "export"):
            cmd.add_argument("--task")
            cmd.add_argument("--category", choices=CATEGORIES)
            cmd.add_argument("--complexity", choices=COMPLEXITIES)
            cmd.add_argument("--outcome", choices=OUTCOMES)
        if name == "inspect":
            cmd.add_argument("--turns", action="store_true", help="Detalhar turnos e reconciliar tokens")
        if name in ("register", "attach", "show", "review", "evidence"):
            cmd.add_argument("--task", required=True)
        if name == "evidence":
            cmd.description = "Evidência técnica opcional. Use null para remover um campo."
            cmd.epilog = PRIVACY
            hint = {int: "inteiro não negativo", bool: "yes/no", "slug": "código genérico em letras minúsculas e hífens"}
            for key, kind in EVIDENCE_FIELDS.items():
                cmd.add_argument("--" + key.replace("_", "-"), default=argparse.SUPPRESS,
                                 help="/".join(kind) if isinstance(kind, tuple) else hint[kind])
        if name == "review":
            cmd.add_argument("--production-confirmed", choices=("yes", "no", "null"), help="Somente por relato humano em produção")
            cmd.description = "Sem campos, abre o formulário no terminal. Use null para limpar campos opcionais."
            cmd.epilog = PRIVACY
            for key, (flag, title, hint) in REVIEW_FIELDS.items():
                cmd.add_argument(flag, dest=key, default=argparse.SUPPRESS, help=f"{title} ({hint})")
        if name == "register":
            cmd.add_argument("--title", required=True)
            cmd.add_argument("--category", required=True, choices=CATEGORIES)
            cmd.add_argument("--complexity", required=True, choices=COMPLEXITIES)
        if name in ("inspect", "register", "attach"):
            group = cmd.add_mutually_exclusive_group(required=True)
            group.add_argument("--latest", action="store_true", help="Sessão principal mais recente pelo início")
            group.add_argument("--session", metavar="ID")
    args = parser.parse_args()
    if any(value is not None and not identifier(value)
           for value in (getattr(args, "session", None), getattr(args, "task", None), getattr(args, "harness", None))):
        parser.error("Identificador inválido.")
    if args.command == "register" and (not label(args.title) or not args.title.strip()):
        parser.error("Título inválido.")
    directory = Path(os.getenv("CODEX_HOME") or Path.home() / ".codex").expanduser() / "sessions"
    projects = {Path.cwd()}
    try:
        if args.command != "inspect":
            path, projects = repository()
            if args.command == "evidence":
                record_evidence(path, args)
                return
            if args.command == "report":
                report(list(snapshots(registry(path), args, directory, projects)), args.group_by)
                return
            if args.command == "export":
                export_csv(registry(path), args, directory, projects)
                return
            if args.command == "review":
                review_task(path, args)
                return
            if args.command in ("list", "show"):
                data = registry(path)
                if args.command == "list":
                    for task, row in sorted(data.items()):
                        review = row.get("review", {})
                        print(task, row["title"], row["category"], row["complexity"],
                              "Harness:", row.get("harness_version") or NA,
                              row["registered_at"], "Sessões:", len(row["sessions"]),
                              "Resultado:", formatted(review, "outcome"),
                              "Tempo humano ativo:", formatted(review, "human_minutes"))
                    if not data:
                        print("Nenhuma atividade cadastrada.")
                elif args.task in data:
                    show(args.task, data[args.task], directory, projects)
                else:
                    parser.error("Atividade não encontrada.")
                return
        selected = select(directory, projects, args.session)
        if not selected:
            parser.error("Nenhuma sessão legível encontrada para o projeto atual.")
        rollout, meta = selected
        with rollout.open("rb") as stream:
            if header(stream.readline(), projects) != meta:
                parser.error("A sessão mudou durante a leitura.")
            sid, start, branch, version, commit = meta
            if args.command != "inspect":
                if not identifier(sid):
                    parser.error("Identificador de sessão inválido.")
                associate(path, args, sid, commit)
                return
            print("Session ID:", sid)
            print("Diretório do projeto:", Path.cwd())
            print("Branch inicial:", branch or NA)
            print("Codex:", version or NA)
            collect(stream, start, display=True, show_turns=args.turns)
    except subprocess.CalledProcessError:
        sys.exit("Não foi possível identificar o repositório Git.")
    except ValueError as exc:
        parser.error(str(exc))
    except OSError:
        sys.exit("Falha ao acessar os registros locais ou o cadastro de atividades.")


if __name__ == "__main__":
    main()
