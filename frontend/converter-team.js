(function () {
  "use strict";
  const session = window.OfxSession;
  const section = document.getElementById("team-section");
  const summary = document.getElementById("team-summary");
  const people = document.getElementById("team-people");
  const invite = document.getElementById("team-invite");
  const status = document.getElementById("team-status");
  const nav = document.getElementById("team-nav");
  const refresh = document.getElementById("team-refresh");
  let teamRole = null;
  let refreshingView = false;
  let latestLoad = 0;
  const date = new Intl.DateTimeFormat("pt-BR", { dateStyle: "short" });
  const dateTime = new Intl.DateTimeFormat("pt-BR", { dateStyle: "short", timeStyle: "short" });
  const pages = (n) => n === 1 ? "1 página" : n + " páginas";

  function element(tag, text, css) {
    const node = document.createElement(tag);
    if (text) node.textContent = text;
    if (css) node.className = css;
    return node;
  }

  async function request(path, method = "GET", body) {
    const response = await session.request(session.apiBase + "/client/team" + path, {
      method, cache: "no-store",
      headers: method === "GET" ? {} : { "Content-Type": "application/json", "X-OFX-Equipe": "web" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    if (method === "GET" && (response.status === 404 || response.status === 401)) return null;
    const data = await response.json();
    if (!response.ok) {
      const error = new Error(typeof data.detail === "string" ? data.detail : "Confira os dados e tente novamente.");
      error.status = response.status;
      throw error;
    }
    return data;
  }

  async function action(button, task) {
    if (refresh.disabled) return;
    people.inert = true;
    invite.inert = true;
    refresh.disabled = true;
    button.disabled = true;
    status.textContent = "";
    try {
      const message = await task();
      const refreshed = await load();
      document.dispatchEvent(new Event("ofx-team-updated"));
      if (refreshed) status.textContent = message;
    } catch (error) {
      status.textContent = error.message || "Não foi possível atualizar a equipe.";
    } finally {
      people.inert = false;
      invite.inert = false;
      refresh.disabled = false;
      button.disabled = false;
    }
  }

  function inputForm(container, labelText, type, buttonText, submit) {
    const form = element("form", "", "team-controls");
    const label = element("label", labelText);
    const input = element("input");
    input.type = type;
    const button = element("button", buttonText, "client-action");
    button.type = "submit";
    label.append(input);
    form.append(label, button);
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      action(button, () => submit(input.value.trim()));
    });
    container.append(form);
    return input;
  }

  function seatCard(person, limit) {
    const card = element("article", "", "account-info-card");
    const role = person.former ? "Acesso removido" : !person.id ? "Titular" : person.user_id ? "Colaborador" : "Convite pendente";
    card.append(element("h3", person.name || person.email), element("p", person.name ? role + " · " + person.email : role));
    if (person.user_id) {
      const activity = person.operations === 1 ? "1 processamento" : person.operations + " processamentos";
      card.append(element("p", person.last_at ? pages(person.used) + " no ciclo · " + activity +
        " · Última atividade em " + dateTime.format(new Date(person.last_at)) : "Ainda não usou páginas neste ciclo."));
    } else {
      card.append(element("p", "Válido até " + dateTime.format(new Date(person.expires_at)) + "."));
    }
    if (person.id) {
      const path = "/seats/" + encodeURIComponent(person.id);
      const cap = inputForm(card, "Teto de páginas por ciclo (opcional)", "number", "Salvar teto", async (value) => {
        await request(path, "PUT", { cap: value === "" ? null : Number(value) });
        return "Teto atualizado.";
      });
      cap.min = 0;
      cap.max = limit;
      cap.placeholder = "Usar saldo da equipe";
      cap.defaultValue = person.page_cap ?? "";
      const remove = element("button", person.user_id ? "Remover acesso" : "Cancelar convite", "client-action client-action-secondary");
      remove.type = "button";
      remove.onclick = () => {
        if (window.confirm(remove.textContent + " de " + person.email + "?")) {
          action(remove, async () => {
            await request(path, "DELETE");
            return person.user_id ? "Acesso removido." : "Convite cancelado.";
          });
        }
      };
      card.append(remove);
    }
    return card;
  }

  function enter(seat, ticket) {
    return request("/invitations/" + encodeURIComponent(seat) + "/accept", "POST", ticket ? { ticket } : {});
  }

  async function load(background = false) {
    const version = ++latestLoad;
    let data = await request("");
    if (!data || version !== latestLoad) return false;
    const saved = sessionStorage.getItem("ofx_team_invitation");
    const pending = data.invitation_pending;
    const localInvites = data.local_preview ? data.invitations : [];
    let invitationError;
    if (saved || pending || localInvites.length === 1) {
      try {
        if (saved) {
          const [seat, ticket] = saved.split(".");
          await enter(seat, ticket);
          sessionStorage.removeItem("ofx_team_invitation");
        } else if (pending) {
          await request("/invitation-context/accept", "POST", {});
        } else {
          await enter(localInvites[0].id);
        }
        data = await request("");
        if (!data) return false;
        document.dispatchEvent(new Event("ofx-team-updated"));
      } catch (error) {
        invitationError = error;
        if (saved && error.status >= 400 && error.status < 500 && error.status !== 403) {
          sessionStorage.removeItem("ofx_team_invitation");
        }
      }
    }
    const invitations = data.invitations || [];
    teamRole = data.role;
    const owner = teamRole === "owner";
    document.getElementById("team-title").textContent = data.owner_email ? "Equipe de " + data.owner_email : "Equipe";
    document.getElementById("quota-heading").textContent = owner ? "Saldo da equipe no ciclo" :
      teamRole === "member" ? "Páginas disponíveis para você" : "Páginas restantes no mês";
    const quotaDetail = document.getElementById("team-quota-detail");
    quotaDetail.textContent = "";
    const limit = data.cap ?? data.limit;
    if (teamRole && limit != null) document.getElementById("quota-text").textContent = data.remaining + " / " + limit;
    document.getElementById("history-title").textContent = teamRole ? "Minhas conversões" : "Últimas Conversões";
    const historyNav = document.getElementById("history-nav");
    historyNav.href = owner ? "#team-history" : "#history-section";
    historyNav.textContent = owner ? "Conversões da equipe" : document.getElementById("history-title").textContent;
    document.getElementById("team-history").classList.toggle("hidden", !owner);
    const visible = Boolean(data.role || invitations.length || invitationError);
    section.classList.toggle("hidden", !visible);
    nav.classList.toggle("hidden", !visible);
    const editingCap = background && owner && Array.from(people.querySelectorAll("input")).some(
      (input) => input === document.activeElement || input.value !== input.defaultValue);
    if (!editingCap) people.replaceChildren();
    invite.classList.toggle("hidden", !(data.role === "owner" && data.occupied < data.seats));
    if (!visible) return true;
    if (data.role === "owner") {
      summary.textContent = data.used + " de " + pages(data.limit) + " usadas · Saldo de " + pages(data.remaining) +
        " · Renovação em " + date.format(new Date(data.reset_at)) + " · Vagas ocupadas: " + data.occupied + " de " + data.seats;
      quotaDetail.textContent = data.owner_email + " · " + pages(data.used) +
        " usadas pela equipe de um total de " + pages(data.limit) + ".";
      if (!editingCap) {
        for (const person of data.people) people.append(seatCard(person, data.limit));
      }
      const rows = document.getElementById("team-history-rows");
      rows.replaceChildren();
      for (const item of data.conversions || []) {
        const row = element("tr");
        row.append(element("td", item.filename || "Nome do arquivo indisponível"), element("td", item.email),
          element("td", dateTime.format(new Date(item.occurred_at))), element("td", String(item.pages)));
        rows.append(row);
      }
      if (!rows.children.length) {
        const row = element("tr");
        const cell = element("td", "Nenhuma conversão usou páginas da equipe neste ciclo.");
        cell.colSpan = 4;
        row.append(cell);
        rows.append(row);
      }
    } else if (data.role === "member") {
      quotaDetail.textContent = (data.cap == null ? "Você usa o saldo compartilhado." :
        "Seu teto individual é de " + pages(data.cap) + ".") + " Você usou " + pages(data.used) + " neste ciclo.";
      summary.textContent = quotaDetail.textContent + " Disponíveis para você: " + pages(data.remaining) +
        ". Renovação em " + date.format(new Date(data.reset_at)) + ".";
      if (data.cap != null && data.remaining < Math.max(0, data.cap - data.used)) {
        summary.textContent += " O saldo compartilhado limita o uso a " + pages(data.remaining) + ".";
      }
    } else if (data.local_preview && invitations.length > 1) {
      summary.textContent = "Escolha a equipe que deseja acessar.";
      for (const item of invitations) {
        const button = element("button", "Acessar equipe de " + item.owner_name, "client-action");
        button.type = "button";
        button.onclick = () => action(button, async () => {
          await enter(item.id);
          return "Você entrou na equipe.";
        });
        people.append(button);
      }
    } else {
      summary.textContent = invitations.length && !invitationError ? "Abra o link do e-mail “Convite para o plano Equipe” para entrar." : "";
    }
    if (invitationError) {
      status.textContent = invitationError.message || "Não foi possível acessar a equipe. Tente novamente.";
      if ((saved || pending) && invitationError.status === 403) {
        const switchAccount = element("a", "Entrar com outro e-mail", "client-action");
        switchAccount.href = "./login.html?force_auth=1&next=%2Fclient-area.html%23team-section";
        people.append(switchAccount);
      }
    }
    return !invitationError;
  }

  invite.onsubmit = (event) => {
    event.preventDefault();
    action(invite.querySelector("button"), async () => {
      const result = await request("/invitations", "POST", { email: invite.elements.email.value.trim() });
      invite.reset();
      return result.local_preview ? "Convite criado. Na prévia local, basta entrar com o e-mail convidado." : "Convite enviado por e-mail.";
    });
  };
  refresh.onclick = () => action(refresh, async () => "Equipe atualizada.");
  async function refreshVisibleTeam() {
    if (!teamRole || document.hidden || refresh.disabled || refreshingView) return;
    refreshingView = true;
    try {
      await load(true);
    } catch {
      // Keep the current balance visible until the next refresh.
    } finally {
      refreshingView = false;
    }
  }
  window.addEventListener("focus", refreshVisibleTeam);
  window.setInterval(refreshVisibleTeam, 30000);
  load().then(() => {
    if (window.location.hash === "#team-section") section.scrollIntoView();
    if (window.location.hash === "#team-history" && teamRole === "owner") document.getElementById("team-history").scrollIntoView();
  }).catch(() => {
    section.classList.remove("hidden");
    status.textContent = "Não foi possível consultar a equipe. Clique em Atualizar para tentar novamente.";
  });
})();
