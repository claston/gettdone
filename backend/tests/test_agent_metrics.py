import csv
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "agent_metrics.py"
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "agent_metrics"


def fixture_rows(name):
    return [json.loads(line) for line in (FIXTURES / f"{name}.jsonl").read_text(encoding="utf-8").splitlines()]


def record(second, kind, **payload):
    return {"timestamp": f"2026-12-14T12:00:{second:02d}Z", "type": kind, "payload": payload}


def event(second, name, **payload):
    return record(second, "event_msg", type=name, **payload)


def session(root, rows, sid="abc", cwd=None, start=0):
    directory = root / "sessions" / "2026" / "12" / "14"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"rollout-{start}-{sid}.jsonl"
    header = record(start, "session_meta", id=sid, cwd=str(cwd or root),
                    git={"branch": "feat/one"}, cli_version="0.171")
    path.write_text("".join(json.dumps(r) + "\n" for r in [header, *rows]), encoding="utf-8")
    return path


def inspect(root, *args, success=True):
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "inspect", *(args or ["--latest"])],
        cwd=root, env={**os.environ, "CODEX_HOME": str(root), "PYTHONIOENCODING": "utf-8"},
        capture_output=True, encoding="utf-8",
    )
    assert (result.returncode == 0) == success, result.stderr
    assert "PRIVATE" not in result.stdout + result.stderr
    return result.stdout


def test_turns_models_and_cumulative_usage(tmp_path):
    tokens = dict(input_tokens=100, cached_input_tokens=75, output_tokens=20,
                  reasoning_output_tokens=5, total_tokens=120)
    rows = []
    for n, model, effort in [(1, "model-a", "low"), (2, "model-b", "high")]:
        start = n * 10
        total = {k: v * n for k, v in tokens.items()}
        rows.extend([
            event(start, "task_started", turn_id=str(n)),
            record(start, "turn_context", model=model, effort=effort),
            event(start, "user_message", client_id=str(n), message="PRIVATE"),
            record(start, "response_item", type="custom_tool_call", call_id=str(n), input="PRIVATE"),
            record(start, "response_item", type="custom_tool_call_output", output="PRIVATE"),
            record(start, "token_usage_record", response_id=str(n), usage=tokens,
                   turn_token_usage=tokens, thread_token_usage=total),
            event(start, "token_count", info={"total_token_usage": total}),
            event(start + 2, "task_complete", turn_id=str(n), duration_ms=1500),
        ])
    session(tmp_path, rows + rows)
    out = inspect(tmp_path, "--session", "abc")
    for expected in ["Session ID: abc", "Branch inicial: feat/one", "Codex: 0.171",
                     "model-a: low", "model-b: high", "Turnos: 2", "Mensagens do usuário: 2",
                     "Chamadas de ferramentas: 2", "Tempo decorrido: 0:00:22",
                     "Duração somada dos turnos concluídos: 0:00:03", "Entrada: 200",
                     "Entrada em cache: 150", "Entrada sem cache: 50", "Saída: 40",
                     "Reasoning: 10", "Total de tokens: 240", "Cache: 75,00%"]:
        assert expected in out


def test_partial_line_missing_fields_and_open_turn(tmp_path):
    path = session(tmp_path, [event(1, "task_started", turn_id="a"),
                              event(2, "token_count", info={"total_token_usage": {"input_tokens": 0}})])
    with path.open("ab") as stream:
        stream.write(b'{"PRIVATE":"\xc3')
    out = inspect(tmp_path)
    assert "em andamento ou incompleta" in out
    assert "Entrada: 0" in out and "Saída: indisponível" in out
    assert "Cache: indisponível" in out and "linha" in out


def test_latest_and_explicit_id_are_project_scoped(tmp_path):
    session(tmp_path, [], sid="old")
    session(tmp_path, [], sid="new", start=2)
    session(tmp_path, [], sid="PRIVATE", start=3, cwd=tmp_path / "other")
    child = session(tmp_path, [], sid="child", start=4)
    meta = json.loads(child.read_text(encoding="utf-8"))
    meta["payload"]["source"] = {"subagent": {"other": "review"}}
    child.write_text(json.dumps(meta), encoding="utf-8")
    assert "Session ID: new" in inspect(tmp_path)
    assert "Session ID: child" in inspect(tmp_path, "--session", "child")
    inspect(tmp_path, "--session", "PRIVATE", success=False)
    inspect(tmp_path, "--session", "*", success=False)


def test_incremental_only_and_repeated_response(tmp_path):
    rows = [record(n, "token_usage_record", response_id=rid, usage={"total_tokens": 10})
            for n, rid in enumerate(["a", "a", "b"])]
    session(tmp_path, rows)
    assert "Total de tokens: 20" in inspect(tmp_path)


def test_turn_snapshots_and_missing_duration(tmp_path):
    session(tmp_path, [record(n, "token_usage_record", turn_id=tid,
                             turn_token_usage={"total_tokens": n})
                       for n, tid in [(1, "a"), (2, "a"), (3, "b")]]
            + [event(4, "task_complete", turn_id="b")])
    out = inspect(tmp_path)
    assert "Total de tokens: 5" in out
    assert "Duração somada dos turnos concluídos: indisponível" in out


