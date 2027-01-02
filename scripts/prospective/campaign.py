"""Single-custodian campaign. Every operation commits once or rolls back."""
from contextlib import closing
from datetime import UTC, datetime, timedelta
import json
from hashlib import sha256
import os
import re
import secrets
import shutil
import sqlite3

from scripts.test_backend import available_memory_mb
from .causal import blank_card, validate_card
from .cohort import (
    POLICY, contaminate, digest, freeze, ingest, instant, live_docs, priority, remaining, require, snapshot,
)


def resources(root):
    return available_memory_mb(), shutil.disk_usage(root).free // 2**20


def save(db, state):
    raw = json.dumps(state, sort_keys=True, separators=(",", ":"))
    db.execute("INSERT OR REPLACE INTO pilot VALUES(1, ?, ?)", (raw, digest(state)))


def initial(now, simulation, deadline, seed):
    if deadline is None:
        require(simulation, "defina a vigência autorizada")
        deadline = now + timedelta(days=1)
    require(now < deadline <= now + timedelta(days=1), "vigência máxima local de um dia")
    return dict(policy=POLICY, simulation=simulation, deadline=deadline.isoformat(),
                seed=seed, cut=None, seal=None, rows={}, revisions=[], cards={}, tainted=[],
                candidate=None, snapshots=[], audit=[], closed=False, disposed=False)


