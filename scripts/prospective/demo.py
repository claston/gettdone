"""Deterministic, entirely fictional January 4 rehearsal."""
from datetime import UTC, datetime, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from .campaign import execute
from .causal import demonstration, example_card
from .cohort import digest
from .dashboard import render

START = datetime(2027, 1, 4, 11, tzinfo=UTC)


def rows():
    items = []
    for i in range(121):
        flags = {
            0: ["balance"], 1: ["commercial"], 2: ["partial"], 3: ["new"],
            14: ["ocr_missing"], 17: ["direction", "download"], 18: ["partial"],
            19: ["review"], 20: ["balance", "edited"], 21: ["new"],
        }.get(i, [])
        outcome = (["financial"] * 11 + ["pattern"] * 2 + ["reconstruction", "ocr", "ocr", "other"])
        minutes = {0: 7, 2: 80, 3: -1}.get(i, 720)
        items.append(dict(
            attempt=digest(["send", i]), content=digest(["doc", i]),
            cluster=digest(["set", 4 if i == 5 else i]), family=digest(["family", i % 8]),
            api=None, worker=digest("v1"), at=(START - timedelta(hours=1)).isoformat(),
            expires=None if i == 14 else (START + timedelta(minutes=minutes)).isoformat(),
            population="internal" if i == 119 else "unknown" if i % 4 else "external",
            eligible=i != 120, result=outcome[i] if i < 17 else "accepted",
            route="synthetic", flags=flags, evidence=["diagnostics"], retries=int(i in (0, 1, 2))))
    for i in range(22, 39):
        items.append(dict(items[i], attempt=digest(["again", i]), worker=digest("v2") if i == 22 else digest("v1"),
                          at=START.isoformat(), result="financial" if i == 22 else "accepted"))
    return items


def write_report(root, snapshots):
    for name, body in (("painel.html", render(snapshots)),
                       ("checkpoints.json", json.dumps(snapshots, indent=2, ensure_ascii=False))):
        with (root / name).open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(body)


def rehearse(output):
    output.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory() as lab:
        def run(action, **kw):
            return execute(Path(lab), action, now=now, **kw)

        now = START - timedelta(hours=1)
        run("start", seed="074E")
        data = rows()
        run("update", batch=data[:60])
        now = START
        run("update", batch=data)
        run("update", batch=data)
        run("freeze")
        run("checkpoint")
        tasks = run("cards")
        run("lock", candidate="fixture-v2")
        blind = [k for k, d in run("pending", independent=True).items() if d["group"] == "B"]
        assert len(blind) >= 2
        run("contaminate", case=blind[-1])
        cases = list(run("pending", independent=True).items())
        chosen = [next(k for k, d in cases if condition(d)) for condition in [
            lambda d: "direction" in d["flags"],
            lambda d: d["group"] == "A" and d["minutes_left"] == 720,
            lambda d: d["group"] == "B" and d["minutes_left"] == 720,
            lambda d: d["group"] == "C" and "changed" in d["flags"],
            lambda d: d["group"] == "C" and not d["flags"],
        ]]
        judgments = []
        for index, (case, decision) in enumerate(zip(chosen, ["full", "partial", "full", "regression", "unchanged"])):
            if index in (2, 4):
                now += timedelta(hours=2)
                run("resume")
                run("checkpoint")
            card = example_card(decision)
            if index == 2:
                card.update(silent_error=False, symptom="refusal", knowledge=False)
            run("judge", case=case, card=card, independent=True)
            judgments.append(card)
        now += timedelta(hours=2)
        result = run("close")
        snapshots = run("report")
        receipt = run("receipt")
        run("dispose", confirmed=True)
        assert run("custody")["disposed"]
    write_report(output, snapshots)
    for name, payload in (("cartoes", judgments), ("recibo", receipt), ("diferencial", demonstration()),
                          ("lote", data), ("fila", tasks)):
        (output / (name + ".json")).write_text(json.dumps(payload, indent=2), encoding="utf-8", newline="\n")
    return result
