(function () {
  "use strict";

  const session = window.OfxSession;
  const endpoint = "/client/assisted-orders";
  const checkout = "./checkout.html?individual=1";
  const account = "./client-area.html#individual";
  const support = "./contato.html#contact-form";
  const converter = "./ofx-convert.html";
  const root = document.querySelector("[data-individual]");
  const mode = root?.dataset.individual;
  const isCheckout = mode === "checkout" && new URLSearchParams(location.search).get("individual") === "1";
  const format = new Intl.NumberFormat("pt-BR");
  const number = value => format.format(value);
  const price = item => (item.price_cents / 100).toLocaleString("pt-BR", { style: "currency", currency: item.currency });
  const date = value => new Date(value).toLocaleString("pt-BR", {
    timeZone: "America/Sao_Paulo", dateStyle: "short", timeStyle: "short",
  }) + " (Brasília)";
  const pages = n => number(n) + (n === 1 ? " página" : " páginas");
  const period = item => item.duration_hours / 24 + " dias seguidos";
  const terms = item => pages(item.pages) + " por " + price(item);
  const edition = version => /_v(\d+)$/.exec(version)?.[1] || version;
  const scope = "Um PDF por vez no conversor online, com sua conta. Inclui leitura simples de imagens. Lotes e leitura avançada ficam de fora.";
  const duration = item => period(item) + " a partir da confirmação do pagamento. A ativação manual pode reduzir o tempo de uso. Sem renovação automática.";
  const states = {
    reserved: "Aguardando confirmação do Pix", awaiting_reconciliation: "Prazo da reserva encerrado",
    paid: "Pagamento confirmado", active: "Individual ativo", expired: "Período encerrado",
    review: "Pagamento em análise", released: "Reserva encerrada", refunded: "Devolução registrada",
    reversed: "Liberação desfeita",
  };
  let generation = 0;
  let timer;
  let current;
  let holder;
  let email;
  let busy = false;
  let selected;
  let uncertain;
  let onUpdate;
  let cleared = false;

  function element(tag, text, className) {
    const node = document.createElement(tag);
    if (text != null) node.textContent = text;
    if (className) node.className = className;
    return node;
  }
  const p = text => element("p", text);
  const title = text => element(mode === "checkout" ? "h1" : "h2", text);
  const label = text => element("p", text, "individual-label");
  function link(text, href, primary = false) {
    const node = element("a", text, primary ? "individual-primary" : "");
    node.href = href;
    return node;
  }
  function button(text, action, primary = false) {
    const node = element("button", text, primary ? "individual-primary" : "");
    node.type = "button";
    node.addEventListener("click", action);
    return node;
  }
  function actions(...nodes) {
    const row = element("div", null, "individual-actions");
    row.append(...nodes);
    return row;
  }
  function details(heading, ...children) {
    const node = element("details");
    node.append(element("summary", heading), ...children);
    return node;
  }

  async function request(path, body) {
    if (!holder) throw new Error("session");
    const headers = { "X-OFX-Account": holder, "X-OFX-Order": "web" };
    const init = { headers, cache: "no-store", signal: AbortSignal.timeout(15000) };
    if (body) {
      headers["Content-Type"] = "application/json";
      init.method = "POST";
      init.body = JSON.stringify(body);
    }
    const response = await session.request(session.apiBase + endpoint + path, init, { refresh: !body });
    if (!response.ok) throw Object.assign(new Error("order"), { status: response.status });
    return response.json();
  }

  function boundaries(limits) {
    const describe = limit => pages(limit.pages) + " e " + number(limit.bytes / 1048576) + " MB";
    return [
      "PDF com texto identificado e páginas contadas — até " + describe(limits.text) + ".",
      "PDF digitalizado ou que precise de leitura de imagens — até " + describe(limits.scan) + "." +
        (limits.scan.enabled === false ? " Leitura de imagens indisponível no momento." : ""),
      "Se o tipo de PDF ficar incerto, o limite inicial é de " + describe(limits.unknown) + ".",
      "As páginas do PDF ficam reservadas durante a conversão. A entrega do resultado usa essas páginas, mesmo sem download. Baixar de novo não consome páginas.",
      "Um PDF dentro dos limites ainda pode exigir revisão ou ser recusado. Se o serviço ficar indisponível, consulte o atendimento.",
    ];
  }

  function limitsPanel() {
    const list = element("ul");
    for (const text of boundaries(current.limits)) list.append(element("li", text));
    return details("Limites por PDF e uso das páginas", list);
  }

  function saveReceipt(order) {
    const lines = ["OFX Simples · Individual", "Pedido " + order.id, "Versão aceita " + order.plan_version_id,
      "Aceite em " + date(order.accepted_at), terms(order), "Pix assistido", duration(order), scope,
      "Reserva até " + date(order.reserved_until), "Situação em " + date(current.as_of),
      states[order.state], order.cancelled_at && "Cancelamento solicitado em " + date(order.cancelled_at),
      order.confirmed_at && "Pagamento confirmado em " + date(order.confirmed_at),
      order.activated_at && "Ativação em " + date(order.activated_at),
      order.period_end && "Fim do período contratado em " + date(order.period_end),
      order.refunded_at && "Devolução registrada em " + date(order.refunded_at),
      "Limites na data desta consulta", ...boundaries(current.limits),
      "Atendimento pelo formulário de contato do OFX Simples. Informe o número do pedido.",
      "Este resumo do pedido não substitui o comprovante bancário ou documento fiscal."];
    const url = URL.createObjectURL(new Blob(["\ufeff" + lines.filter(Boolean).join("\r\n")], { type: "text/plain;charset=utf-8" }));
    const download = link("Salvar", url);
    download.download = "pedido-ofx-simples.txt";
    download.click();
    setTimeout(() => URL.revokeObjectURL(url), 30000);
  }

  function quotePanel(quote) {
    const form = element("form");
    const accept = element("label");
    const check = element("input");
    check.type = "checkbox";
    check.required = true;
    check.autocomplete = "off";
    accept.append(check, "Li e aceito as condições da oferta individual (versão " + edition(quote.version) + ").");
    const submit = element("button", "Reservar por " + price(quote), "individual-primary");
    submit.type = "submit";
    form.append(accept, actions(submit, link("Voltar ao conversor", converter)));
    form.addEventListener("submit", async event => {
      event.preventDefault();
      if (busy || !check.checked || !form.isConnected) return;
      busy = true;
      submit.disabled = true;
      const intent = uncertain || { operation_id: crypto.randomUUID(), accepted_version: quote.version };
      const token = generation;
      try {
        uncertain = intent;
        const result = await request("", intent);
        if (token !== generation) return;
        selected = result.order_id;
        uncertain = null;
      } catch (error) {
        if (token !== generation) return;
        if (error.status === 409) uncertain = null;
        failure(error, true);
        return;
      } finally {
        busy = false;
        if (token !== generation && !document.hidden) void refresh();
      }
      await refresh(true);
    });
    root.append(label("Individual · Pix assistido"), title(terms(quote)), p(duration(quote)), p(scope),
      ...(current.limits.scan.enabled === false ? [p("A leitura de imagens está indisponível no momento. Se precisa converter PDFs digitalizados, aguarde antes de contratar.")] : []),
      p("Oferta por convite para uma conta verificada, sujeita à disponibilidade. Após reservar, você tem " +
        quote.reservation_minutes + " minutos para pagar. Peça os dados do Pix ao atendimento."),
      limitsPanel(), ...(email ? [p("Conta da contratação · " + email)] : []), form);
  }

  function receipts(order) {
    const list = element("ul");
    for (const receipt of order.receipts || []) {
      const row = element("li");
      row.append(p(pages(receipt.pages) + " · entrega em " + date(receipt.delivered_at)));
      if (receipt.result_until && Date.parse(receipt.result_until) <= Date.parse(current.as_of)) {
        row.append("Prazo do resultado encerrado em " + date(receipt.result_until) + ".");
      } else {
        if (receipt.result_until) row.append(p("Resultado até " + date(receipt.result_until) + "."));
        const open = link("Abrir revisão", converter + "#resultado");
        open.addEventListener("click", event => {
          try {
            sessionStorage.setItem("ofx-individual-result", JSON.stringify([order.id, receipt.job_id]));
          } catch (_) {
            event.preventDefault();
            row.append(p("Não foi possível abrir a revisão nesta aba. Fale com o atendimento."));
          }
        });
        row.append(open);
      }
      list.append(row);
    }
    return details("Entregas e prazos dos resultados", list);
  }

  function orderPanel(order) {
    const active = order.state === "active";
    const cancelled = order.cancelled_at && !["released", "refunded", "reversed"].includes(order.state);
    const askPix = order.state === "reserved" && !cancelled;
    const heading = states[order.state] || "Confira a situação com o atendimento";
    root.append(label(heading), title(active ? pages(order.available_pages) + (order.available_pages === 1 ? " disponível" : " disponíveis")
      : askPix ? "Pix de " + price(order) : terms(order)));
    if (askPix) {
      root.append(p("Reserva até " + date(order.reserved_until) + ". Depois desse horário, não pague."),
        p("Informe o pedido ao atendimento para receber os dados do Pix. Confira o destinatário, o valor e a referência antes de pagar."));
    }
    if (cancelled) root.append(p("Cancelamento solicitado em " + date(order.cancelled_at) + ". Não faça outro pagamento. Consulte o atendimento sobre o pedido e a devolução."));
    if (order.subscription_id) {
      root.append(p(pages(order.pages) + " contratadas · " + number(order.used_pages) + " usadas · " +
        number(order.reserved_pages) + " reservadas."));
      if (order.compensated_pages) root.append(p("Páginas já devolvidas ao saldo deste período — " + number(order.compensated_pages) + "."));
      if (order.in_progress) root.append(p("Há um envio em andamento. Atualize a situação antes de converter de novo."));
    }
    if (order.confirmed_at) root.append(p("Pagamento confirmado em " + date(order.confirmed_at) + "."));
    if (order.period_end) root.append(p("Fim do período contratado em " + date(order.period_end) + ". Sem renovação automática."));
    const next = {
      awaiting_reconciliation: "Não pague. A confirmação está em aberto. Se já pagou, peça a conferência do crédito.",
      paid: "A ativação está pendente e o período já começou. Não repita o Pix. Consulte o atendimento.",
      expired: "A franquia venceu. Uma nova contratação é opcional e depende de disponibilidade.",
      review: "O crédito precisa de conferência. O acesso não foi liberado. Não pague novamente.",
      released: "Não pague por esta reserva. Se enviou um Pix, peça a conferência ao atendimento.",
      reversed: "Este pedido não dá acesso à conversão. Consulte o atendimento sobre o pagamento.",
      refunded: "Devolução registrada em " + date(order.refunded_at) + ". Confira o extrato da conta de origem.",
    }[order.state];
    if (next && !cancelled) root.append(p(next));
    if (active && !order.available_pages) root.append(p("Sem páginas disponíveis. Confira as reservas e o consumo antes de enviar outro PDF."));
    if (active && order.available_pages && !order.in_progress) root.append(link("Converter PDF", converter, true));
    root.append(element("p", "Pedido " + order.id, "individual-ref"));
    if (askPix) root.append(link("Solicitar dados do Pix ao atendimento", support), p("Já pagou? Não repita o Pix. A confirmação é manual."));
    const refreshAction = button(askPix ? "Consultar pagamento" : "Atualizar situação", () => refresh(true), !active);
    root.append(actions(refreshAction, button("Salvar comprovante do pedido", () => saveReceipt(order))));
    if (order.receipts?.length) root.append(receipts(order));
    root.append(details("Condições e aceite", p(terms(order) + " · Pix assistido."), p(duration(order)), p(scope),
      p("Aceite em " + date(order.accepted_at) + " · versão " + edition(order.plan_version_id) + "."),
      ...(order.activated_at ? [p("Ativação em " + date(order.activated_at) + ".")] : [])), limitsPanel());
    root.append(link("Atendimento, cancelamento ou devolução", support));
    if (current.quote) root.append(actions(link("Conferir nova contratação", checkout)));
  }

  function showFocus() {
    const target = root.querySelector("h1,h2") || root;
    target.tabIndex = -1;
    target.focus({ preventScroll: true });
    root.scrollIntoView({ block: "start", behavior: "instant" });
  }

  function failure(error, submitted = false) {
    clearProjection();
    const auth = !holder || [401, 403].includes(error.status);
    if (mode === "plans" || mode === "converter" || (mode === "checkout" && !isCheckout) ||
        (mode === "account" && error.status === 404 && location.hash !== "#individual")) {
      root.hidden = true;
      root.replaceChildren();
      return;
    }
    root.hidden = false;
    const text = auth ? "Entre na conta usada para fazer o pedido."
      : submitted && error.status === 409 ? "A reserva não foi aceita. Consulte seus pedidos e a disponibilidade atual."
      : "Não foi possível confirmar a situação. Consulte o pedido antes de pagar ou de fazer uma nova reserva.";
    root.replaceChildren(title(auth ? "Confira sua conta" : "Confira o pedido"), p(text),
      auth ? link("Entrar", "./login.html?next=%2Fclient-area.html", true)
        : button("Consultar meus pedidos", () => refresh(true), true),
      actions(link("Falar com o atendimento", support)));
    if (submitted) showFocus();
  }

  function render() {
    root.replaceChildren();
    const { orders, quote } = current;
    const active = orders.find(item => item.state === "active");
    const pending = orders.find(item => ["reserved", "paid", "review", "awaiting_reconciliation"].includes(item.state));
    const order = orders.find(item => item.id === selected) || active || pending || orders[0];
    const accountPage = mode === "account";
    if (mode === "plans" || (mode === "checkout" && !isCheckout)) {
      document.body.toggleAttribute("data-individual-committed", Boolean(current.has_commitment));
      if (mode === "checkout") {
        root.hidden = !current.has_commitment;
        if (!root.hidden) root.append(title("Confira seu pedido individual"),
          p("Há uma reserva, pagamento ou período em aberto. Consulte sua conta antes de contratar outro plano."),
          link("Consultar pedido", account, true));
        return;
      }
    }
    root.hidden = !(isCheckout || order || quote);
    if (accountPage) {
      document.body.toggleAttribute("data-individual-active", Boolean(active));
      document.body.toggleAttribute("data-individual-open", Boolean(current.has_commitment));
      const shortcut = document.getElementById("individual-orders");
      shortcut.hidden = !order;
      shortcut.textContent = order ? "Consultar pedidos individuais (" + orders.length + ")" : "";
      const profile = document.getElementById("individual-profile");
      profile.hidden = !active;
      onUpdate?.(current);
    }
    if (mode === "converter" || mode === "plans" || (accountPage && !order)) {
      if (active) {
        root.append(p("Individual · " + pages(active.available_pages) + " de " + number(active.pages) +
          " até " + date(active.ends_at) + "."), link("Ver consumo e limites", account));
      } else if (pending) {
        root.append(p(states[pending.state] + "."), link("Consultar pedido", account));
      } else if (quote) {
        root.append(p(terms(quote) + " · " + period(quote) + " desde a confirmação do Pix."),
          link("Ver condições da opção individual", checkout));
      } else if (order) {
        root.append(p(states[order.state] + "."), link("Consultar pedido", account));
      }
      onUpdate?.(current);
      return;
    }
    if (isCheckout && quote && !selected) {
      quotePanel(quote);
    } else if (order) {
      if (orders.length > 1) {
        const select = element("select");
        const field = element("label", "Pedido");
        for (const item of orders) {
          const option = element("option", date(item.accepted_at) + " · " + item.id.slice(-6));
          option.value = item.id;
          option.selected = order.id === item.id;
          select.append(option);
        }
        select.addEventListener("change", () => { selected = select.value; render(); showFocus(); });
        field.append(select);
        root.append(field);
      }
      orderPanel(order);
      if (isCheckout) root.append(actions(link("Ir para minha conta", account)));
    } else {
      root.append(title(current.availability === "full" ? "Não há vagas disponíveis" : "Opção indisponível nesta conta"),
        p("Você pode voltar ao conversor ou conferir seus pedidos na área do cliente."),
        actions(link("Voltar ao conversor", converter, true), link("Consultar pedidos", account)));
    }
  }

  function clearProjection() {
    root?.replaceChildren();
    if (root) root.hidden = true;
    current = null;
    document.body.removeAttribute("data-individual-committed");
    onUpdate?.(null);
    if (mode === "account") {
      document.body.removeAttribute("data-individual-active");
      document.body.removeAttribute("data-individual-open");
      const shortcut = document.getElementById("individual-orders");
      shortcut.hidden = true;
      shortcut.textContent = "";
      document.getElementById("individual-profile").hidden = true;
    }
  }

  function clear() {
    generation++;
    clearTimeout(timer);
    clearProjection();
    cleared = true;
  }

  async function refresh(focus = false) {
    if (!holder || busy) return;
    const token = ++generation;
    clearTimeout(timer);
    root.setAttribute("aria-busy", "true");
    try {
      const data = await request("/overview");
      if (token !== generation) return;
      if (!Array.isArray(data.orders)) throw new Error("invalid");
      const q = data.quote;
      if (q && !(q.starts_on === "payment_confirmation" && q.renewal === "manual" &&
            q.payment === "assisted_pix" && q.channel === "html" && q.file_type === "pdf" &&
            q.max_files === 1 && q.ocr === "standard" && q.currency === "BRL" && q.version &&
            [q.price_cents, q.pages, q.duration_hours, q.reservation_minutes].every(n => Number.isSafeInteger(n) && n > 0))) {
        throw new Error("unknown terms");
      }
      current = data;
      if (current.orders.length && !current.quote) uncertain = null;
      if (uncertain && current.quote?.version !== uncertain.accepted_version) uncertain = null;
      render();
      const deadlines = data.orders.flatMap(item => item.state === "reserved" ? [item.reserved_until] :
        item.state === "active" ? [item.ends_at] : []);
      const delay = Math.min(...deadlines.map(value => Date.parse(value) - Date.parse(data.as_of)));
      if (Number.isFinite(delay) && delay > 0) timer = setTimeout(() => {
        clear();
        void refresh();
      }, Math.min(delay + 200, 2147483647));
      if (focus || (mode === "account" && location.hash === "#individual" && !root.hidden)) showFocus();
      return data;
    } catch (error) {
      if (token === generation) failure(error);
    } finally {
      if (token === generation) root.removeAttribute("aria-busy");
    }
  }

  function connect(user, update) {
    if (!root || !user?.user_id) return;
    if (holder && user.user_id !== holder) {
      clear();
      uncertain = selected = null;
    }
    holder = user.user_id;
    email = user.email;
    onUpdate = update;
    return refresh();
  }

  async function recover(analysisId) {
    let pair;
    if (analysisId) {
      for (const order of current?.orders || []) {
        const receipt = order.receipts?.find(item => item.analysis_id === analysisId);
        if (receipt) pair = [order.id, receipt.job_id];
      }
    } else {
      pair = JSON.parse(sessionStorage.getItem("ofx-individual-result"));
      sessionStorage.removeItem("ofx-individual-result");
      history.replaceState(null, "", location.pathname + location.search);
    }
    if (!Array.isArray(pair) || pair.length !== 2 || !pair.every(id => /^[a-zA-Z0-9_-]+$/.test(id))) throw new Error("receipt");
    return request("/" + pair[0] + "/results/" + pair[1]);
  }

  window.OfxIndividual = { connect, clear, refresh, recover, get data() { return current; }, checkout, account, terms };
  if (!root) return;
  window.addEventListener("pagehide", clear);
  window.addEventListener("pageshow", event => { if (event.persisted && holder) void refresh(); });
  document.addEventListener("visibilitychange", () => {
    if (!holder) return;
    if (document.hidden) clear();
    else if (!document.hidden && cleared) {
      cleared = false;
      void refresh();
    }
  });
  if (isCheckout) {
    root.hidden = false;
    root.textContent = "Consultando sua conta…";
    session.getCurrentUser().then(user => user ? connect(user) : failure({ status: 401 })).catch(failure);
  }
})();