def test_legacy_snapshot_replayed_after_newer_event(tmp_path):
    first = event(2, "token_count", info={"total_token_usage": {"total_tokens": 8}})
    session(tmp_path, [event(1, "task_started"), first,
                       event(3, "token_count", info={"total_token_usage": {"total_tokens": 15}}),
                       first, event(5, "task_complete")])
    out = inspect(tmp_path)
    assert "Total de tokens: 15" in out
    assert "Duração somada dos turnos concluídos: 0:00:04" in out


def test_missing_header_fields_and_no_usage(tmp_path):
    path = session(tmp_path, [])
    path.write_text(json.dumps(record(0, "session_meta", id="abc", cwd=str(tmp_path))),
                    encoding="utf-8")
    out = inspect(tmp_path)
    for field in ["Codex", "Branch inicial", "Total de tokens", "Turnos"]:
        assert f"{field}: indisponível" in out


def usage(n, turn, total, session_total):
    return record(n, "token_usage_record", turn_id=turn, response_id=f"r{n}",
                  turn_token_usage={"total_tokens": total},
                  thread_token_usage={"total_tokens": session_total})


def test_turn_tables_preserve_summary_and_reconcile(tmp_path):
    rows = []
    for n, model, effort in [(1, "alpha", "low"), (2, "beta", "high")]:
        tid = f"turn-{n}"
        t = n * 10
        snapshot = usage(t + 2, tid, 12, n * 12)
        snapshot["payload"]["turn_token_usage"].update(
            input_tokens=10, cached_input_tokens=8, output_tokens=2, reasoning_output_tokens=1)
        call = record(t, "response_item", type="function_call", call_id=tid, arguments="PRIVATE")
        rows.extend([event(t, "task_started", turn_id=tid),
                     record(t, "turn_context", turn_id=tid, model=model, effort=effort),
                     call, call, usage(t + 1, tid, 5, n * 12 - 7), snapshot, snapshot,
                     event(t + 3, "task_complete", turn_id=tid)])
    session(tmp_path, rows)
    plain = inspect(tmp_path)
    out = inspect(tmp_path, "--latest", "--turns")
    assert out == inspect(tmp_path, "--session", "abc", "--turns")
    assert out.startswith(plain) and "Reconciliação" not in plain
    flat = " ".join(out.split())
    assert "1 turn-1 alpha low" in flat and "2 turn-2 beta high" in flat
    assert "0:00:03 concluído 1" in flat
    assert "1 10 8 2 80,00% 2 1 12" in flat
    assert "Total nos turnos: 24" in out and "Diferença: 0" in out
    assert "Reconciliação: exata" in out


def test_divergence_and_incremental_fallback(tmp_path):
    piece = record(2, "token_usage_record", turn_id="a", response_id="abc",
                   usage={"total_tokens": 7}, thread_token_usage={"total_tokens": 10})
    session(tmp_path, [event(1, "task_started", turn_id="a"), piece, piece,
                       event(3, "task_complete", turn_id="a")])
    out = inspect(tmp_path, "--latest", "--turns")
    assert "Total nos turnos: 7" in out and "Diferença: 3" in out
    assert "Reconciliação: divergente" in out


def test_aborted_open_and_unassigned_events(tmp_path):
    session(tmp_path, [event(1, "task_started", turn_id="a"),
                       event(2, "turn_aborted", turn_id="a"),
                       event(3, "task_started", turn_id="b"),
                       event(4, "task_started", turn_id="c"),
                       record(5, "response_item", type="function_call", call_id="x"),
                       usage(6, None, 20, 20)])
    out = inspect(tmp_path, "--latest", "--turns")
    assert "interrompido" in out and "em andamento" in out
    assert "Total nos turnos: indisponível" in out
    assert "Reconciliação: inconclusiva" in out and "sem associação" in out


def test_missing_independent_session_total_and_truncation(tmp_path):
    path = session(tmp_path, [event(1, "task_started", turn_id="a"),
                              record(2, "token_usage_record", turn_id="a",
                                     turn_token_usage={"total_tokens": 0}),
                              event(3, "task_complete", turn_id="a")])
    out = inspect(tmp_path, "--latest", "--turns")
    assert "Total nos turnos: 0" in out and "Reconciliação: inconclusiva" in out
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(usage(4, "a", 0, 0)) + "\n{")
    assert "Reconciliação: inconclusiva" in inspect(tmp_path, "--latest", "--turns")


def test_open_turn_balanced_so_far_and_changed_model(tmp_path):
    session(tmp_path, [event(1, "task_started", turn_id="t"),
                       record(2, "turn_context", model="first", effort="low"),
                       record(3, "turn_context", model="second", effort="medium"),
                       usage(4, "t", 9, 9)])
    out = " ".join(inspect(tmp_path, "--latest", "--turns").split())
    assert "1 t first low" in out and "1 second medium" in out
    assert "Diferença: 0 Reconciliação: inconclusiva" in out


