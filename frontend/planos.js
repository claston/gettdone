(function () {
  const yearNode = document.getElementById("footer-year");
  const topAuthLoginLink = document.getElementById("top-auth-login-link");
  const topAuthPrimaryLink = document.getElementById("top-auth-primary-link");
  const pricingGrid = document.getElementById("pricing-grid");
  const menuToggle = document.getElementById("menu-toggle");
  const topLinks = document.getElementById("top-links");
  const signupCard = document.getElementById("plans-signup");
  const signupLink = document.getElementById("plans-signup-link");
  const session = window.OfxSession;
  const commercial = window.OfxPlanCommercial;
  const RETRYABLE_STATUS = new Set([408, 425, 429, 500, 502, 503, 504]);
  const COLD_START_TIMEOUT_MS = 5000;
  let pageUserPromise = null;
  let telemetryIdentityPromise = null;

  if (yearNode) {
    yearNode.textContent = "(c) " + new Date().getFullYear() + " OFX Simples. Todos os direitos reservados.";
  }

  function renderLoggedInTop(email) {
    if (topAuthLoginLink) topAuthLoginLink.classList.add("hidden");
    if (topAuthPrimaryLink) {
      const safe = String(email || "conta").trim() || "conta";
      const initial = safe.charAt(0).toUpperCase();
      const avatar = document.createElement("span");
      avatar.className = "top-account-avatar";
      avatar.textContent = initial;
      const label = document.createElement("span");
      label.className = "top-account-email";
      label.textContent = safe;
      const caret = document.createElement("span");
      caret.className = "top-account-caret";
      caret.textContent = "▾";
      topAuthPrimaryLink.replaceChildren(avatar, label, caret);
      topAuthPrimaryLink.classList.add("top-account-trigger");
      topAuthPrimaryLink.setAttribute("href", "./client-area.html");
    }
  }

  function renderLoggedOutTop() {
    if (topAuthLoginLink) topAuthLoginLink.classList.remove("hidden");
    if (topAuthPrimaryLink) {
      topAuthPrimaryLink.textContent = "Converter agora";
      topAuthPrimaryLink.classList.remove("top-account-trigger");
      topAuthPrimaryLink.setAttribute("href", "./ofx-convert.html");
    }
  }

  function formatPriceBRL(priceCents) {
    const amount = Number(priceCents || 0) / 100;
    return amount.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
  }

  function sleep(ms) {
    return new Promise(function (resolve) {
      window.setTimeout(resolve, ms);
    });
  }

  function isRetryableStatus(statusCode) {
    return RETRYABLE_STATUS.has(Number(statusCode || 0));
  }

  function getPageUser() {
    if (!pageUserPromise) {
      pageUserPromise = session.request(`${session.apiBase}/auth/me`).then(function (response) {
        if (response.status === 401) return null;
        if (!response.ok) throw new Error("session-unavailable");
        return response.json();
      });
    }
    return pageUserPromise;
  }

  function showSignupInvitation() {
    if (!signupCard) return;
    signupCard.classList.remove("hidden");
    if (typeof IntersectionObserver !== "function") return;
    const observer = new IntersectionObserver(function (entries) {
      if (!entries.some(function (entry) { return entry.isIntersecting && entry.intersectionRatio >= 0.5; })) return;
      observer.disconnect();
      void recordProductEvent("plans_signup_view", "free");
    }, { threshold: 0.5 });
    observer.observe(signupCard);
  }

  function ensureTelemetryIdentity() {
    if (!telemetryIdentityPromise) {
      telemetryIdentityPromise = (async function () {
        if (!session) return false;
        await session.ready();
        const currentUser = await getPageUser();
        if (currentUser) return true;
        const response = await fetch(`${session.apiBase}/auth/anonymous-session`, {
          method: "POST",
          headers: { "content-type": "application/json" },
          credentials: "include",
          keepalive: true,
          body: "{}",
        });
        return response.ok;
      })();
    }
    return telemetryIdentityPromise;
  }

  async function recordProductEvent(eventType, planCode) {
    try {
      if (!(await ensureTelemetryIdentity())) return;
      await fetch(`${session.apiBase}/telemetry/events`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        credentials: "include",
        keepalive: true,
        body: JSON.stringify({
          event_type: eventType,
          page_path: "/planos.html",
          plan_code: planCode || null,
        }),
      });
    } catch (_error) {
      // Telemetria nunca deve impedir a navegação ou a compra.
    }
  }

  async function fetchJsonWithRetry(url, init, attempts) {
    const maxAttempts = Math.max(1, Number(attempts || 1));
    let lastError = null;
    for (let attempt = 1; attempt <= maxAttempts; attempt += 1) {
      const controller = typeof AbortController === "function" ? new AbortController() : null;
      const timeoutHandle = controller
        ? window.setTimeout(function () {
            controller.abort();
          }, COLD_START_TIMEOUT_MS)
        : null;
      try {
        const response = await fetch(url, {
          ...(init || {}),
          ...(controller ? { signal: controller.signal } : {}),
        });
        const payload = await response.json().catch(function () {
          return {};
        });
        if (response.ok) {
          return payload;
        }
        if (attempt < maxAttempts && isRetryableStatus(response.status)) {
          await sleep(450 * attempt);
          continue;
        }
        throw new Error("catalog-unavailable");
      } catch (error) {
        lastError = error;
        if (attempt < maxAttempts) {
          await sleep(450 * attempt);
          continue;
        }
      } finally {
        if (timeoutHandle !== null) {
          window.clearTimeout(timeoutHandle);
        }
      }
    }
    throw lastError || new Error("catalog-unavailable");
  }

  function renderSupportBenefit(plan) {
    const isPaid = Number(plan.price_cents) > 0;
    const channel = isPaid ? "whatsapp" : "email";
    const label = isPaid ? "Suporte por WhatsApp" : "Suporte por e-mail";
    const icon = isPaid
      ? '<path d="M21 11.5a9 9 0 0 1-13.3 7.9L3 21l1.6-4.7A9 9 0 1 1 21 11.5Z" />' +
        '<path d="M8.5 7.5c-.7.2-1 1-.7 2.1.7 2.7 3.3 5.3 6 6 .9.2 1.8-.1 2.1-.8l.3-1-2.5-1.2-.8 1c-1.6-.7-2.7-1.8-3.4-3.4l1-.8-1.2-2.5Z" />'
      : '<rect x="3" y="5" width="18" height="14" rx="2" /><path d="m3 7 9 6 9-6" />';
    return `<li class="plan-support"><svg class="plan-support-icon plan-support-icon-${channel}" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">${icon}</svg>${label}</li>`;
  }

  function renderPlans(items) {
    if (!pricingGrid) return;
    const plans = Array.isArray(items) ? items.slice() : [];
    const black = plans.some(function (plan) { return commercial.isBlack(plan); });
    document.getElementById("black-friday-terms")?.classList.toggle("hidden", !black);
    const hero = document.querySelector(".hero");
    if (hero) {
      hero.classList.toggle("hero-black", black);
      hero.querySelector(".kicker").textContent = black ? "Black Friday OFX Simples · 23 a 30/11/2026" : "Planos OFX Simples";
      hero.querySelector("h1").textContent = black ? "Mais páginas. Preços especiais para o seu fechamento." : "Planos simples para converter seus PDFs em OFX";
    }
    if (!plans.length) {
      pricingGrid.innerHTML = [
        '<article class="plan-card">',
        "<h2>Planos indisponíveis</h2>",
        '<p class="price">Consulte suporte</p>',
        "<ul><li>Tente novamente em instantes</li></ul>",
        '<a class="btn btn-outline" data-product-event="plan_cta_click" href="./checkout.html">Ir para checkout</a>',
        "</article>",
      ].join("");
      return;
    }

    plans.sort(function (a, b) {
      return Number(a.price_cents || 0) - Number(b.price_cents || 0);
    });
    const featuredCode = black ? "profissional_black" : "profissional";

    pricingGrid.innerHTML = plans
      .map(function (plan) {
        const code = String(plan.code || "").toLowerCase();
        const prepaid = plan.billing_period === "prepaid_quarter";
        const isFeatured = code === featuredCode;
        const cardClass = (isFeatured ? "plan-card plan-card-featured" : "plan-card") + (prepaid ? " plan-card-prepaid" : "");
        const ctaClass = isFeatured ? "btn btn-primary" : "btn btn-outline";
        return [
          `<article class="${cardClass}">`,
          isFeatured ? '<p class="badge">Mais escolhido</p>' : "",
          prepaid ? '<p class="badge badge-prepaid">Pagamento único</p>' : "",
          `<h2>${String(plan.name || "")}</h2>`,
          `<p class="price">${formatPriceBRL(plan.price_cents)}<span>${commercial.suffix(plan)}</span></p>`,
          "<ul>",
          `<li>${Number(plan.quota_limit || 0).toLocaleString("pt-BR")} páginas por mês${prepaid ? ", durante 3 meses" : ""}</li>`,
          `<li>Tamanho máximo: ${Math.round(Number(plan.max_upload_size_bytes || 0) / (1024 * 1024))} MB por arquivo</li>`,
          renderSupportBenefit(plan),
          "</ul>",
          commercial.terms(plan) ? `<p class="plan-terms">${commercial.terms(plan)}</p>` : "",
          `<a class="${ctaClass}" data-product-event="plan_cta_click" data-plan-code="${code}" href="./checkout.html?plan=${encodeURIComponent(code)}">Quero este plano</a>`,
          "</article>",
        ].join("");
      })
      .join("");
  }

  async function loadPlansCatalog() {
    if (!pricingGrid) return;
    try {
      const apiBase = session ? session.apiBase : window.location.origin;
      const payload = await fetchJsonWithRetry(`${apiBase}/plans`, undefined, 3);
      renderPlans(payload.items || []);
    } catch (_error) {
      renderPlans([]);
    }
  }

  async function syncTopAuthBySession() {
    try {
      if (!session) return;
      const currentUser = await getPageUser();
      if (currentUser) {
        renderLoggedInTop(currentUser.email);
        void window.OfxIndividual?.connect(currentUser);
      }
      else {
        renderLoggedOutTop();
        showSignupInvitation();
      }
    } catch (_error) {
      renderLoggedOutTop();
    }
  }

  if (menuToggle && topLinks) {
    menuToggle.addEventListener("click", function () {
      const open = topLinks.classList.toggle("is-open");
      menuToggle.setAttribute("aria-expanded", open ? "true" : "false");
    });
  }

  document.addEventListener("click", function (event) {
    const target = event.target instanceof Element ? event.target.closest('[data-product-event="plan_cta_click"]') : null;
    if (!target) return;
    void recordProductEvent("plan_cta_click", String(target.getAttribute("data-plan-code") || ""));
  });

  if (signupLink) {
    signupLink.addEventListener("click", function () {
      void recordProductEvent("plans_signup_click", "free");
    });
  }

  void loadPlansCatalog();
  window.OfxWhatsApp?.create({
    containerId: "plans-support",
    linkId: "plans-whatsapp-link",
    apiBase: session ? session.apiBase : window.location.origin,
    enabled: true,
    message: "Olá! Estou na página de planos do OFX Simples e gostaria de tirar algumas dúvidas antes de escolher um plano. Podem me ajudar?",
  });
  void syncTopAuthBySession();
  void recordProductEvent("plans_view", null);
})();
