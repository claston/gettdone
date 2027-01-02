"""Self-contained operational dashboard. Only render known aggregate counters."""

from base64 import b64encode
from datetime import datetime, timedelta, timezone
from hashlib import sha256

_BRASILIA = timezone(timedelta(hours=-3))

_CAUSES = {
    "financial": "Validação financeira",
    "pattern": "Sem padrão reconhecido",
    "ocr": "OCR",
    "reconstruction": "Reconstrução",
    "other": "Outros motivos",
}
_RISKS = {
    "direction": "Direção monetária",
    "balance": "Saldo",
    "partial": "Cobertura parcial",
    "review": "Revisão",
    "changed": "Reenvio divergente",
    "version": "Mudança de versão",
    "new": "Família nova",
    "ocr_missing": "OCR indisponível",
}

_CSS = """
*{box-sizing:border-box}
body{margin:0;background:#f3f5f3;color:#132f31;font:16px/1.45 system-ui,sans-serif;font-variant-numeric:tabular-nums}
main{max-width:1180px;margin:auto;padding:32px 24px}
header,nav,.line,.band{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap}
header{margin-bottom:22px}
h1,h2,p,dl,dd{margin:0}
h1{font-size:clamp(27px,4vw,40px);letter-spacing:-.04em;line-height:1.2}
h2{font-size:18px;letter-spacing:-.015em;margin-bottom:12px}
small,p{color:#4a6465;font-size:14px}
.kicker,caption{font-size:12px;font-weight:750;letter-spacing:.12em;text-transform:uppercase}
nav{gap:5px}
button,select,input{font:inherit;font-size:15px;color:inherit;background:white;
 border:1px solid #91a7a3;border-radius:8px;padding:9px;min-height:44px}
input{width:7em;margin-left:.5em}
.estimate{background:#e5f2ed}
output{font-weight:700}
button{font-size:20px;line-height:1;min-width:44px;cursor:pointer}
button:disabled{opacity:.45;cursor:default}
:focus-visible{outline:3px solid #bb5202;outline-offset:3px}
.band{margin:18px 0 12px;font-weight:600;font-size:14px}
.tag{padding:5px 10px;border-radius:6px;background:#e6e1f9;color:#493781}
.grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px;margin-bottom:14px}
section{border-radius:14px;background:white;padding:20px;border:1px solid #dce5e1}
.hero{background:#103f42;color:white;border:none}
.hero p{color:#c8e3e2}
.hero strong{font-size:clamp(34px,4vw,50px);letter-spacing:-.04em;display:block;line-height:1.15}
.hero progress{accent-color:#64e7c1}
progress{width:100%;height:10px;accent-color:#12806c;display:block;margin:12px 0}
.attention{color:#753309;background:#fff2df;border-color:#eed5b4}
.attention p{color:#793c10}
.line{flex-wrap:nowrap;padding:6px 0;font-size:15px;border-top:1px solid #80979033}
.line:first-child{border:none;padding-top:0}
dd{font-weight:700}
dl+p,p+p,dl+h2,p+dl{margin-top:10px}
.resources{grid-column:1/-1}
.resources dl{display:grid;gap:20px;grid-template-columns:repeat(3,minmax(0,1fr))}
.resources .line{border:none;padding:0}
table{border-collapse:collapse;width:100%;text-align:right;font-size:15px;margin-bottom:10px}
td,th{padding:6px 2px;border-bottom:1px solid #dce5e1}
th:first-child{text-align:left}
thead{color:#4a6465}
details{padding:8px 0}
summary{font-weight:650;cursor:pointer}
summary+p{margin-top:10px}
@media(max-width:900px){.grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:620px){
 main{padding:20px 14px}
 .grid,.resources dl{grid-template-columns:1fr;gap:10px}
 section{padding:16px}
 nav{width:100%;flex-wrap:nowrap}
 select{min-width:0;flex:1}
}
@media print{nav{display:none}section{break-inside:avoid}.hero,.hero p{background:white;color:black}main{padding:0}}
"""
_JS = """
const pick = document.querySelector("select");
const pages = document.querySelectorAll(".snapshot");
const [back, next] = document.querySelectorAll("button");
function show(index) {
  pick.selectedIndex = index;
  pages.forEach((page, i) => page.hidden = i !== index);
  back.disabled = index === 0;
  next.disabled = index === pages.length - 1;
  document.querySelector("#status").textContent = (index + 1) + " de " + pages.length;
}
pick.addEventListener("change", () => show(pick.selectedIndex));
back.addEventListener("click", () => show(pick.selectedIndex - 1));
next.addEventListener("click", () => show(pick.selectedIndex + 1));
show(pages.length - 1);
const [available, duration] = document.querySelectorAll("input");
function estimate() {
  const slots = Math.floor(available.valueAsNumber / duration.valueAsNumber);
  document.querySelector("output").textContent = available.validity.valid && duration.validity.valid
    ? slots + (slots === 1 ? " caso por dia" : " casos por dia")
    : "Confira os minutos inteiros de cada campo.";
}
for (const input of [available, duration]) input.addEventListener("input", estimate);
estimate();
"""
_ESTIMATE = """
<section class="estimate"><h2>Estimativa de capacidade · Cenário editável</h2>
<p>Valores ilustrativos para uma pessoa. Ajuste o tempo diário de investigação e o esforço por caso.
A projeção não considera vencimentos, interrupções nem indisponibilidade de evidências.</p>
<div class="band">
<label>Minutos por dia<input id="day" type="number" min="0" max="1440" value="360" required></label>
<label>Minutos por caso<input id="case" type="number" min="1" max="525600" value="30" required></label>
<output for="day case"></output></div></section>
"""