def test_partial_snapshot_followed_by_unusable_record(tmp_path):
    session(tmp_path, [event(1, "task_started", turn_id="t"), usage(2, "t", 8, 8),
                       record(3, "token_usage_record", turn_id="t",
                              thread_token_usage={"total_tokens": 10}),
                       event(4, "task_complete", turn_id="t")])
    out = inspect(tmp_path, "--latest", "--turns")
    assert "Reconciliação: inconclusiva" in out
    assert "Diferença: 2" in out


def test_compaction_keeps_primary_total_and_separate_alternative(tmp_path):
    session(tmp_path, fixture_rows("one_compaction"))
    out = inspect(tmp_path, "--latest", "--turns")
    assert "Total de tokens: 135" in out
    assert "Soma incremental deduplicada: 135" in out
    assert "Total thread_token_usage: 135" in out
    assert "Total token_count.total_token_usage: 100" in out
    assert "Diferença thread - token_count: 35" in out
    assert "Compactações: 1" in out
    assert "Total em compactações: 35" in out
    assert "Entrada em cache nas compactações: 20" in out
    assert "Entrada sem cache nas compactações: 10" in out
    assert "Saída nas compactações: 5" in out
    assert "Reconciliação principal: exata" in out
    assert "Estado do total: reconciliado" in out


def test_user_message_representations_are_deduplicated_without_context_messages(tmp_path):
    session(tmp_path, fixture_rows("user_messages"))
    assert "Mensagens do usuário: 2" in inspect(tmp_path)


@pytest.mark.parametrize("fixture,total,compactions,compaction_total,alternative_gap", [
    ("no_compaction", 23, 0, 0, 0),
    ("multiple_compactions", 26, 2, 16, 16),
])
def test_synthetic_compaction_matrix(tmp_path, fixture, total, compactions, compaction_total, alternative_gap):
    session(tmp_path, fixture_rows(fixture))
    out = inspect(tmp_path, "--latest", "--turns")
    assert f"Total de tokens: {total}" in out
    assert f"Soma incremental deduplicada: {total}" in out
    assert f"Compactações: {compactions}" in out
    assert f"Total em compactações: {compaction_total}" in out
    assert f"Diferença thread - token_count: {alternative_gap}" in out
    assert "Reconciliação principal: exata" in out


def test_alternative_source_can_be_outdated_without_replacing_thread(tmp_path):
    session(tmp_path, fixture_rows("alternative_outdated"))
    out = inspect(tmp_path, "--latest", "--turns")
    assert "Total de tokens: 15" in out
    assert "Total token_count.total_token_usage: 10" in out
    assert "Fonte alternativa desatualizada: sim" in out
    assert "Reconciliação principal: exata" in out


def test_incomplete_main_source_falls_back_to_final_turns_with_uncertainty(tmp_path):
    session(tmp_path, fixture_rows("primary_incomplete"))
    out = inspect(tmp_path, "--latest", "--turns")
    assert "Fonte dos tokens: turn_token_usage (cobertura incerta)" in out
    assert "Total de tokens: 15" in out
    assert "Total thread_token_usage: 10" in out
    assert "Reconciliação principal: inconclusiva" in out
    assert "Estado do total: inconclusivo" in out


def test_legitimate_primary_divergence_does_not_claim_a_correct_total(tmp_path):
    session(tmp_path, fixture_rows("legitimate_divergence"))
    out = inspect(tmp_path, "--latest", "--turns")
    assert "Diferença thread - turnos: 1" in out
    assert "Reconciliação principal: divergente" in out
    assert "Estado do total: inconclusivo" in out


def test_duplicate_usage_record_is_not_counted_twice(tmp_path):
    session(tmp_path, fixture_rows("duplicate_usage"))
    out = inspect(tmp_path, "--latest", "--turns")
    assert "Soma incremental deduplicada: 10" in out
    assert "Soma dos acumulados finais dos turnos: 10" in out
    assert "Reconciliação principal: exata" in out


@pytest.mark.parametrize("fixture,count", [
    ("traditional_message", 1), ("item_message", 2),
    ("context_user", 0),
])
def test_human_message_formats_exclude_context(tmp_path, fixture, count):
    session(tmp_path, fixture_rows(fixture))
    assert f"Mensagens do usuário: {count}" in inspect(tmp_path)


def test_legacy_partial_session_labels_uncertain_message_and_token_sources(tmp_path):
    session(tmp_path, fixture_rows("legacy_partial"))
    out = inspect(tmp_path, "--latest", "--turns")
    assert "Fonte dos tokens: token_count.total_token_usage (fonte alternativa)" in out
    assert "Total de tokens: 8" in out
    assert "Mensagens do usuário: indisponível" in out
    assert "mensagem humana sem identificador" in out
    assert "Reconciliação principal: inconclusiva" in out


