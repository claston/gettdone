"""Fixed-unit, prospective sampling. Only opaque operational metadata is accepted."""
from collections import Counter, defaultdict
from datetime import UTC, datetime
from hashlib import sha256
import json
import re

from .causal import catalog

CAUSES = "financial pattern ocr reconstruction other".split()
POPULATIONS = "internal unknown external".split()
RISKS = "balance direction partial review changed version new ocr_missing".split()
FLAGS = set(RISKS + ["edited", "download", "commercial"]) - {"changed", "version"}
EVIDENCE = set("original native textract intermediate geometry relations canonical diagnostics export".split())
KEYS = "attempt content cluster family api worker".split()
POLICY = "074E.1"
TOKEN = re.compile("[0-9a-f]{16,64}")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def digest(data):
    return sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def instant(value):
    require(isinstance(value, str), "horário inválido")
    date = datetime.fromisoformat(value)
    require(date.tzinfo is not None, "fuso obrigatório")
    return date.astimezone(UTC)


def validate(row, now, simulation):
    fields = KEYS + "at expires population eligible result route flags evidence retries".split()
    require(type(row) is dict and row.keys() == set(fields), "esquema inválido")
    for k in KEYS:
        v = row[k]
        if k in ("attempt", "content") or v is not None:
            require(type(v) is str and TOKEN.fullmatch(v), "chave inválida")
    require(instant(row["at"]) <= now, "envio futuro")
    if row["expires"] is not None:
        require(instant(row["expires"]) >= instant(row["at"]), "prazo inválido")
    require(type(row["eligible"]) is bool and type(row["retries"]) is int
            and 0 <= row["retries"] <= 10000, "contagem inválida")
    require(row["population"] in POPULATIONS and row["result"] in [*CAUSES, "accepted", "pending"],
            "população ou resultado inválido")
    require(row["route"] in "native local textract intermediate unknown synthetic experimental".split()
            and (simulation or row["route"] != "synthetic"), "rota inválida")
    for k, allowed in (("flags", FLAGS), ("evidence", EVIDENCE)):
        values = row[k]
        require(type(values) is list and all(type(v) is str for v in values)
                and set(values) <= allowed and len(values) == len(set(values)), "indicadores inválidos")


def ingest(state, batch, now):
    require(type(batch) is list and 0 < len(batch) <= 10000, "lote vazio ou excessivo")
    rows = state["rows"]
    seen = set()
    for row in batch:
        validate(row, now, state["simulation"])
        key = row["attempt"]
        require(key not in seen or row == rows[key], "envio conflitante no lote")
        seen.add(key)
        old = rows.get(key)
        if old == row:
            continue
        if old:
            require(old["content"] == row["content"]
                    and (old["at"] == row["at"] or
                         (old["result"] == "pending" and instant(row["at"]) >= instant(old["at"])))
                    and old["result"] in ("pending", row["result"])
                    and old["retries"] <= row["retries"], "conflito de envio")
            require((set(old["flags"]) & {"download", "edited"}) <= set(row["flags"]),
                    "perda de evento já observado")
            state["revisions"].append(old)
        rows[key] = row
    require(len(rows) + len(state["revisions"]) <= 20000, "divida a janela")
    if state["cut"]:
        # Late bridges between previously separate cohorts invalidate blindness.
        blocked = conflicts(state)
        state["tainted"] = sorted(set(state["tainted"]) | {
            d["case"] for d in state["cut"]["docs"].values()
            if d["group"] == "B" and d["cluster"] in blocked
        })
        for row in batch:
            doc = state["cut"]["docs"].get(row["content"])
            if not doc or not doc["group"]:
                continue
            anchor = doc["anchor"]
            if row["population"] == "internal" or (row["attempt"] == anchor["attempt"] and (
                not row["eligible"] or any(row[k] != anchor[k] for k in ("worker", "api", "route"))
            )):
                state["tainted"].append(doc["case"])
        state["tainted"] = sorted(set(state["tainted"]))