def _count(data, key):
    value = data.get(key, 0)
    if type(value) is not int or (value < 0 and key != "net"):
        raise ValueError("Contagem inválida no checkpoint")
    return value


def _rows(items):
    return "<dl>" + "".join(f'<div class="line"><dt>{label}</dt><dd>{n}</dd></div>' for label, n in items) + "</dl>"


def _breakdown(data, labels):
    return _rows([(label, _count(data, key)) for key, label in labels.items()])


def _rate(n, total):
    return f"{n / total:.2%}".replace(".", ",") if total else "N/D"


def _metric(title, n, total, note):
    bar = f'<progress value="{n}" max="{total}" aria-label="{title}"></progress>' if total else ""
    return f"""<section class="hero"><h2>{title}</h2><strong>{_rate(n, total)}</strong>
    {bar}<p>{n} de {total} elegíveis</p><p>{note}</p></section>"""


def _targets(total, accepted, after):
    rows = []
    for percent in (95, 97, 99):
        target = (total * percent + 99) // 100

        def gap(n):
            return max(0, target - n) if total else "N/D"

        rows.append(f"<tr><th>{percent}%</th><td>{gap(accepted)}</td><td>{gap(after)}</td></tr>")
    return """<table aria-label="Distância em documentos">
    <thead><tr><th>Meta</th><th>Aceite</th><th>Integral</th></tr></thead>
    <tbody>""" + "".join(rows) + "</tbody></table>"


def _changes(current, previous):
    if not previous:
        return "<p>Primeira medição desta campanha.</p>"
    fields = {"received": "Recebidos", "eligible": "Elegíveis", "investigated": "Investigados",
              "full": "Recuperações integrais", "regressions": "Regressões", "deferred": "Registros após corte"}
    return _rows([(label, f"{_count(current, key) - _count(previous, key):+d}") for key, label in fields.items()])