@pytest.fixture
def repo(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    yield tmp_path
    # Git marks loose objects read-only, which prevents runner cleanup on Windows.
    if sys.platform == "win32":
        for obj in (tmp_path / ".git/objects").glob("??/*"):
            if obj.is_file():
                obj.chmod(0o600)


def activity(root, *args, success=True, answers=None):
    command = [sys.executable, str(SCRIPT)]
    if answers is not None:
        command = [sys.executable, "-c",
                   "import runpy,sys; sys.stdin.isatty=lambda: True; sys.argv.pop(0); "
                   "runpy.run_path(sys.argv[0], run_name='__main__')", str(SCRIPT)]
    result = subprocess.run(
        [*command, *args], cwd=root, input=answers or "",
        env={**os.environ, "CODEX_HOME": str(root)}, capture_output=True, encoding="utf-8",
    )
    assert (result.returncode == 0) == success, result.stderr
    assert "PRIVATE" not in result.stdout + result.stderr
    assert "Traceback" not in result.stderr
    return result.stdout


def register(root, task="EXP-001", *selection, success=True):
    return activity(root, "register", "--task", task, "--title", "Investigação sintética",
                    "--category", "parser", "--complexity", "high",
                    *(selection or ["--latest"]), success=success)


def activity_rows(model, incoming, cached):
    usage = dict(input_tokens=incoming, cached_input_tokens=cached, output_tokens=10,
                 reasoning_output_tokens=3, total_tokens=incoming + 10)
    return [
        event(2, "task_started", turn_id="t"),
        record(2, "turn_context", turn_id="t", model=model, effort="high"),
        event(3, "user_message", client_id="m", message="PRIVATE"),
        record(3, "response_item", type="function_call", call_id="c", arguments="PRIVATE"),
        record(4, "token_usage_record", turn_id="t", response_id="r", usage=usage,
               turn_token_usage=usage, thread_token_usage=usage),
        event(5, "task_complete", turn_id="t"),
    ]


def test_activity_live_metrics_and_storage(repo):
    session(repo, activity_rows("first", 100, 50))
    register(repo)
    path = session(repo, activity_rows("second", 900, 0), "def", start=1)
    activity(repo, "attach", "--task", "EXP-001", "--session", "def")
    assert "Investigação sintética" in activity(repo, "list")
    registry = repo / ".git/agent-metrics/activities.json"
    saved = registry.read_text(encoding="utf-8")
    assert "PRIVATE" not in saved and "tokens" not in saved
    assert json.loads(saved)["EXP-001"]["sessions"] == ["abc", "def"]
    out = activity(repo, "show", "--task", "EXP-001")
    for expected in ["Sessões: 2", "first: high", "second: high", "Turnos: 2",
                     "Mensagens do usuário: 2", "Chamadas de ferramentas: 2",
                     "Entrada: 1000", "Entrada em cache: 50", "Entrada sem cache: 950",
                     "Saída: 20", "Reasoning: 6", "Total de tokens: 1020", "Cache: 5,00%",
                     "Reconciliação principal: exata", "Sobreposição entre sessões: sim",
                     "Tempo cronológico: 0:00:05", "turnos concluídos: 0:00:06"]:
        assert expected in out
    path.unlink()
    out = activity(repo, "show", "--task", "EXP-001")
    assert "def" in out and "Total de tokens: indisponível" in out
    assert "Reconciliação principal: inconclusiva" in out


def test_activity_ownership_and_project(repo):
    session(repo, [], "other", cwd=repo / "other")
    register(repo, "A", "--session", "other", success=False)
    register(repo, "A", "--session", "missing", success=False)
    session(repo, fixture_rows("no_compaction"))
    register(repo, "A")
    register(repo, "B", success=False)
    session(repo, [event(1, "task_started", turn_id="t")], "def", start=1)
    register(repo, "A", success=False)
    register(repo, "B")
    for task in ("A", "B"):
        activity(repo, "attach", "--task", task, "--session", "abc", success=False)
    out = activity(repo, "show", "--task", "B")
    assert "Entrada: indisponível" in out and "Reconciliação principal: inconclusiva" in out
    assert "turnos concluídos: indisponível" in out


def test_activity_shared_worktrees(repo):
    def git(*args):
        subprocess.run(["git", *args], cwd=repo, check=True)
    git("-c", "user.name=Test", "-c", "user.email=test@example.org",
        "commit", "--allow-empty", "-qm", "initial")
    linked = repo / "linked"
    git("worktree", "add", "--detach", str(linked))
    session(repo, fixture_rows("no_compaction"), cwd=linked)
    register(repo)
    assert "EXP-001" in activity(linked, "list")
    assert "Commit de referência: indisponível" in activity(linked, "show", "--task", "EXP-001")
    inspect(repo, "--latest", success=False)


def test_registry_fails_closed(repo):
    session(repo, fixture_rows("no_compaction"))
    register(repo)
    path = repo / ".git/agent-metrics/activities.json"
    lock = path.with_suffix(".lock")
    lock.touch()
    saved = path.read_bytes()
    session(repo, [], "new", start=1)
    register(repo, "B", success=False)
    assert lock.exists() and saved == path.read_bytes()
    lock.unlink()
    path.write_bytes(b"{")
    register(repo, "B", success=False)
    assert path.read_bytes() == b"{"


def test_activity_preserves_uncertainty_and_refreshes(repo):
    session(repo, fixture_rows("legitimate_divergence"))
    register(repo)
    out = activity(repo, "show", "--task", "EXP-001")
    assert "Reconciliação principal: divergente" in out
    session(repo, [], "empty", start=1)
    activity(repo, "attach", "--task", "EXP-001", "--latest")
    out = activity(repo, "show", "--task", "EXP-001")
    assert "Reconciliação principal: inconclusiva" in out
    assert "Total de tokens: indisponível" in out
    session(repo, fixture_rows("one_compaction"), "empty", start=1)
    out = activity(repo, "show", "--task", "EXP-001")
    assert "Compactações: 1" in out
    assert "Reconciliação principal: divergente" in out


@pytest.fixture
def review_path(repo):
    session(repo, activity_rows("demo", 90, 10))
    register(repo, "DEMO")
    return repo / ".git/agent-metrics/activities.json"


REVIEW = ("review", "--task", "DEMO")


def test_optional_financial_evidence_is_separate_from_human_review(repo, review_path):
    def row():
        return json.loads(review_path.read_text(encoding="utf-8"))["DEMO"]

    original = row()
    command = ("evidence", "--task", "DEMO")
    activity(repo, *command, "--mechanism", "sinal", "--equivalence", "E4", "--minutes-e4", "0",
             "--early-review", "yes", "--findings", "2", "--intervention", "direct")
    assert "review" not in row()
    assert row()["evidence"]["minutes_e4"] == 0
    assert "minutes_e5" not in row()["evidence"]
    assert original.items() <= row().items()
    activity(repo, *command, "--original", "validated", "--equivalence", "E5", "--recovery", "partial")
    assert "review" not in row()
    assert "E5" in activity(repo, "show", "--task", "DEMO")
    activity(repo, *REVIEW, "--production-confirmed", "yes")
    activity(repo, *REVIEW, "--human-minutes", "1")
    assert row()["review"]["production_confirmed"] is True
    assert row()["evidence"]["findings"] == 2
    activity(repo, *EXPORT, "--output", "default.csv")
    assert "equivalence" not in read_csv(repo / "default.csv")[0]
    activity(repo, *EXPORT, "--include-evidence", "--output", "extended.csv")
    exported, = read_csv(repo / "extended.csv")
    assert (exported["minutes_e4"], exported["minutes_e5"], exported["production_confirmed"]) == ("0", "", "sim")
    assert (exported["equivalence"], exported["recovery"]) == ("E5", "partial")
    activity(repo, *command, "--minutes-e4", "null")
    activity(repo, *REVIEW, "--production-confirmed", "null")
    assert "minutes_e4" not in row()["evidence"]
    assert row()["review"]["production_confirmed"] is None
    assert row()["evidence"]["equivalence"] == "E5"


def test_invalid_or_missing_evidence_cannot_manufacture_validation(repo, review_path):
    saved = review_path.read_bytes()
    activity(repo, *EXPORT, "--include-evidence", "--output", "legacy.csv")
    legacy, = read_csv(repo / "legacy.csv")
    assert legacy["production_confirmed"] == legacy["equivalence"] == ""
    for args in ((), ("--equivalence", "E5"), ("--equivalence", "E6"), ("--mechanism", "arquivo.pdf"),
                 ("--minutes-e4", "-1"), ("--minutes-e5", "3"), ("--recovery", "full", "--original", "unavailable"),
                 ("--equivalence", "E5", "--original", "validated", "--intervention", "containment"),
                 ("--early-review", "no", "--findings", "2"), ("--equivalence", "E4", "--minutes-e4", "4", "--minutes-repro", "6")):
        activity(repo, "evidence", "--task", "DEMO", *args, success=False)
    assert review_path.read_bytes() == saved


def test_review_lifecycle(repo, review_path):
    def row():
        return json.loads(review_path.read_text(encoding="utf-8"))["DEMO"]

    original = row()
    assert "review" not in original
    out = activity(repo, "show", "--task", "DEMO")
    assert "Resultado: pending" in out and "Tempo humano ativo: indisponível" in out
    assert row() == original
    full = [*REVIEW, "--human-minutes", "30", "--interventions", "3", "--ci-attempts", "2",
            "--rework", "yes", "--first-pass", "no", "--notes", "á" * 500, "--outcome", "accepted"]
    activity(repo, *full)
    saved = row()
    review = saved.pop("review")
    assert saved == original
    assert review == dict(human_minutes=30, human_interventions=3, ci_attempts=2,
                          rework=True, acceptance_first_pass=False, outcome="accepted",
                          notes="á" * 500, updated_at=review["updated_at"])
    assert review["updated_at"].endswith("+00:00")
    activity(repo, *full)
    assert row()["review"] == review
    listing = activity(repo, "list")
    assert "accepted" in listing and "30 min" in listing
    out = activity(repo, "show", "--task", "DEMO")
    assert "Total de tokens: 100" in out and "Retrabalho: sim" in out
    activity(repo, *REVIEW, "--outcome", "pending")
    reopened = row()["review"]
    assert reopened["updated_at"] > review["updated_at"]
    assert reopened == {**review, "outcome": "pending", "updated_at": reopened["updated_at"]}
    activity(repo, *REVIEW, "--human-minutes", "0", "--interventions", "null",
             "--ci-attempts", "0", "--rework", "null", "--notes", "null", "--first-pass", "null")
    out = activity(repo, "show", "--task", "DEMO")
    for value in ("Tempo humano ativo: 0 min", "Tentativas de CI: 0", "Retrabalho: indisponível",
                  "Intervenções corretivas: indisponível", "Observações: indisponível",
                  "Aprovação na primeira entrega: indisponível"):
        assert value in out


def test_invalid_reviews_do_not_write(repo, review_path):
    activity(repo, *REVIEW, "--first-pass", "yes")
    saved = review_path.read_bytes()
    activity(repo, "review", "--task", "missing", "--outcome", "accepted", success=False)
    for args in [(), ("--outcome", "done"), ("--notes", "a" * 501), ("--rework", "yes"),
                 ("--first-pass", "1"), ("--human-minutes", "-1"), ("--interventions", "-1"),
                 ("--ci-attempts", "-1")]:
        activity(repo, *REVIEW, *args, success=False)
    assert review_path.read_bytes() == saved


def test_interactive_review(repo, review_path):
    activity(repo, *REVIEW, "--human-minutes", "12")
    saved = review_path.read_bytes()
    answers = "\n-1\n2\n0\nno\naccepted\nyes\nTeste\n"
    out = activity(repo, *REVIEW, answers=answers + "n\n")
    assert "Investigação sintética" in out and "12 min" in out
    assert "inteiro" in out and "Resumo" in out
    assert review_path.read_bytes() == saved
    activity(repo, *REVIEW, answers=answers + "s\n")
    out = activity(repo, "show", "--task", "DEMO")
    assert "Intervenções corretivas: 2" in out and "Resultado: accepted" in out
    assert "Tempo humano ativo: 12 min" in out and "Observações: Teste" in out


def test_review_respects_lock_and_invalid_storage(repo, review_path):
    saved = review_path.read_bytes()
    lock = review_path.with_suffix(".lock")
    lock.touch()
    activity(repo, *REVIEW, "--outcome", "blocked", success=False)
    assert lock.exists() and review_path.read_bytes() == saved
    lock.unlink()
    data = json.loads(saved)
    data["DEMO"]["review"] = dict(outcome="pending", human_minutes=True,
                                  updated_at="2026-12-15T13:00:00Z")
    damaged = json.dumps(data).encode()
    review_path.write_bytes(damaged)
    activity(repo, *REVIEW, "--outcome", "interrupted", success=False)
    assert review_path.read_bytes() == damaged and not lock.exists()


EXPORT = ("export", "--format", "csv")


def read_csv(path):
    assert path.read_bytes().startswith(b"\xef\xbb\xbfschema_version;")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream, delimiter=";"))