def queue(state, now, independent):
    docs = sorted(live_docs(state).values(), key=lambda d: priority(d, now))
    out = {}
    for doc in docs:
        group, case = doc["group"], doc["case"]
        if not group or case in state["cards"] or case in state["tainted"]:
            continue
        if group == "B" and not (independent and state["candidate"]):
            continue
        row = doc["anchor"]
        seconds = remaining(doc, now)
        out[case] = dict(group=group, result=doc["result"], flags=doc["flags"],
                         route=row["route"], evidence=row["evidence"], expires=doc["expires"],
                         minutes_left=None if seconds is None else int(seconds // 60),
                         population=doc["population"])
    return out


def judge(state, case, card, independent, now):
    validate_card(card)
    require(case in queue(state, now, independent), "caso indisponível")
    doc = next(d for d in live_docs(state).values() if d["case"] == case)
    require(card["decision"] != "pending", "parecer pendente")
    require(not card["silent_error"] or doc["result"] == "accepted", "sem aceite")
    require(not card["verified_before"] or doc["result"] == "accepted", "sem aceite integral")
    if card["verified_before"] is not None:
        require(card["route"] == doc["anchor"]["route"], "percurso divergente")
        if not state["simulation"]:
            anchor = doc["anchor"]
            live = state["rows"][anchor["attempt"]]
            require(anchor["worker"] == live["worker"] == card["worker"] and len(card["worker"]) == 40,
                    "versão ou percurso sem confirmação")
            require(remaining(doc, now) is not None and remaining(doc, now) > 0, "sem prazo confirmado")
    if card["verified_after"] is not None:
        require(state["candidate"] and state["candidate"] == card["candidate"], "candidata divergente")
    state["cards"][case] = card


def apply(state, action, now, *, batch=None, case=None, card=None,
          candidate=None, independent=False, confirmed=False):
    custody = dict(disposed=state["disposed"], deadline=state["deadline"],
                   overdue=not state["disposed"] and now >= instant(state["deadline"]))
    if action == "custody":
        return custody
    require(not state["disposed"], "campanha descartada")
    if action == "dispose":
        require(confirmed and (state["closed"] or custody["overdue"]), "confirme o descarte após encerrar")
        deadline = state["deadline"]
        simulation = state["simulation"]
        state.clear()
        state.update(deadline=deadline, simulation=simulation, disposed=True, at=now.isoformat(), policy=POLICY)
        return dict(disposed=True, deadline=deadline, overdue=False)
    require(not custody["overdue"], "prazo vencido, descarte necessário")
    require(not state["audit"] or now >= instant(state["audit"][-1]["at"]), "relógio retrocedeu")
    require(not state["cut"] or digest(state["cut"]) == state["seal"], "selo divergente")
    if action == "inventory":
        live = state | dict(cut=None, cards={}, tainted=[])
        overview = snapshot(live, now)
        overview["deferred"] = snapshot(state, now)["deferred"]
        return overview
    if action in ("status", "resume"):
        return snapshot(state, now)
    if action == "report":
        return state["snapshots"]
    if action == "receipt":
        return dict(policy=POLICY, seal=state["seal"], candidate=state["candidate"],
                    deadline=state["deadline"], audit=state["audit"])
    require(not state["closed"], "campanha encerrada")
    if action == "update":
        ingest(state, batch, now)
    elif action == "freeze":
        require(not state["cut"], "corte já realizado")
        freeze(state, now)
    elif action in ("pending", "cards", "judge", "contaminate", "lock", "locate"):
        require(state["cut"], "congele primeiro")
        if action == "lock":
            require(not state["candidate"] and isinstance(candidate, str)
                    and (re.fullmatch("[0-9a-f]{40}", candidate)
                         or (state["simulation"] and candidate == "fixture-v2")), "fixe uma única candidata")
            state["candidate"] = candidate
        elif action == "judge":
            judge(state, case, card, independent, now)
        elif action == "contaminate":
            contaminate(state, case)
        else:
            tasks = queue(state, now, independent)
            if action == "locate":
                require(independent and case in tasks, "reservado ao custodiante")
                expiry = tasks[case]["expires"]
                require(expiry and instant(expiry) > now, "confira a vigência")
                return next({"attempt": d["anchor"]["attempt"]} for d in state["cut"]["docs"].values()
                            if d["case"] == case)
            if action == "cards":
                return {k: v | {"card": blank_card() | {"route": v["route"]}} for k, v in tasks.items()}
            return tasks
    elif action == "close":
        state["closed"] = True
    else:
        require(action in ("start", "checkpoint"), "ação desconhecida")
    snap = snapshot(state, now)
    if action in ("checkpoint", "close") and (not state["snapshots"] or state["snapshots"][-1] != snap):
        state["snapshots"].append(snap)
    state["audit"].append(dict(at=now.isoformat(), action=action, seal=state["seal"],
                               result=digest(snap), judgments=digest(state["cards"])))
    return snap


def execute(root, action, *, now=None, simulation=True, deadline=None, seed=None, **kwargs):
    now = (now or datetime.now(UTC)).astimezone(UTC)
    require(root.is_dir(), "diretório inexistente")
    if not simulation:
        from .inventory import check_private
        check_private(root)
    ram, disk = resources(root)
    if action == "check":
        return dict(memory_mb=ram, disk_mb=disk, ready=bool(ram and ram >= 128 and disk >= 64),
                    policy=POLICY, simulation=simulation)
    if action not in ("custody", "dispose", "close"):
        require(ram is not None and ram >= 128 and disk >= 64, "recursos insuficientes ou desconhecidos")
    path = root / "campaign.sqlite3"
    require(not path.is_symlink() and (action == "start" or path.is_file())
            and (not path.exists() or path.stat().st_nlink == 1), "estado ausente ou inseguro")
    if action == "start" and not simulation:
        key = bytes.fromhex(os.environ["PROSPECTIVE_KEY"])
        require(len(key) == 32, "chave inválida")
    with closing(sqlite3.connect(path, timeout=0)) as db, db:
        db.execute("PRAGMA secure_delete=ON")
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS pilot(id INTEGER PRIMARY KEY, data TEXT, checksum TEXT)")
        row = db.execute("SELECT data, checksum FROM pilot WHERE id=1").fetchone()
        if action == "start":
            require(not row, "diretório já utilizado")
            state = initial(now, simulation, deadline, seed if simulation and seed else secrets.token_hex(32))
            if not simulation:
                state["key_id"] = sha256(key).hexdigest()
        else:
            require(row, "campanha ausente")
            state = json.loads(row[0])
            require(digest(state) == row[1] and state["policy"] == POLICY, "integridade ou versão incompatível")
            require(simulation == state["simulation"], "modo divergente")
        if action == "update" and not simulation:
            batch = kwargs["batch"]
            require(type(batch) is dict and set(batch) == {"key_id", "rows"}
                    and batch["key_id"] == state.get("key_id"), "chave do lote divergente")
            kwargs["batch"] = batch["rows"]
        result = apply(state, action, now, **kwargs)
        if not row or digest(state) != row[1]:
            save(db, state)
    if action in ("custody", "dispose"):
        result["other_entries"] = sum(p.name != path.name for p in root.iterdir())
    return result
