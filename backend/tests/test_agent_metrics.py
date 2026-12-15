import json
import os
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "agent_metrics.py"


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