def test_export_snapshot(repo, review_path):
    session(repo, activity_rows("alpha", 110, 0), "sid-synthetic", start=1)
    activity(repo, "attach", "--task", "DEMO", "--session", "sid-synthetic")
    activity(repo, *REVIEW, "--human-minutes", "0", "--interventions", "0", "--ci-attempts", "1",
             "--rework", "no", "--first-pass", "yes", "--outcome", "accepted", "--notes", "@PRIVATE")
    saved = review_path.read_bytes()
    out = activity(repo, *EXPORT)
    path, = (repo / "local/agent-metrics/exports").glob("*.csv")
    assert str(path) in out and "Atividades exportadas: 1" in out and "Dados incompletos: 0" in out
    row, = read_csv(path)
    assert row["title"] == "Investigação sintética" and row["schema_version"] == "1"
    assert row["models"] == "alpha | demo" and row["reasoning_efforts"] == "high"
    assert row["codex_versions"] == "0.171" and row["session_count"] == "2"
    assert row["elapsed_seconds"] == "5" and row["completed_turn_seconds"] == "6"
    assert row["session_overlap"] == "sim" and row["cache_percentage"] == "5,00"
    assert row["human_minutes"] == row["human_interventions"] == "0"
    assert row["rework"] == "não" and row["acceptance_first_pass"] == "sim"
    assert row["reviewed_at_utc"].endswith("+00:00") and row["data_completeness"] == "completa"
    assert row["total_tokens"] == "220" and row["reasoning_tokens"] == "6"
    assert "notes" not in row
    for secret in ("PRIVATE", "sid-synthetic", "feat/one", str(repo), "rollout-", "abc"):
        assert secret not in path.read_text(encoding="utf-8-sig")
    assert "privacidade" in activity(repo, *EXPORT, "--include-notes", "--output", "notes.csv").lower()
    assert read_csv(repo / "notes.csv")[0]["notes"] == "'@PRIVATE"
    assert saved == review_path.read_bytes()