def conflicts(state):
    links = defaultdict(set)
    blocked = set()
    before = state["cut"]["revision_count"] if state["cut"] else len(state["revisions"])
    for i, row in enumerate([*state["revisions"], *state["rows"].values()]):
        if row["cluster"] or i >= before:
            links[row["content"]].add(row["cluster"])
        if row["population"] == "internal":
            blocked.add(row["cluster"])
    for clusters in links.values():
        if len(clusters) > 1:
            blocked.update(clusters)
    return blocked


def live_docs(state):
    """Preserve the cut but honor revocations and earlier deadlines immediately."""
    source = state["cut"]["docs"] if state["cut"] else describe(state)
    docs = {}
    limits = {}
    for row in state["revisions"]:
        expiry = row["expires"]
        if not expiry and row["attempt"] not in limits:
            continue
        existing = limits.get(row["attempt"], expiry)
        limits[row["attempt"]] = min(existing, expiry, key=instant) if existing and expiry else None
    for key, doc in source.items():
        live = state["rows"][doc["anchor"]["attempt"]]
        expiry = doc["expires"]
        for bound in (live["expires"], limits.get(live["attempt"], expiry)):
            expiry = min(expiry, bound, key=instant) if expiry and bound else None
        docs[key] = doc | {"expires": expiry}
    return docs


def contaminate(state, case):
    docs = state["cut"]["docs"].values()
    clusters = {d["cluster"] for d in docs if d["case"] == case and d["group"] == "B"}
    require(clusters, "reserva ausente")
    state["tainted"] = sorted(set(state["tainted"]) | {d["case"] for d in docs if d["cluster"] in clusters})


def document(rows, seed):
    rows.sort(key=lambda r: (instant(r["at"]), r["attempt"]))
    people = {r["population"] for r in rows}
    population = "internal" if "internal" in people else "external" if people == {"external"} else "unknown"
    active = [r for r in rows if r["eligible"] and population != "internal"]
    relevant = active or rows
    terminal = [r for r in relevant if r["result"] != "pending"]
    accepted = [r for r in terminal if r["result"] == "accepted"]
    anchor = (accepted or terminal or relevant)[0]
    result = "accepted" if accepted else "pending" if len(terminal) < len(relevant) else anchor["result"]
    flags = set().union(*(r["flags"] for r in relevant))
    if len({r["result"] for r in terminal}) > 1:
        flags.add("changed")
    if any(len({r[k] for r in relevant if r[k]}) > 1 for k in ("worker", "api")):
        flags.add("version")
    deadlines = [instant(r["expires"]) for r in relevant if r["expires"]]
    clusters = {r["cluster"] for r in rows}
    return dict(case=digest([seed, anchor["content"]])[:16], group=None,
                cluster=anchor["cluster"] if len(clusters) == 1 else None,
                population=population, eligible=bool(active), result=result,
                flags=sorted(flags), risk=bool(flags.intersection(RISKS)),
                expires=min(deadlines).isoformat() if anchor["expires"] else None, anchor=anchor)


def describe(state):
    by_content = defaultdict(list)
    for row in state["rows"].values():
        by_content[row["content"]].append(row)
    return {k: document(v, state["seed"]) for k, v in sorted(by_content.items())}


def freeze(state, now):
    docs = live_docs(state)
    require(any(d["eligible"] for d in docs.values()), "sem elegíveis")
    clusters = defaultdict(list)
    blocked = conflicts(state)
    for key, doc in docs.items():
        clusters[doc["cluster"] or ("unknown", key)].append(doc)
        if not doc["eligible"]:
            blocked.add(doc["cluster"])
    for key, members in clusters.items():
        ready = [d for d in members if d["eligible"] and d["result"] != "pending"]
        if not ready:
            continue
        draw = int(digest([state["seed"], key]), 16) % 100
        if any(d["result"] != "accepted" for d in ready):
            group = ("B" if draw < 25 and key not in blocked and len(ready) == len(members)
                     and all(d["cluster"] and d["result"] != "accepted" for d in ready) else "A")
        else:
            group = "C" if any(d["risk"] for d in ready) or draw < 10 else None
        for d in ready:
            d["group"] = group
    require(len({d["case"] for d in docs.values()}) == len(docs), "colisão")
    state["cut"] = dict(policy=POLICY, at=now.isoformat(), docs=docs, seed=state["seed"],
                        revision_count=len(state["revisions"]),
                        attempts={k: digest(v) for k, v in state["rows"].items()},
                        retries=sum(r["retries"] for r in state["rows"].values()))
    state["seal"] = digest(state["cut"])


