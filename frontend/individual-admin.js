(function () {
  "use strict";
  const root = document.getElementById("individual-admin");
  const lookup = root.querySelector("form");
  const status = root.querySelector("[role=status]");
  const panel = document.getElementById("individual-inspection");
  const path = "/admin/assisted-orders/";
  const names = {
    reserved: "Reserva aberta", awaiting_reconciliation: "Conferir extrato antes de liberar a reserva",
    paid: "Crédito confirmado, ativação pendente", active: "Ativo", expired: "Vencido",
    review: "Crédito em análise", released: "Reserva encerrada", reversed: "Liberação desfeita",
    refunded: "Devolução registrada",
  };
  const commands = {
    confirm: "Registrar crédito confirmado", activate: "Ativar acesso", cancel: "Registrar solicitação de cancelamento",
    release: "Liberar reserva sem crédito", reverse: "Desfazer liberação", refund: "Registrar devolução já realizada",
    interrupt: "Encerrar tentativa interrompida", lost: "Repor páginas por perda comprovada", settle: "Conciliar custo verificado",
  };
  const reasons = {
    withdrawal: "Desistência", no_credit: "Sem crédito", duplicate: "Duplicidade",
    operator_error: "Erro operacional", bank_return: "Devolução bancária",
  };
  let api;
  let generation = 0;
  let saving = false;

  function clear() {
    generation++;
    panel.replaceChildren();
    status.textContent = "";
  }
  function reset() {
    clear();
    lookup.reset();
    root.open = false;
  }
  window.OfxIndividualAdmin = { session(request) { reset(); api = request; } };
  window.addEventListener("pagehide", reset);
  document.addEventListener("visibilitychange", () => { if (document.hidden) reset(); });
  lookup.addEventListener("input", clear);

  function node(tag, text) {
    const item = document.createElement(tag);
    if (text) item.textContent = text;
    return item;
  }
  function field(container, title, name, options = {}) {
    const label = node("label", title);
    const input = node(options.choices ? "select" : "input");
    input.name = name;
    input.required = true;
    if (options.choices) {
      input.add(new Option("Selecione", ""));
      for (const [key, text] of Object.entries(options.choices)) input.add(new Option(text, key));
    } else Object.assign(input, options);
    label.append(input);
    container.append(label);
    return input;
  }

  function render(data, actor, version) {
    const time = value => new Date(value).toLocaleString("pt-BR", { timeZone: "America/Sao_Paulo" });
    const amount = (data.price_cents / 100).toLocaleString("pt-BR", { style: "currency", currency: data.currency });
    panel.replaceChildren(node("h3", names[data.state]), node("p", "Pedido " + data.id),
      node("p", "Titular " + data.user_id + " · " + amount + " · reserva até " + time(data.reserved_until) + " (Brasília)"));
    if (data.cancelled_at) panel.append(node("p", "Cancelamento solicitado em " + time(data.cancelled_at) + "."));
    if (data.confirmed_at) panel.append(node("p", "Crédito confirmado em " + time(data.confirmed_at) + "."));
    if (data.period_end) panel.append(node("p", "Fim da vigência em " + time(data.period_end) + "."));
    if (data.subscription_id) panel.append(node("p", "Páginas disponíveis — " + data.available_pages +
      " · reservadas — " + data.reserved_pages + " · usadas — " + data.used_pages));
    const history = node("details");
    history.append(node("summary", "Histórico do pedido"));
    for (const event of data.events) {
      history.append(node("p", time(event.occurred_at) + " · " + (commands[event.action] ||
        (event.action === "reserve" ? "Reserva" : "Vencimento")) + (event.reason ? " · " + reasons[event.reason] : "")));
    }
    panel.append(history);
    if (actor === data.user_id) return;
    const choices = {};
    const add = key => { choices[key] = commands[key]; };
    const reserved = ["reserved", "awaiting_reconciliation"].includes(data.state);
    if (reserved || data.state === "released") add("confirm");
    if (data.state === "paid" && !data.cancelled_at && Date.parse(data.period_end) > Date.parse(data.as_of)) add("activate");
    if ((reserved || ["paid", "active"].includes(data.state)) && !data.cancelled_at) add("cancel");
    if (reserved && (data.cancelled_at || data.state === "awaiting_reconciliation")) add("release");
    if (["paid", "active"].includes(data.state)) add("reverse");
    if (data.confirmed_at && !data.refunded_at) add("refund");
    const operations = data.operations || [];
    const jobs = {
      interrupt: operations.filter(op => !["released", "compensated", "delivered"].includes(op.state)),
      lost: operations.filter(op => op.state === "delivered" && data.receipts?.some(receipt =>
        receipt.job_id === op.job_id && Date.parse(receipt.result_until) > Date.parse(data.as_of))),
      settle: operations.filter(op => op.actual == null && ["released", "compensated", "delivered"].includes(op.state)),
    };
    for (const [key, list] of Object.entries(jobs)) if (list.length) add(key);
    if (!Object.keys(choices).length) return;
    const form = node("form");
    form.autocomplete = "off";
    const select = field(form, "Operação", "action", { choices });
    const fields = node("div");
    form.append(fields);
    panel.append(form);
    select.addEventListener("change", () => {
      const action = select.value;
      fields.replaceChildren();
      if (!action) return;
      if (action === "confirm") {
        fields.append(node("p", "Confira o crédito liquidado no extrato do recebedor. Um comprovante enviado não basta. Crédito fora do prazo vai para análise."));
        field(fields, "Referência do pedido no pagamento", "reference", { pattern: data.id });
        field(fields, "Identificador bancário do Pix", "bank_id", { pattern: "[Ee][A-Za-z0-9]{31}" });
        field(fields, "Recebedor conferido", "receiver", { maxLength: 128 });
        field(fields, "Valor recebido em centavos de real", "amount_cents", { type: "number", min: 1, step: 1 });
        field(fields, "Liquidação com fuso (exemplo 2027-01-12T14:00:00-03:00)", "settled_at");
      } else if (jobs[action]) {
        field(fields, "Tentativa conferida", "job", { choices: Object.fromEntries(jobs[action].map(op =>
          [op.job_id, op.job_id + " · " + time(op.started_at) + " · " + op.pages + " pág."])) });
        if (action === "settle") field(fields, "Custo comprovado em milionésimos de real", "amount", { type: "number", min: 0, step: 1 });
        if (action === "interrupt") fields.append(node("p", "Confirme a parada da execução por evidência independente. A demora, sozinha, não autoriza encerrar."));
      } else if (action !== "activate") {
        const allowed = action === "release" ? ["no_credit"] : action === "reverse" ? ["duplicate", "operator_error"] :
          ["withdrawal", "duplicate", "operator_error", "bank_return"];
        field(fields, "Motivo", "reason", { choices: Object.fromEntries(allowed.map(key => [key, reasons[key]])) });
        if (action === "refund") field(fields, "Referência da devolução conciliada", "refund_id", { pattern: "[A-Za-z0-9]{12,64}" });
        fields.append(node("p", "Registrar o cancelamento não encerra o acesso. Desfazer a liberação ou registrar a devolução encerra o acesso. Nenhum comando movimenta dinheiro."));
      }
      field(fields, "Conferi o pedido, a evidência independente e o efeito desta ação.", "verified", { type: "checkbox" });
      fields.append(node("button", commands[action]));
    });
    form.addEventListener("submit", async event => {
      event.preventDefault();
      if (saving || version !== generation || !select.value) return;
      const body = Object.fromEntries(new FormData(form));
      let url = path + data.id;
      if (jobs[body.action]) {
        url = "/admin/assisted-attempts/" + encodeURIComponent(body.job);
        delete body.job;
        body.verified = true;
        if (body.action === "settle") body.amount = Number(body.amount);
      } else {
        delete body.verified;
        body.operation_id = crypto.randomUUID();
        if (body.action === "confirm") Object.assign(body, { amount_cents: Number(body.amount_cents), settled: true, currency: "BRL" });
        if (["release", "refund"].includes(body.action)) body.reconciled = true;
      }
      saving = true;
      panel.replaceChildren();
      status.textContent = "Registrando operação…";
      try {
        const { response } = await api(url, { method: "POST", cache: "no-store", headers: {
          "Content-Type": "application/json", "X-OFX-Account": actor, "X-OFX-Order": "web",
        }, body: JSON.stringify(body) }, false);
        if (version !== generation) return;
        if (!response.ok) throw new Error();
        status.textContent = "Operação registrada. Consulte novamente para conferir a situação atual.";
      } catch (_) {
        if (version === generation) status.textContent = "Operação sem confirmação. Consulte o pedido e confira o histórico antes de repetir.";
      } finally { saving = false; }
    });
  }

  lookup.addEventListener("submit", async event => {
    event.preventDefault();
    if (!api || saving) return;
    clear();
    const version = generation;
    const id = lookup.elements.order.value;
    try {
      const me = await api("/admin/me", { cache: "no-store" });
      const actor = me.payload.user_id;
      if (version !== generation || !me.response.ok || !actor) throw new Error();
      const { response, payload } = await api(path + id, { cache: "no-store", headers: { "X-OFX-Account": actor } });
      if (version !== generation) return;
      if (!response.ok || payload.id !== id) throw new Error();
      render(payload, actor, version);
      status.textContent = "Pedido localizado.";
    } catch (_) {
      if (version === generation) status.textContent = "Não foi possível consultar. Confira a sessão e o número do pedido.";
    }
  });
})();