def test_export_filters_and_uncertainty(repo):
    for task, fixture, outcome in [("Z", "one_compaction", "blocked"),
                                   ("B", "legitimate_divergence", "rejected"),
                                   ("C", None, "interrupted"), ("A", None, None)]:
        session(repo, fixture_rows(fixture) if fixture else [], "sid-" + task)
        register(repo, task, "--session", "sid-" + task)
        if outcome:
            activity(repo, "review", "--task", task, "--outcome", outcome)
    out = activity(repo, *EXPORT, "--output", "all.csv")
    rows = read_csv(repo / "all.csv")
    assert [r["task_id"] for r in rows] == list("ABCZ")
    assert [r["outcome"] for r in rows] == ["pending", "rejected", "interrupted", "blocked"]
    assert rows[0]["reviewed_at_utc"] == rows[0]["human_minutes"] == rows[0]["total_tokens"] == ""
    assert rows[1]["reconciliation_status"] == "divergente" and "divergente" in out
    assert rows[2]["reconciliation_status"] == "inconclusiva" and "inconclusiva" in out
    assert rows[3]["compaction_tokens"] == "35" and rows[3]["total_tokens"] == "135"
    assert "Dados incompletos: 4" in out
    for flag, value, expected in [("task", "C", ["C"]), ("outcome", "pending", ["A"]),
                                  ("complexity", "low", []), ("category", "other", [])]:
        activity(repo, *EXPORT, "--output", flag + ".csv", "--" + flag, value)
        assert [r["task_id"] for r in read_csv(repo / (flag + ".csv"))] == expected


