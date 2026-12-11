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
    if (method === "GET" && (response.status === 404 || response.status === 401)) return {};
    const data = await response.json();
    if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Confira os dados e tente novamente.");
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
      await load();
      document.dispatchEvent(new Event("ofx-team-updated"));
      status.textContent = message;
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
      cap.value = person.page_cap ?? "";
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

  async function load() {
    const data = await request("");
    const invitations = data.invitations || [];
    const visible = Boolean(data.role || invitations.length);
    section.classList.toggle("hidden", !visible);
    nav.classList.toggle("hidden", !visible);
    people.replaceChildren();
    invite.classList.toggle("hidden", !(data.role === "owner" && data.occupied < data.seats));
    if (!visible) return;
    if (data.role === "owner") {
      summary.textContent = data.used + " de " + pages(data.limit) + " usadas · Saldo de " + pages(data.remaining) +
        " · Renovação em " + date.format(new Date(data.reset_at)) + " · Vagas ocupadas: " + data.occupied + " de " + data.seats;
      for (const person of data.people) people.append(seatCard(person, data.limit));
    } else if (data.role === "member") {
      summary.textContent = "Você usou " + pages(data.used) + " neste ciclo. Disponíveis para você: " +
        pages(data.remaining) + ". Renovação em " + date.format(new Date(data.reset_at)) + "." +
        (data.cap == null ? "" : " Seu teto individual é de " + pages(data.cap) + ".");
    } else {
      summary.textContent = "Use o código recebido por e-mail para aceitar o convite.";
      for (const item of invitations) {
        const input = inputForm(people, "Código do convite de " + item.owner_name, "text", "Aceitar convite", async (code) => {
          await request("/invitations/" + encodeURIComponent(item.id) + "/accept", "POST", { code });
          return "Você entrou na equipe.";
        });
        input.required = true;
        input.autocomplete = "one-time-code";
      }
    }
  }

  invite.onsubmit = (event) => {
    event.preventDefault();
    action(invite.querySelector("button"), async () => {
      const result = await request("/invitations", "POST", { email: invite.elements.email.value.trim() });
      invite.reset();
      return result.local_code ? "Convite local. Código para testar o aceite: " + result.local_code : "Convite enviado por e-mail.";
    });
  };
  refresh.onclick = () => action(refresh, async () => "Equipe atualizada.");
  load().catch(() => {
    section.classList.remove("hidden");
    status.textContent = "Não foi possível consultar a equipe. Clique em Atualizar para tentar novamente.";
  });
})();
