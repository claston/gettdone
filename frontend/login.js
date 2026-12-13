(function () {
  "use strict";

  const form = document.getElementById("login-form");
  const statusMsg = document.getElementById("status-msg");
  const signupLink = document.getElementById("signup-link");
  const googleLoginBtn = document.getElementById("google-login-btn");
  const PENDING_EMAIL_KEY = "ofxsimples_pending_verification_email";
  const session = window.OfxSession;

  const invitation = new URLSearchParams(window.location.hash.slice(1)).get("equipe");
  const hasInvitation = invitation && /^[0-9a-f]{32}\.[0-9a-f]{48}$/.test(invitation);
  const invitationReady = preserveInvitation();
  if (hasInvitation || getNextPath() === "/client-area.html#team-section") {
    document.getElementById("login-description").textContent = "Entre com o e-mail que recebeu o convite da equipe.";
  }

  function setStatus(message, kind) {
    if (!statusMsg) return;
    statusMsg.textContent = message || "";
    statusMsg.className = "status";
    if (kind) statusMsg.classList.add(kind);
  }

  function getNextPath() {
    if (hasInvitation) return "/client-area.html#team-section";
    const params = new URLSearchParams(window.location.search);
    const next = String(params.get("next") || "").trim();
    if (!next.startsWith("/") || /[\\\x00-\x20\x7f]/.test(next)) return "/client-area.html";
    try {
      const destination = new URL(next, window.location.origin);
      if (destination.origin !== window.location.origin) return "/client-area.html";
      return destination.pathname + destination.search + destination.hash;
    } catch (_error) {
      return "/client-area.html";
    }
  }

  function shouldForceAuth() {
    const params = new URLSearchParams(window.location.search);
    const raw = String(params.get("force_auth") || "").trim().toLowerCase();
    return raw === "1" || raw === "true" || raw === "yes" || raw === "on";
  }

  async function bootstrapExistingSession() {
    if (!session) return;
    await invitationReady;
    if (shouldForceAuth()) {
      await session.logout();
      return;
    }
    const currentUser = await session.getCurrentUser();
    if (currentUser) await continueAfterLogin();
  }

  async function continueAfterLogin() {
    let destination = getNextPath();
    // An invitation survives email confirmation in an HttpOnly cookie, including
    // when the confirmation opens in another tab without the original next URL.
    if (destination === "/ofx-convert.html") {
      try {
        const response = await session.request(session.apiBase + "/client/team", { cache: "no-store" });
        const team = response.ok ? await response.json() : null;
        if (team && team.invitation_pending) destination = "/client-area.html#team-section";
      } catch (_error) {
        // Team availability must not block normal access to the converter.
      }
    }
    window.location.href = destination;
  }

  async function preserveInvitation() {
    if (!hasInvitation) return;
    try {
      const response = await fetch(session.apiBase + "/client/team/invitation-context", {
        method: "POST", credentials: "include",
        headers: { "Content-Type": "application/json", "X-OFX-Equipe": "web" },
        body: JSON.stringify({ invitation }),
      });
      if (!response.ok) throw new Error();
    } catch {
      throw new Error("Não foi possível abrir o convite. Recarregue esta página para tentar novamente.");
    }
    sessionStorage.removeItem("ofx_team_invitation");
    window.history.replaceState(null, "", "./login.html?next=%2Fclient-area.html%23team-section");
  }

  async function postLogin(payload) {
    if (!session) throw new Error("Cliente de sessão indisponível.");
    const response = await session.login(payload);
    const data = await response.json().catch(function () {
      return {};
    });
    if (!response.ok) {
      const detail = data && data.detail;
      const error = new Error(
        detail && typeof detail === "object" ? detail.message : detail || "Falha no login.",
      );
      error.code = detail && typeof detail === "object" ? String(detail.code || "") : "";
      throw error;
    }
    return data;
  }

  if (signupLink) {
    signupLink.href = `./signup.html?next=${encodeURIComponent(getNextPath())}`;
    if (hasInvitation) signupLink.addEventListener("click", async function (event) {
      event.preventDefault();
      try {
        await invitationReady;
        window.location.href = signupLink.href;
      } catch (error) { setStatus(error.message, "error"); }
    });
  }

  if (form) {
    form.addEventListener("submit", async function (event) {
      event.preventDefault();
      const email = document.getElementById("email");
      const password = document.getElementById("password");
      if (!(email instanceof HTMLInputElement) || !(password instanceof HTMLInputElement)) return;
      try {
        setStatus("Validando acesso...", null);
        await invitationReady;
        await postLogin({ email: email.value, password: password.value });
        setStatus("Login realizado com sucesso.", "success");
        await continueAfterLogin();
      } catch (error) {
        if (error instanceof Error && error.code === "email_verification_required") {
          sessionStorage.setItem(PENDING_EMAIL_KEY, email.value.trim());
          window.location.href = "./verificar-email.html?pending=1";
          return;
        }
        setStatus(error instanceof Error ? error.message : "Falha no login.", "error");
      }
    });
  }

  if (googleLoginBtn && session) {
    googleLoginBtn.addEventListener("click", async function () {
      try {
        await invitationReady;
        const next = encodeURIComponent(getNextPath());
        window.location.href = `${session.apiBase}/auth/google/start?next=${next}&flow=login`;
      } catch (error) { setStatus(error.message, "error"); }
    });
  }

  bootstrapExistingSession().catch((error) => setStatus(error.message, "error"));
})();