def test_export_empty_and_exclusive(repo):
    args = (*EXPORT, "--output", "test.csv")
    activity(repo, *args)
    path = repo / "test.csv"
    assert read_csv(path) == []
    path.write_bytes(b"original")
    activity(repo, *args, success=False)
    assert path.read_bytes() == b"original"


def test_export_text_and_show(repo):
    session(repo, activity_rows("+model", 0, 0))
    title = '  =Teste; "ação"'
    activity(repo, "register", "--task", "-1", "--title", title, "--category", "other",
             "--complexity", "unknown", "--latest")
    activity(repo, *EXPORT, "--output", "test.csv")
    row, = read_csv(repo / "test.csv")
    assert row["task_id"] == "'-1" and row["title"] == "'" + title and row["models"] == "'+model"
    assert row["input_tokens"] == "0" and row["cache_percentage"] == ""
    show = activity(repo, "show", "--task", "-1")
    assert "Total de tokens: " + row["total_tokens"] in show
    assert "Estado do total: " + row["total_status"] in show


def test_export_refreshes_and_handles_missing_session(repo, review_path):
    saved = review_path.read_bytes()
    activity(repo, *EXPORT, "--output", "first.csv")
    path = session(repo, activity_rows("demo", 190, 10))
    activity(repo, *EXPORT, "--output", "second.csv")
    path.unlink()
    activity(repo, *EXPORT, "--output", "third.csv")
    first, second, third = [read_csv(repo / name)[0] for name in ("first.csv", "second.csv", "third.csv")]
    assert (first["total_tokens"], second["total_tokens"], third["total_tokens"]) == ("100", "200", "")
    assert third["session_count"] == "1" and third["compaction_tokens"] == third["session_overlap"] == ""
    assert third["data_completeness"] == "incompleta" and review_path.read_bytes() == saved


def test_report_empty_and_legacy(repo):
    assert "Nenhuma atividade" in activity(repo, "report")
    session(repo, activity_rows("demo", 0, 0))
    register(repo)
    path = repo / ".git/agent-metrics/activities.json"
    saved = path.read_bytes()
    out = activity(repo, "report", "--group-by", "harness")
    for expected in ("Atividades: 1", "Pendentes: 1", "Aceite final: indisponível (0/0)",
                     "Cache ponderado: indisponível", "Sem avaliação: 1", "Sem versão",
                     "Tempo humano conhecido: indisponível", "Amostra pequena"):
        assert expected in out
    activity(repo, *EXPORT, "--output", "old.csv")
    assert read_csv(repo / "old.csv")[0]["harness_version"] == ""
    assert saved == path.read_bytes()
    activity(repo, "review", "--task", "EXP-001", "--harness", "H0")
    assert json.loads(path.read_bytes())["EXP-001"] == {**json.loads(saved)["EXP-001"], "harness_version": "H0"}


