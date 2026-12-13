(function () {
  "use strict";

  const session = window.OfxSession;
  let revision = 0;
  let panel;
  let observer;
  let active;

  function element(tag, text, className) {
    const node = document.createElement(tag);
    if (text) node.textContent = text;
    if (className) node.className = className;
    return node;
  }

  function hide() {
    revision += 1;
    active = null;
    if (observer) observer.disconnect();
    if (panel) panel.classList.add("hidden");
  }

  async function request(context, update) {
    const response = await session.request(`${session.apiBase}/acquisition-survey/${encodeURIComponent(context.processingId)}`, {
      method: update ? "PUT" : "GET", credentials: "include", cache: "no-store",
      ...(update ? { headers: { "content-type": "application/json" }, body: JSON.stringify(update) } : {}),
    });
    if (!response.ok) throw new Error("survey_unavailable");
    return response.json();
  }

  function recordExposure() {
    const context = active;
    if (!context || context.exposed || context.exposing || document.visibilityState !== "visible") return;
    const rect = panel.getBoundingClientRect();
    const width = Math.max(0, Math.min(rect.right, window.innerWidth) - Math.max(rect.left, 0));
    const height = Math.max(0, Math.min(rect.bottom, window.innerHeight) - Math.max(rect.top, 0));
    if (!rect.width || !rect.height || width * height < rect.width * rect.height * 0.5) return;
    context.exposing = true;
    void request(context, {}).then(function () {
      context.exposed = true;
      if (active === context && observer) observer.disconnect();
    }).catch(function () { /* Answer submission can retry the exposure; downloads stay independent. */ })
      .finally(function () { context.exposing = false; });
  }

  async function save(context, update, onSuccess) {
    if (active !== context || context.pending) return;
    context.pending = true;
    panel.querySelectorAll("button, select").forEach(function (node) { node.disabled = true; });
    context.status.textContent = "Salvando...";
    try {
      const result = await request(context, update);
      if (active !== context) return;
      context.data = result;
      context.pending = false;
      onSuccess();
    } catch (_error) {
      if (active !== context) return;
      context.pending = false;
      panel.querySelectorAll("button, select").forEach(function (node) { node.disabled = false; });
      context.status.textContent = "Não foi possível salvar. Tente novamente ou continue com o download.";
    }
  }

  function render(context, focus) {
    if (active !== context) return;
    panel.replaceChildren();
    const title = element("h3", "Ajude a melhorar o OFX Simples");
    title.id = "acquisition-survey-title";
    panel.appendChild(title);
    context.status = element("p");
    context.status.setAttribute("role", "status");
    if (context.data.complete) {
      context.status.textContent = "Obrigado! Suas respostas foram salvas.";
      panel.appendChild(context.status);
      return;
    }
    panel.appendChild(element("p", "5 perguntas sobre sua rotina. Responder é opcional e você pode baixar o arquivo a qualquer momento."));
    const actions = element("div", "", "survey-actions");
    if (!context.started) {
      const start = element("button", "Responder à pesquisa", "btn btn-primary");
      start.type = "button";
      start.addEventListener("click", function () {
        context.started = true;
        context.index = context.data.questions.findIndex(function (question) { return !context.data.answers[question.id]; });
        render(context, true);
      });
      actions.appendChild(start);
      const privacy = element("details");
      privacy.appendChild(element("summary", "Como usamos as respostas"));
      privacy.appendChild(element("p", "Usaremos as respostas para entender seu perfil de uso e melhorar o serviço. Elas ficam associadas à sua conta ou a este navegador, sem incluir o conteúdo dos arquivos. Responder não autoriza mensagens de marketing."));
      panel.appendChild(privacy);
    } else {
      const questions = context.data.questions;
      const question = questions[context.index];
      panel.appendChild(element("p", `Pergunta ${context.index + 1} de ${questions.length}`, "survey-progress"));
      const label = element("label", question.title);
      label.htmlFor = "acquisition-survey-answer";
      const select = element("select");
      select.id = label.htmlFor;
      const placeholder = element("option", "Selecione uma opção");
      placeholder.value = "";
      select.appendChild(placeholder);
      question.options.concat([{ value: "skip", label: "Prefiro não responder" }]).forEach(function (option) {
        const node = element("option", option.label);
        node.value = option.value;
        select.appendChild(node);
      });
      select.value = context.data.answers[question.id] || "";
      panel.append(label, select);
      const next = element("button", context.index === questions.length - 1 ? "Concluir pesquisa" : "Continuar", "btn btn-primary");
      next.type = "button";
      next.addEventListener("click", function () {
        if (!select.value) {
          context.status.textContent = "Selecione uma opção ou escolha ‘Prefiro não responder’.";
          select.focus();
          return;
        }
        void save(context, { answers: { [question.id]: select.value } }, function () {
          context.index = Math.min(context.index + 1, questions.length - 1);
          render(context, true);
        });
      });
      actions.appendChild(next);
      if (context.index > 0) {
        const back = element("button", "Voltar", "btn btn-secondary");
        back.type = "button";
        back.addEventListener("click", function () { context.index -= 1; render(context, true); });
        actions.appendChild(back);
      }
    }
    const dismiss = element("button", "Não quero responder", "btn btn-secondary");
    dismiss.type = "button";
    dismiss.addEventListener("click", function () {
      void save(context, { dismissed: true }, function () { hide(); });
    });
    actions.appendChild(dismiss);
    panel.append(actions, context.status);
    if (focus) panel.querySelector("select, button")?.focus();
  }

  async function show(processingId, quotaMode) {
    hide();
    if (!session || !processingId || quotaMode !== "conversion") return false;
    const expectedRevision = revision;
    try {
      const user = await session.getCurrentUser();
      if (revision !== expectedRevision) return true;
      if (user && (user.quota_mode !== "conversion" || (user.plan_code && user.plan_code !== "free"))) return false;
      const context = { processingId, pending: false, started: false, index: 0 };
      const data = await request(context);
      if (revision !== expectedRevision || !data.eligible || data.complete || data.dismissed) return true;
      context.data = data;
      const container = document.querySelector("#download-section .download-summary");
      if (!container) return true;
      if (!panel) {
        panel = element("section", "", "acquisition-survey");
        panel.id = "acquisition-survey";
        panel.setAttribute("aria-labelledby", "acquisition-survey-title");
        container.appendChild(panel);
      }
      active = context;
      panel.classList.remove("hidden");
      render(context);
      if (window.IntersectionObserver) {
        observer = new IntersectionObserver(recordExposure, { threshold: [0, 0.5, 1] });
        observer.observe(panel);
      }
      recordExposure();
    } catch (_error) { /* The optional research must not interrupt conversion or downloads. */ }
    return true;
  }

  document.addEventListener("visibilitychange", recordExposure);
  window.addEventListener("scroll", recordExposure, { passive: true });
  window.addEventListener("resize", recordExposure);
  window.OfxAcquisitionSurvey = { show, hide };
}());
