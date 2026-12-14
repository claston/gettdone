(function () {
  "use strict";
  const session = window.OfxSession;
  const apiBase = session ? session.apiBase : window.location.origin;
  const links = Array.from(document.querySelectorAll("[data-product]"));
  const messages = {
    geral: "Olá! Vi a página de Produtos do OFX Simples. Tenho um pequeno escritório de contabilidade e gostaria de conhecer as soluções para a minha rotina.",
    documentos: "Olá! Vi a página de Produtos do OFX Simples e tenho interesse na Central de Documentos para o meu escritório. Podemos conversar?",
    financeiro: "Olá! Vi a página de Produtos do OFX Simples e tenho interesse na Central Financeira para o meu escritório. Podemos conversar?",
    contabil: "Olá! Vi a proposta de Lançamentos Contábeis em desenvolvimento no OFX Simples e tenho interesse em acompanhar essa solução para o meu escritório.",
  };
  let identityPromise;
  let visitRecorded = false;
  let queue = Promise.resolve();

  function analyticsAllowed() {
    try {
      const cookie = document.cookie.split(";").find(function (part) {
        return part.trim().startsWith("ofx_privacy_preferences_v1=");
      });
      return cookie && JSON.parse(decodeURIComponent(cookie.split("=").slice(1).join("="))).analytics === true;
    } catch (_) { return false; }
  }

  async function identity() {
    if (!identityPromise) identityPromise = (async function () {
      if (session && await session.getCurrentUser()) return true;
      const response = await fetch(apiBase + "/auth/anonymous-session", {
        method: "POST", credentials: "include", headers: { "Content-Type": "application/json" }, body: "{}",
      });
      return response.ok;
    })();
    return identityPromise;
  }

  async function send(type, path) {
    if (!analyticsAllowed() || !(await identity()) || !analyticsAllowed()) return false;
    const response = await fetch(apiBase + "/telemetry/events", {
      method: "POST", credentials: "include", keepalive: true,
      headers: { "Content-Type": "application/json" }, body: JSON.stringify({ event_type: type, page_path: path }),
    });
    return response.ok;
  }

  function track(product) {
    queue = queue.then(async function () {
      if (!analyticsAllowed()) return;
      if (!visitRecorded) visitRecorded = await send("products_page_view", "/produtos.html");
      if (product && visitRecorded) await send("products_whatsapp_click", "/produtos.html#" + product);
    }).catch(function () { identityPromise = null; });
  }

  async function configureContact() {
    try {
      const response = await fetch(apiBase + "/public-config", { cache: "no-store", signal: AbortSignal.timeout(7000) });
      if (!response.ok) return;
      const number = (await response.json()).whatsapp_support_number;
      if (typeof number !== "string" || !/^[1-9][0-9]{7,14}$/.test(number)) return;
      links.forEach(function (link) {
        link.href = "https://wa.me/" + number + "?text=" + encodeURIComponent(messages[link.dataset.product]);
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        if (link.dataset.product === "geral") link.textContent = "Conversar pelo WhatsApp";
      });
    } catch (_) { /* The existing contact page remains available if configuration is unavailable. */ }
  }

  links.forEach(function (link) {
    function clicked(event) {
      if (event.type === "auxclick" && event.button !== 1) return;
      if (link.hostname === "wa.me") track(link.dataset.product);
    }
    link.addEventListener("click", clicked);
    link.addEventListener("auxclick", clicked);
  });
  const menu = document.getElementById("menu-toggle");
  const navigation = document.getElementById("top-links");
  menu.addEventListener("click", function () {
    menu.setAttribute("aria-expanded", String(navigation.classList.toggle("is-open")));
  });
  navigation.addEventListener("click", function (event) {
    if (event.target.closest("a")) {
      navigation.classList.remove("is-open");
      menu.setAttribute("aria-expanded", "false");
    }
  });
  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape" && navigation.classList.contains("is-open")) {
      navigation.classList.remove("is-open"); menu.setAttribute("aria-expanded", "false"); menu.focus();
    }
  });
  if (session) session.getCurrentUser().then(function (user) {
    if (!user) return;
    document.getElementById("top-auth-login-link").classList.add("hidden");
    const account = document.getElementById("top-auth-primary-link");
    account.href = "./client-area.html"; account.textContent = "Minha conta";
  }).catch(function () {});
  window.addEventListener("ofx:privacy-changed", function () { track(); });
  track();
  void configureContact();
})();