def test_report_mixed_and_harness(repo):
    path = session(repo, activity_rows("first", 100, 50))
    sha = "a" * 40
    path.write_text(path.read_text().replace('"branch":', f'"commit_hash": "{sha}", "branch":'), encoding="utf-8")
    register(repo, "DEMO", "--latest", "--harness", "H0")
    rows = activity_rows("second", 900, 0)
    rows[1]["payload"]["effort"] = "low"
    session(repo, rows, "second")
    activity(repo, "attach", "--task", "DEMO", "--session", "second")
    activity(repo, *REVIEW, "--outcome", "accepted", "--human-minutes", "0", "--ci-attempts", "0",
             "--interventions", "0", "--first-pass", "yes", "--rework", "no")
    registry = repo / ".git/agent-metrics/activities.json"
    saved = json.loads(registry.read_bytes())["DEMO"]
    assert saved["harness_version"] == "H0" and saved["reference_commit"] == sha
    activity(repo, *REVIEW, "--harness", "H1")
    assert json.loads(registry.read_bytes())["DEMO"] == {**saved, "harness_version": "H1"}
    assert "H1" in activity(repo, "list")
    show = activity(repo, "show", "--task", "DEMO")
    assert "H1" in show and sha in show
    activity(repo, *EXPORT, "--output", "demo.csv")
    row, = read_csv(repo / "demo.csv")
    assert row["harness_version"] == "H1"
    for field, name in [("model", "Mista"), ("reasoning", "Mista"), ("harness", "H1"),
                        ("category", "parser"), ("complexity", "high")]:
        out = activity(repo, "report", "--group-by", field, "--category", "parser", "--task", "DEMO",
                       "--complexity", "high", "--outcome", "accepted")
        assert [line.split()[:2] for line in out.splitlines() if line.startswith(name + " ")] == [[name, "1"]]
        for expected in ("Sessões: 2", "Turnos: 2", "Completas: 1", "Sem intervenção: 100,00% (1/1)",
                         "Tempo humano conhecido: 0 min", "Total de tokens: " + row["total_tokens"],
                         "Cache ponderado: " + row["cache_percentage"] + "%", "0:00:06"):
            assert expected in out
    assert "Nenhuma atividade" in activity(repo, "report", "--outcome", "blocked")


def test_report_denominators_and_known_samples(repo):
    for task, outcome, minutes, ci in [("A", "accepted", 10, 0), ("B", "accepted", 20, 1),
                                       ("C", "rejected", 40, 8), ("D", "interrupted", 10, None),
                                       ("E", "blocked", 60, None), ("F", "pending", None, None)]:
        session(repo, activity_rows("demo", 100 if task == "A" else 20, 100 if task == "A" else 0), task)
        register(repo, task, "--session", task)
        if minutes is not None:
            args = ["--ci-attempts", str(ci)] if ci is not None else []
            if task == "A":
                args += ["--interventions", "0", "--first-pass", "yes", "--rework", "no"]
            if task == "C":
                args += ["--first-pass", "no", "--rework", "yes"]
            activity(repo, "review", "--task", task, "--outcome", outcome, "--human-minutes", str(minutes), *args)
    out = activity(repo, "report")
    for expected in ("Aceitas: 2", "Rejeitadas: 1", "Bloqueadas: 1", "Interrompidas: 1", "Pendentes: 1",
                     "Aceite final: 66,67% (2/3)", "Primeira entrega: 50,00% (1/2)", "Retrabalho: 50,00% (1/2)",
                     "Sem intervenção: 100,00% (1/1)", "CI: total 9 | média 3 | mediana 1 | cobertura 3/6",
                     "Tempo humano conhecido: 140 min", "Aceitas: média 15 min | mediana 15 min",
                     "Esforço por entrega aceita: 40 min", "Cache ponderado: 50,00%", "100/200",
                     "Intervenções: total 0 | média 0 | mediana 0 | cobertura 1/6"):
        assert expected in out
    activity(repo, "review", "--task", "C", "--human-minutes", "null")
    assert "Esforço por entrega aceita: indisponível" in activity(repo, "report")


def test_report_partial_telemetry(repo):
    for task, fixture in [("A", "one_compaction"), ("B", "legitimate_divergence"), ("C", None)]:
        path = session(repo, fixture_rows(fixture) if fixture else [], task)
        register(repo, task, "--session", task)
    path.unlink()
    out = activity(repo, "report")
    for expected in ("Parciais: 3", "Divergentes: 1", "Inconclusivas: 1", "Total de tokens: indisponível"):
        assert expected in out
    out = activity(repo, "report", "--task", "A")
    assert "Total de tokens: 135" in out and "Compactações: 1" in out and "Tokens em compactações: 35" in out


def test_report_groups_keep_independent_samples(repo):
    for task, model, duration, harness in [("A", "alpha", 1, "H0"), ("B", "beta", 2, "H0"),
                                           ("C", "alpha", 9, "H1")]:
        rows = activity_rows(model, 90, 10)
        rows[-1]["payload"]["duration_ms"] = duration * 1000
        if task == "A":
            rows.insert(2, record(2, "turn_context", turn_id="t", model="beta", effort="high"))
        session(repo, rows, task)
        register(repo, task, "--session", task)
        activity(repo, "review", "--task", task, "--harness", harness, "--outcome",
                 "rejected" if task == "B" else "accepted", "--human-minutes", "5")
    out = activity(repo, "report", "--group-by", "harness")
    assert "total 0:00:12 | média 0:00:04 | mediana 0:00:02" in out
    assert [" ".join(line.split()) for line in out.splitlines() if line.startswith("H")] == [
        "H0 2 50,00% (1/2) 10 min 200 2", "H1 1 100,00% (1/1) 5 min 100 1"]
    out = activity(repo, "report", "--group-by", "reasoning")
    assert "high 3 66,67% (2/3)" in " ".join(out.split())
    for flag, value in [("--task", "missing"), ("--category", "other"), ("--complexity", "low")]:
        assert "Nenhuma atividade" in activity(repo, "report", flag, value)