def _snapshot(data, previous, stamp, hidden):
    def n(key):
        return _count(data, key)

    groups = data["groups"]
    total = n("eligible")
    accepted = n("accepted")
    selected = sum(_count(groups, label) for label in "ABC")
    before = n("correct_before")
    after = n("correct_after")
    mode = "Simulação · Dados fictícios" if data["simulation"] else "Metadados · Uso restrito"
    state = "Encerrada" if data["closed"] else "Em curso"
    cohort = "Coorte congelada" if data["frozen"] else "Inventário em formação"
    return f"""
    <article class="snapshot"{' hidden' if hidden else ''}>
    <div class="band"><span class="tag">{mode}</span><span>{state} · {cohort}</span><span>{stamp} · Brasília</span></div>
    <div class="grid">
    {_metric("Aceite técnico", accepted, total, "Pelo menos um êxito por documento. A correção financeira exige auditoria.")}
    {_metric("Integral antes · piso", before, total, f"Base original. Auditorias realizadas — {n('audited_before')}.")}
    {_metric("Integral depois · piso", after, total, f"Após intervenção. Auditorias realizadas — {n('audited_after')}.")}
    <section class="attention"><h2>Prazo dos elegíveis</h2>
    {_breakdown(data, {"expiring": "Vencem em até 2 h", "expired": "Vencidos", "unknown_expiry": "Prazo desconhecido"})}
    <p>Confira a custódia antes de investigar. Prazo desconhecido não garante acesso.</p></section>
    <section><h2>Entrada e elegibilidade</h2>
    {_breakdown(data, {"received": "Documentos distintos", "attempts": "Envios", "retries": "Execuções extras",
                       "eligible": "Elegíveis", "deferred": "Registros após corte"})}
    <p>Novos envios e revisões após o corte ficam fora desta coorte.</p></section>
    <section><h2>Desde o checkpoint anterior</h2>{_changes(data, previous)}
    </section>
    <section><h2>Sem aceite · {total - accepted}</h2>
    {_breakdown(data["causes"], _CAUSES)}
    <p>Primeira recusa observada por documento. Pendentes fora das causas — {n("pending")}.</p></section>
    <section><h2>Aceites com risco · {n("risky")}</h2>
    {_breakdown(data["risks"], _RISKS)}
    <p>Sinais podem se sobrepor. A auditoria determina se houve erro.</p></section>
    <section><h2>Investigação · {_rate(n("investigated"), selected)}</h2>
    <p>{n("investigated")} de {selected} selecionados</p>
    {_breakdown(groups, {"A": "A · Desenvolvimento", "B": "B · Reserva cega", "C": "C · Controles"})}
    <h2>Origem dos documentos</h2>
    {_breakdown(data["populations"], {"external": "Externa", "unknown": "Indeterminada", "internal": "Testes internos"})}
    <p>Testes internos ficam fora da elegibilidade. Origens indeterminadas permanecem separadas.</p></section>
    <section><h2>Resultados comprovados</h2>
    {_breakdown(data, {"full": "Recuperações integrais", "partial": "Recuperações parciais",
                       "silent": "Erros silenciosos", "regressions": "Regressões", "net": "Ganho líquido"})}
    <p>Parciais não entram na meta de integralidade.</p></section>
    <section><h2>Inconclusivos e lacunas</h2>
    {_rows([("Sem auditoria antes", total - n("audited_before")), ("Sem auditoria depois", total - n("audited_after")),
            ("Casos invalidados", n("contaminated"))])}
    <p>Generalização independente em B</p>
    {_breakdown(data, {"blind_full": "Recuperações integrais", "blind_audited": "Auditados"})}
    <p>Contaminação ou conflito posterior exclui o crédito afetado. Amostras pequenas são descritivas.</p></section>
    <section><h2>Distância até as metas</h2>
    {_targets(total, accepted, after)}
    <p>Documentos adicionais para cada meta sobre os elegíveis. A coluna integral usa o piso depois da intervenção.</p>
    <p>Uma auditoria pode confirmar um aceite existente. A distância não prevê o ganho futuro.</p></section>
    <section class="resources"><h2>Aprendizagem e recursos</h2>
    {_breakdown(data, {"knowledge": "Conhecimentos atestados", "minutes": "Minutos conhecidos", "timed": "Casos com tempo informado"})}
    <p>Cada combinação de mecanismo e propriedade conta uma vez. O tempo inclui casos contaminados quando informado.</p></section>
    </div></article>"""


def _digest(source):
    return b64encode(sha256(source.encode()).digest()).decode()


def render(snapshots: list[dict]) -> str:
    """Render cumulative snapshots in ledger order without including any raw payload."""
    options, pages = [], []
    for i, data in enumerate(snapshots):
        at = datetime.fromisoformat(data["at"])
        if at.tzinfo is None:
            raise ValueError("Checkpoint exige fuso horário")
        stamp = at.astimezone(_BRASILIA).strftime("%d/%m/%Y · %H:%M")
        options.append(f"<option>{i + 1} · {stamp}</option>")
        pages.append(_snapshot(data, snapshots[i - 1] if i else None, stamp, i < len(snapshots) - 1))
    nav = f"""<nav aria-label="Checkpoints em horário de Brasília">
    <button aria-label="Checkpoint anterior">←</button>
    <select aria-label="Escolher checkpoint">{''.join(options)}</select>
    <button aria-label="Próximo checkpoint">→</button></nav>""" if pages else ""
    return f"""<!doctype html><html lang="pt-BR"><head><meta charset="UTF-8">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; base-uri 'none'; form-action 'none';
    script-src 'sha256-{_digest(_JS)}'; style-src 'sha256-{_digest(_CSS)}'">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Campanha de recuperação</title><style>{_CSS}</style></head>
    <body><main><header><div><div class="kicker">Aprendizagem documental · Offline</div>
    <h1>Campanha de recuperação</h1></div>{nav}</header>
    <p>Checkpoint <span id="status" role="status"></span> · Retrato cumulativo sem atualização automática</p>
    {''.join(pages) or '<h2>Sem checkpoints</h2>'}
    {_ESTIMATE if pages else ''}
    <details><summary>Como interpretar os indicadores</summary>
    <p>Os pisos usam apenas casos integrais comprovados entre todos os elegíveis, sem extrapolação.
    A falta de auditoria deixa a correção em aberto. N/D indica ausência de denominador.</p>
    <p>Compare os ganhos na mesma coorte congelada. Até o corte, a entrada de novos documentos
    também altera os resultados. Cada checkpoint substitui a visão anterior. Evite somar os retratos.</p></details>
    </main>{f'<script>{_JS}</script>' if pages else ''}</body></html>"""
