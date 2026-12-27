(function (global) {
  "use strict";

  const LEGACY_TOKEN_KEY = "ofxsimples_user_token";
  const LEGACY_PROFILE_KEY = "ofxsimples_profile_hint";
  const LEGACY_TOKEN_COOKIE = "ofxsimples_user_token";
  const CURRENT_USER_CACHE_TTL_MS = 30 * 1000;
  let refreshPromise = null;
  let currentUserPromise = null;
  let currentUserCacheExpiresAt = 0;

  function clearCurrentUserCache() {
    currentUserPromise = null;
    currentUserCacheExpiresAt = 0;
  }

  function resolveApiBase() {
    const host = global.location.hostname;
    const port = global.location.port;
    const isLocalHost = host === "localhost" || host === "127.0.0.1";
    const isDevFrontend = isLocalHost && port !== "8000";
    if (isDevFrontend) return "http://127.0.0.1:8000";
    if (global.location.origin && global.location.origin !== "null") return global.location.origin;
    return "http://127.0.0.1:8000";
  }

  function legacyCookieDomains() {
    const host = String(global.location.hostname || "").trim().toLowerCase();
    if (host === "ofxsimples.com.br" || host.endsWith(".ofxsimples.com.br")) {
      return [".ofxsimples.com.br"];
    }
    return [];
  }

  function clearLegacyAuthArtifacts() {
    try {
      localStorage.removeItem(LEGACY_TOKEN_KEY);
      localStorage.removeItem(LEGACY_PROFILE_KEY);
    } catch (_error) {
      // Storage can be unavailable in privacy-restricted browser contexts.
    }
    const secure = global.location.protocol === "https:" ? "; Secure" : "";
    document.cookie = `${LEGACY_TOKEN_COOKIE}=; Path=/; Max-Age=0; SameSite=Lax${secure}`;
    for (const domain of legacyCookieDomains()) {
      document.cookie = `${LEGACY_TOKEN_COOKIE}=; Path=/; Max-Age=0; Domain=${domain}; SameSite=Lax${secure}`;
    }
  }

  async function ready() {
    clearLegacyAuthArtifacts();
  }

  function withSessionLock(callback) {
    return global.navigator?.locks
      ? global.navigator.locks.request("ofx-session-update", callback)
      : callback();
  }

  // Serialize rotation across tabs as well as within a tab. Another caller
  // may already have replaced the access cookie while we waited.
  async function refreshSession(checkFirst = false, headers) {
    if (!refreshPromise) {
      refreshPromise = withSessionLock(async () => {
        if (checkFirst) {
          const check = await global.fetch(`${resolveApiBase()}/auth/me`, { credentials: "include", cache: "no-store" });
          if (check.status !== 401) return check.status;
        }
        const response = await global.fetch(`${resolveApiBase()}/auth/session/refresh`, {
          method: "POST", credentials: "include", headers,
        });
        if (response.ok) clearCurrentUserCache();
        return response.status;
      }).catch(() => 503).finally(() => {
        refreshPromise = null;
      });
    }
    return refreshPromise;
  }

  async function conversionIdentity(headers) {
    const probe = () => global.fetch(`${resolveApiBase()}/auth/session/conversion`, {
      credentials: "include", cache: "no-store", headers,
    });
    let response = await probe();
    if (response.status === 401) {
      const detail = (await response.clone().json().catch(() => ({}))).detail;
      if (["access_invalid", "access_missing"].includes(detail?.code)) {
        const status = await refreshSession(true, headers);
        if (status === 200) response = await probe();
        else if (status !== 401) return new Response("{}", { status });
      }
    }
    return response;
  }

  async function confirmPreview(processingId, headers) {
    const response = await global.fetch(`${resolveApiBase()}/convert-report/${encodeURIComponent(processingId)}`, {
      method: "HEAD", credentials: "include", cache: "no-store", headers,
    });
    return response.status === 204;
  }

  async function request(input, init, options) {
    await ready();
    const settings = options || {};
    const requestInit = Object.assign({}, init || {}, { credentials: "include" });
    let response = await global.fetch(input, requestInit);
    if (response.status !== 401 || settings.refresh === false) return response;
    const original = new Headers(requestInit.headers);
    const correlation = original.get("X-Request-ID");
    const trace = original.get("X-Converter-Version") === "free-42" &&
      /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(correlation)
      ? { "X-Request-ID": correlation, "X-Converter-Version": "free-42" } : undefined;
    if ((await refreshSession(true, trace)) === 200) {
      response = await global.fetch(input, requestInit);
    }
    return response;
  }

  async function getCurrentUser() {
    const now = Date.now();
    if (currentUserPromise && currentUserCacheExpiresAt > now) {
      return currentUserPromise;
    }
    currentUserCacheExpiresAt = now + CURRENT_USER_CACHE_TTL_MS;
    currentUserPromise = request(`${resolveApiBase()}/auth/me`)
      .then(function (response) {
        if (!response.ok) return null;
        return response.json().catch(function () {
          return null;
        });
      })
      .catch(function (error) {
        clearCurrentUserCache();
        throw error;
      });
    return currentUserPromise;
  }

  async function login(payload) {
    clearCurrentUserCache();
    await ready();
    return global.fetch(`${resolveApiBase()}/auth/session/login`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      credentials: "include",
      body: JSON.stringify(payload),
    });
  }

  async function logout() {
    clearCurrentUserCache();
    await ready();
    try {
      return await global.fetch(`${resolveApiBase()}/auth/session/logout`, {
        method: "POST",
        credentials: "include",
      });
    } finally {
      clearLegacyAuthArtifacts();
    }
  }

  global.OfxSession = Object.freeze({
    get apiBase() {
      return resolveApiBase();
    },
    getCurrentUser,
    conversionIdentity,
    confirmPreview,
    login: (payload) => withSessionLock(() => login(payload)),
    logout: () => withSessionLock(logout),
    ready,
    refresh: async () => (await refreshSession()) === 200,
    request,
  });
})(window);