def remaining(doc, now):
    return (instant(doc["expires"]) - now).total_seconds() if doc["expires"] else None


def priority(doc, now):
    seconds = remaining(doc, now)
    urgency = 1 if seconds is None else 3 if seconds <= 0 else 0 if seconds <= 7200 else 2
    flags = set(doc["flags"])
    score = (4 * (doc["result"] == "financial") + 3 * len(flags & {"direction", "partial", "balance"})
             + 2 * len(flags & {"changed", "version", "new", "ocr_missing"})
             + len(flags & {"download", "edited", "commercial", "review"}))
    return urgency, -score, seconds or 0, doc["case"]


def counts(values, categories):
    counter = Counter(values)
    return {k: counter[k] for k in categories}


def snapshot(state, now):
    cut = state["cut"]
    docs = live_docs(state).values()
    eligible = [d for d in docs if d["eligible"]]
    times = [remaining(d, now) for d in eligible]
    accepted = [d for d in eligible if d["result"] == "accepted"]
    cards = {k: v for k, v in state["cards"].items() if k not in state["tainted"]}
    results = list(cards.values())
    blind = [cards[d["case"]] for d in docs if d["group"] == "B" and d["case"] in cards]
    full = sum(c["decision"] == "full" for c in results)
    losses = sum(c["decision"] == "regression" for c in results)
    return dict(
        at=now.isoformat(), simulation=state["simulation"], frozen=bool(cut), closed=state["closed"],
        received=len(docs), eligible=len(eligible), accepted=len(accepted),
        attempts=len(cut["attempts"] if cut else state["rows"]),
        retries=cut["retries"] if cut else sum(r["retries"] for r in state["rows"].values()),
        deferred=sum(cut["attempts"].get(k) != digest(v) for k, v in state["rows"].items()) if cut else 0,
        populations=counts((d["population"] for d in docs), POPULATIONS),
        groups=counts((d["group"] for d in docs), "ABC"),
        pending=sum(d["result"] == "pending" for d in eligible),
        risky=sum(d["risk"] for d in accepted),
        risks=counts((flag for d in accepted for flag in d["flags"]), RISKS),
        causes=counts((d["result"] for d in eligible), CAUSES),
        expiring=sum(t is not None and 0 < t <= 7200 for t in times),
        expired=sum(t is not None and t <= 0 for t in times), unknown_expiry=times.count(None),
        investigated=len(results), full=full, partial=sum(c["decision"] == "partial" for c in results),
        correct_before=sum(c["verified_before"] is True for c in results),
        correct_after=sum(c["verified_after"] is True for c in results),
        audited_before=sum(c["verified_before"] is not None for c in results),
        audited_after=sum(c["verified_after"] is not None for c in results),
        silent=sum(c["silent_error"] is True for c in results), regressions=losses, net=full-losses,
        blind_full=sum(c["decision"] == "full" for c in blind),
        blind_audited=sum(c["verified_after"] is not None for c in blind),
        knowledge=len({(m, pf) for c in results if c["knowledge"] for m in c["mechanisms"]
                       for pf in c["properties"] if pf in catalog()[m]}), contaminated=len(state["tainted"]),
        minutes=sum(c["minutes"] or 0 for c in state["cards"].values()),
        timed=sum(c["minutes"] is not None for c in state["cards"].values()),
    )
