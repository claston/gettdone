(function () {
  "use strict";

  const session = window.OfxSession;
  const input = document.getElementById("file-input");
  const dropzone = document.getElementById("dropzone");
  const chooseFileBtn = document.getElementById("choose-file-btn");
  const emptyHint = document.getElementById("drop-hint");
  const dropzoneEmpty = document.getElementById("dropzone-empty");
  const dropzoneLoaded = document.getElementById("dropzone-loaded");
  const dropzoneFileMeta = document.getElementById("dropzone-file-meta");
  const clearFileBtn = document.getElementById("clear-file-btn");
  const selectedFile = document.getElementById("selected-file");
  const convertBtn = document.getElementById("convert-btn");
  const statusMsg = document.getElementById("status-msg");
  const processingProgress = document.getElementById("processing-progress");
  const processingProgressFill = document.getElementById("processing-progress-fill");
  const batchResultsPanel = document.createElement("div");
  batchResultsPanel.id = "batch-results-panel";
  batchResultsPanel.className = "batch-results-panel hidden";
  batchResultsPanel.setAttribute("aria-live", "polite");
  processingProgress.insertAdjacentElement("afterend", batchResultsPanel);
  const topAuthLoginLink = document.getElementById("top-auth-login-link");
  const topAuthPrimaryLink = document.getElementById("top-auth-primary-link");
  const menuToggle = document.getElementById("menu-toggle");
  const topLinks = document.getElementById("top-links");
  const quotaLockOverlay = document.getElementById("quota-lock-overlay");
  const quotaLockBadge = document.getElementById("quota-lock-badge");
  const quotaLockTitle = document.getElementById("quota-lock-title");
  const quotaLockMessage = document.getElementById("quota-lock-message");
  const quotaLockSignupLink = document.getElementById("quota-lock-signup-link");
  const quotaLockLoginLink = document.getElementById("quota-lock-login-link");
  const uploadLimitsText = document.getElementById("upload-limits-text");
  const TEXT_PDF_MAX_UPLOAD_SIZE_BYTES = 10 * 1024 * 1024;
  const TEXT_PDF_MAX_PAGES_PER_FILE = 250;

  const reviewSection = document.getElementById("review-section");
  const downloadSection = document.getElementById("download-section");
  const jumpWarning = document.getElementById("jump-warning");
  const jumpDownload = document.getElementById("jump-download");
  const downloadRisk = document.getElementById("download-risk");
  const riskText = downloadRisk.querySelector("strong");
  riskText.id = "download-risk-text";
  const downloadStatus = document.createElement("p");
  downloadStatus.className = "status";
  downloadStatus.setAttribute("role", "status");
  downloadStatus.id = "download-status";
  downloadSection.querySelector(".download-actions").after(downloadStatus);
  const feedbackPanel = document.createElement("fieldset");
  feedbackPanel.id = "conversion-feedback";
  feedbackPanel.className = "conversion-feedback hidden";
  const feedbackQuestion = document.createElement("legend");
  feedbackQuestion.textContent = "A conversão deu certo para você?";
  feedbackPanel.appendChild(feedbackQuestion);
  const feedbackHint = document.createElement("p");
  feedbackHint.textContent = "Responder é opcional.";
  feedbackPanel.appendChild(feedbackHint);
  const feedbackActions = document.createElement("div");
  feedbackActions.className = "feedback-actions";
  const feedbackButtons = ["yes", "no"].map(function (answer) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "btn feedback-button";
    const check = document.createElement("span");
    check.className = "feedback-check";
    check.textContent = "✓";
    check.setAttribute("aria-hidden", "true");
    check.hidden = true;
    button.appendChild(check);
    const label = document.createElement("span");
    label.textContent = answer === "yes" ? "Sim" : "Não";
    button.appendChild(label);
    button.dataset.answer = answer;
    button.setAttribute("aria-pressed", "false");
    button.addEventListener("click", function () { void submitConversionFeedback(answer); });
    feedbackActions.appendChild(button);
    return button;
  });
  feedbackPanel.appendChild(feedbackActions);
  const feedbackStatus = document.createElement("p");
  feedbackStatus.setAttribute("role", "status");
  feedbackPanel.appendChild(feedbackStatus);
  downloadSection.appendChild(feedbackPanel);
  const reviewRows = document.getElementById("review-rows");
  const kpis = document.getElementById("kpis");
  const addRowBtn = document.getElementById("add-row-btn");
  const rowEditor = document.createElement("dialog");
  rowEditor.id = "transaction-editor";
  rowEditor.className = "transaction-editor";
  rowEditor.setAttribute("aria-labelledby", "transaction-editor-title");
  rowEditor.setAttribute("aria-describedby", "transaction-editor-hint");
  rowEditor.innerHTML = `
    <form class="transaction-editor-form">
      <header class="transaction-editor-head">
        <div><p class="transaction-editor-eyebrow">Revisão de lançamento</p>
          <h2 id="transaction-editor-title">Editar lançamento</h2>
          <p id="transaction-editor-hint">Confira os dados com o documento original.</p>
        </div>
        <button class="transaction-editor-close" type="button" data-action="cancel-row" aria-label="Fechar edição">&#10005;</button>
      </header>
      <div class="transaction-editor-body">
        <label for="edit-transaction-date">Data
          <input id="edit-transaction-date" type="date" data-edit-field="date" required autocomplete="off" />
        </label>
        <label for="edit-transaction-document">Documento <span class="optional-label">(opcional)</span>
          <input id="edit-transaction-document" type="text" aria-label="Documento" data-edit-field="document_number" maxlength="1024" autocomplete="off" />
        </label>
        <label class="transaction-editor-history" for="edit-transaction-description">Histórico
          <textarea id="edit-transaction-description" data-edit-field="description" rows="3" required></textarea>
        </label>
        <label for="edit-transaction-credit">Crédito
          <input id="edit-transaction-credit" data-edit-field="credit" inputmode="decimal" placeholder="0,00" aria-describedby="transaction-editor-money-hint" />
        </label>
        <label for="edit-transaction-debit">Débito
          <input id="edit-transaction-debit" data-edit-field="debit" inputmode="decimal" placeholder="0,00" aria-describedby="transaction-editor-money-hint" />
        </label>
        <p id="transaction-editor-money-hint" class="transaction-editor-money-hint">Preencha apenas crédito ou débito.</p>
        <p class="transaction-editor-status" role="alert" hidden></p>
      </div>
      <footer class="transaction-editor-actions">
        <button class="btn btn-secondary" type="button" data-action="cancel-row" aria-label="Cancelar edição">Cancelar</button>
        <button class="btn btn-primary" type="submit" data-action="save-row" aria-label="Salvar edição">Salvar alterações</button>
      </footer>
    </form>`;
  document.body.appendChild(rowEditor);
  let editorSaving = false;

  const analysisIdNode = document.getElementById("analysis-id");
  const processingIdNode = document.getElementById("processing-id");
  const quotaRemainingLabelNode = document.getElementById("quota-remaining-label");
  const quotaRemainingNode = document.getElementById("quota-remaining");
  const downloadSingleBtn = document.getElementById("download-report-btn");
  const downloadOfxBtn = document.getElementById("download-ofx-btn");
  const downloadExcelBtn = document.getElementById("download-excel-btn");
  const downloadCsvBtn = document.getElementById("download-csv-btn");
  const hasDualDownloadButtons = Boolean(downloadOfxBtn && downloadExcelBtn);
  const defaultDownloadBtn = downloadSingleBtn || downloadOfxBtn;
  const ofxBalanceNotice = document.createElement("div");
  ofxBalanceNotice.id = "ofx-balance-notice";
  const balanceMessage = document.createElement("p");
  balanceMessage.className = "review-warning-card";
  balanceMessage.setAttribute("role", "note");
  balanceMessage.textContent = "O saldo final não foi confirmado. Alguns sistemas contábeis podem recusar o OFX sem esse saldo. Confira o extrato ou use Excel ou CSV.";
  ofxBalanceNotice.appendChild(balanceMessage);
  const outputFormat = hasDualDownloadButtons
    ? "ofx"
    : String(document.body.getAttribute("data-output-format") || "ofx")
      .trim()
      .toLowerCase() === "excel"
      ? "excel"
      : "ofx";
  const ofxButton = downloadOfxBtn || (outputFormat === "ofx" ? downloadSingleBtn : null);
  const ofxReimportNotice = document.createElement("p");
  ofxReimportNotice.id = "ofx-reimport-notice";
  ofxReimportNotice.setAttribute("role", "note");
  ofxReimportNotice.textContent = "Já importou este período? A identificação dos lançamentos no OFX mudou. Importar de novo pode gerar duplicidades. Confira a conta e as datas.";
  defaultDownloadBtn.classList.add("preferred-format");
  const requireAuthAccess = String(document.body.getAttribute("data-require-auth") || "").trim().toLowerCase() === "true";
  const PUBLIC_CONVERT_PATH = "./convert.html";
  const INTERNAL_LOGIN_URL = "./login.html?next=%2Fofx-convert.html&force_auth=1";
  const VIEW_STATE_KEY = `ofxsimples_ofx_convert_view_state_${outputFormat}_v1`;

  const state = {
    conversionIdentityType: null,
    analysisId: null,
    processingId: null,
    isLoading: false,
    restoredFileMeta: null,
    previewRows: [],
    originalRows: [],
    editingRowId: null,
    editDraft: null,
    analysisSnapshot: null,
    lastChangedRowId: null,
    lastChangedRowKind: null,
    rowHighlightTimer: null,
    quotaMode: "conversion",
    quotaRemaining: null,
    quotaLimit: null,
    pendingSettings: {},
    openingBalanceOverride: null,
    openingBalanceManuallyEdited: false,
    closingBalanceOverride: null,
    closingBalanceManuallyEdited: false,
    bankBranchOverride: "",
    accountNumberOverride: "",
    bankCodeOverride: "",
    progressDisplay: 0,
    progressTarget: 0,
    progressFrame: null,
    progressDriftTimer: null,
    statusPendingTimer: null,
    lastStatusAt: 0,
    quotaLockVariant: null,
    capacityRetryUntil: 0,
    capacityRetryTimer: null,
    conversionRuntime: {
      directBatchEnabled: false,
      batchMaxFiles: 1,
    },
    selectionVersion: 0,
    reviewVersion: 0,
    reviewSaving: false,
    restoredBatchLabel: "",
    batchViews: new Map(),
    activeJobId: null,
    batchResults: [],
    activeBatchFilename: null,
    activeBatchId: null,
    feedback: null,
  };
  let bankCodeOptions = [{ code: "", label: "Selecione o banco", name: "", short_name: "", aliases: [] }];

  function isPagesQuotaMode(mode) {
    return String(mode || "").toLowerCase() === "pages";
  }

  function normalizeQuotaMode(mode) {
    return isPagesQuotaMode(mode) ? "pages" : "conversion";
  }

  function inferQuotaModeFromText(value) {
    return /p[áa]ginas/i.test(String(value || "")) ? "pages" : "conversion";
  }

  function updateQuotaRemainingLabel() {
    if (!quotaRemainingLabelNode) {
      return;
    }
    quotaRemainingLabelNode.textContent = isPagesQuotaMode(state.quotaMode)
      ? "páginas restantes:"
      : "conversões restantes:";
  }

  function updateQuotaRemainingValue(remaining, limit) {
    const parsedRemaining = Number(remaining);
    const parsedLimit = Number(limit);
    const hasNumbers = Number.isFinite(parsedRemaining) && Number.isFinite(parsedLimit);
    if (quotaRemainingNode) {
      quotaRemainingNode.textContent = hasNumbers ? `${parsedRemaining} / ${parsedLimit}` : "-";
    }
    updateQuotaRemainingLabel();
  }

  function parseQuotaNumbersFromText(value) {
    const match = String(value || "").match(/(\d+)\s*\/\s*(\d+)/);
    if (!match) {
      return null;
    }
    const remaining = Number(match[1]);
    const limit = Number(match[2]);
    if (!Number.isFinite(remaining) || !Number.isFinite(limit)) {
      return null;
    }
    return { remaining, limit };
  }

  function setDownloadButtonsDisabled(isDisabled) {
    if (defaultDownloadBtn) {
      defaultDownloadBtn.disabled = isDisabled;
    }
    if (downloadOfxBtn) {
      downloadOfxBtn.disabled = isDisabled;
    }
    if (downloadExcelBtn) {
      downloadExcelBtn.disabled = isDisabled;
    }
    if (downloadCsvBtn) {
      downloadCsvBtn.disabled = isDisabled;
    }
    updateOfxNotices();
    const report = financialDocument(state.analysisSnapshot);
    if (report && !report.export.available_formats.includes("ofx")) {
      if (downloadOfxBtn) downloadOfxBtn.disabled = true;
      if (defaultDownloadBtn && outputFormat === "ofx") defaultDownloadBtn.disabled = true;
    }
  }

  function updateOfxNotices() {
    if (!ofxButton) return;
    const analysis = state.analysisSnapshot;
    const report = financialDocument(analysis);
    const showBalance = analysis && !report && !isPayablesReport(analysis) && !hasStatementAccounts(analysis) &&
      optionalBalance(state.closingBalanceOverride) === null;
    const showReimport = analysis && (report ? report.export.available_formats.includes("ofx") :
      state.previewRows.length > 0 || (!isNoActivityStatement(analysis) && analysis.transactions_total > 0));
    ofxReimportNotice.remove();
    ofxBalanceNotice.remove();
    if (showBalance && showReimport) ofxBalanceNotice.appendChild(ofxReimportNotice);
    const notice = showBalance ? ofxBalanceNotice : showReimport ? ofxReimportNotice : null;
    if (notice) downloadSection.querySelector(".download-row").before(notice);
    for (const button of downloadSection.querySelectorAll(".download-actions button")) {
      const ids = [];
      if (!downloadRisk.hidden) ids.push(riskText.id);
      if (button === ofxButton && notice) ids.push(notice.id);
      if (ids.length) button.setAttribute("aria-describedby", ids.join(" "));
      else button.removeAttribute("aria-describedby");
    }
  }

  function isDraftRowId(rowId) {
    return String(rowId || "").startsWith("row_draft_");
  }

  function resolveApiBase() {
    const host = window.location.hostname;
    const port = window.location.port;
    const isLocalHost = host === "localhost" || host === "127.0.0.1";
    const isDevFrontend = isLocalHost && port !== "8000";
    if (isDevFrontend) {
      return "http://127.0.0.1:8000";
    }
    if (window.location.origin && window.location.origin !== "null") {
      return window.location.origin;
    }
    return "http://127.0.0.1:8000";
  }

  const apiBase = resolveApiBase();
  const QUOTA_SIGNUP_URL = "./signup.html?next=%2Fclient-area.html&reason=quota";
  const QUOTA_LOGIN_URL = "./login.html?next=%2Fclient-area.html&force_auth=1";
  const QUOTA_PLANS_URL = "./planos.html?reason=quota";
  const QUOTA_SUPPORT_URL = "./contato.html?reason=quota";
  const OAUTH_DEBUG_KEY = "ofxsimples_last_google_oauth_debug";
  const ANON_FINGERPRINT_KEY = "ofxsimples_anon_fingerprint";
  const QUOTA_LOCK_VARIANT_ANONYMOUS = "anonymous-free-limit";
  const QUOTA_LOCK_VARIANT_REGISTERED = "registered-free-limit";
  let currentUser = null;
  let quotaSyncVersion = 0;

  async function syncConversionRuntime() {
    try {
      const response = await session.request(`${apiBase}/api/conversion-runtime`, {
        method: "GET", cache: "no-store", headers: journeyHeaders(),
      });
      if (!response.ok) return;
      const payload = await response.json().catch(() => ({}));
      const directBatchEnabled = Boolean(payload.direct_batch_enabled);
      const configuredLimit = Number(payload.batch_max_files || 1);
      const batchMaxFiles = directBatchEnabled && Number.isFinite(configuredLimit)
        ? Math.max(1, Math.min(12, Math.trunc(configuredLimit)))
        : 1;
      const multiFileEnabled = directBatchEnabled && batchMaxFiles > 1;
      state.conversionRuntime = {
        directBatchEnabled,
        batchMaxFiles,
      };
      input.multiple = multiFileEnabled;
      emptyHint.textContent = multiFileEnabled
        ? `Arraste até ${batchMaxFiles} PDFs aqui`
        : "Arraste o arquivo aqui";
      setSelectedFileLabel();
    } catch (_error) {
      state.conversionRuntime = { directBatchEnabled: false, batchMaxFiles: 1 };
      input.multiple = false;
    }
  }

  let anonymousSessionPromise = null;
  let owner = null;
  let sessionReady;
  let trace = newTrace();
  const pendingKey = VIEW_STATE_KEY + "_pending";
  const visitorKey = "ofx_conversion_visitor_v1";

  function newTrace() {
    if (window.crypto.randomUUID) return window.crypto.randomUUID();
    const bytes = window.crypto.getRandomValues(new Uint8Array(16));
    bytes[6] = (bytes[6] & 15) | 64;
    bytes[8] = (bytes[8] & 63) | 128;
    return Array.from(bytes, (b, i) => ([4, 6, 8, 10].includes(i) ? "-" : "") + b.toString(16).padStart(2, "0")).join("");
  }

  function journeyHeaders() {
    return { "X-Request-ID": trace, "X-Converter-Version": "free-42",
      ...(owner ? { "X-Conversion-Owner": owner.binding } : {}) };
  }

  function readTab(key) {
    try { return JSON.parse(sessionStorage.getItem(key)); } catch (_) { return null; }
  }

  function writeTab(key, value) {
    try {
      sessionStorage.removeItem(key);
      if (value) sessionStorage.setItem(key, JSON.stringify(value));
    } catch (_) { /* Continuity in memory still works without browser storage. */ }
  }

  async function probeOwner() {
    const response = await session.conversionIdentity(journeyHeaders());
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw buildApiError(response.status, payload.detail);
    if (payload.identity_type === "missing") return null;
    if (!["user", "anonymous"].includes(payload.identity_type) || !/^[0-9a-f]{32}$/.test(payload.binding)) {
      throw buildApiError(503, null);
    }
    return payload;
  }

  async function ensureAnonymousSession() {
    if (anonymousSessionPromise) return anonymousSessionPromise;
    const start = async () => {
      const existing = await probeOwner();
      if (existing) return existing;
      if (owner || readTab(visitorKey) || readTab(pendingKey) || loadViewState()) {
        throw buildApiError(401, { code: "identity_missing" });
      }
      let legacyFingerprint;
      try { legacyFingerprint = String(localStorage.getItem(ANON_FINGERPRINT_KEY) || "").trim(); } catch (_) {}
      const response = await fetch(apiBase + "/auth/anonymous-session", {
        method: "POST", credentials: "include",
        headers: { "content-type": "application/json", ...journeyHeaders() },
        body: JSON.stringify({ legacy_fingerprint: legacyFingerprint || null }),
      });
      if (!response.ok) throw buildApiError(response.status, (await response.json().catch(() => ({}))).detail);
      // A successful POST cannot prove the browser accepted the HttpOnly cookie.
      const confirmed = await probeOwner();
      if (confirmed?.identity_type !== "anonymous") throw buildApiError(401, { code: "anonymous_invalid" });
      try { localStorage.removeItem(ANON_FINGERPRINT_KEY); } catch (_) {}
      return confirmed;
    };
    anonymousSessionPromise = window.navigator.locks
      ? window.navigator.locks.request("ofx-anonymous-start", start) : start();
    try { return await anonymousSessionPromise; } finally { anonymousSessionPromise = null; }
  }

  async function confirmOwner() {
    await sessionReady;
    if (!owner) throw buildApiError(401, { code: "identity_missing" });
    await confirmRestoredOwner();
  }

  function supportCode(stage = "session") {
    const prefix = { session: "S", prepare: "P", create: "C", upload: "E", submit: "I", retry: "R",
      poll: "A", legacy: "D", edit: "V", export: "B", processing: "L" }[stage];
    return " Código de atendimento " + prefix + "-" + trace.slice(0, 13).toUpperCase() + ".";
  }

  function sessionMessage(error) {
    if (error?.code === "identity_changed") return "A sessão mudou. Volte à conta ou ao navegador usado no início.";
    if (error?.code === "anonymous_invalid" || error?.code === "identity_missing" && owner?.identity_type !== "user" ||
        error?.status === 401 && !error.code && owner?.identity_type === "anonymous") {
      return owner?.identity_type === "anonymous"
        ? "Não foi possível confirmar sua sessão. Verifique os cookies no navegador usado no início."
        : "Não foi possível confirmar sua sessão. Permita os cookies ou entre na sua conta.";
    }
    if (error?.status === 401) return "Não foi possível confirmar seu acesso. Entre novamente na mesma conta em outra aba e volte para continuar.";
    if (error?.status === 429) return "Há muitas solicitações no momento. Aguarde alguns minutos e tente novamente.";
    return "Não foi possível confirmar sua sessão agora. Aguarde um momento e tente novamente.";
  }

  function hasUserSession() {
    return currentUser !== null;
  }

  function clearUserSession() {
    currentUser = null;
  }

  function persistOAuthDebug(payload) {
    try {
      sessionStorage.setItem(
        OAUTH_DEBUG_KEY,
        JSON.stringify({
          ...payload,
          at: new Date().toISOString(),
        }),
      );
    } catch (_error) {
      // no-op
    }
  }

  async function consumeLogoutQueryFlag() {
    const url = new URL(window.location.href);
    const rawLogout = String(url.searchParams.get("logout") || "").trim().toLowerCase();
    const shouldLogout = rawLogout === "1" || rawLogout === "true" || rawLogout === "yes" || rawLogout === "on";
    if (!shouldLogout) {
      return false;
    }
    currentUser = null;
    const response = await session.logout();
    if (!response.ok) throw buildApiError(response.status, null);
    clearViewState();
    writeTab(pendingKey, null);
    url.searchParams.delete("logout");
    const cleaned = `${url.pathname}${url.search}${url.hash}`;
    window.history.replaceState({}, "", cleaned);
    return true;
  }

  function syncQuotaAuthLinks() {
    if (quotaLockSignupLink) {
      quotaLockSignupLink.setAttribute("href", QUOTA_SIGNUP_URL);
    }
    if (quotaLockLoginLink) {
      quotaLockLoginLink.setAttribute("href", QUOTA_LOGIN_URL);
    }
  }

  function setQuotaLockActions(primaryLabel, primaryHref, secondaryLabel, secondaryHref) {
    if (quotaLockSignupLink) {
      quotaLockSignupLink.textContent = primaryLabel || "";
      quotaLockSignupLink.setAttribute("href", primaryHref || QUOTA_SIGNUP_URL);
    }
    if (quotaLockLoginLink) {
      quotaLockLoginLink.textContent = secondaryLabel || "";
      quotaLockLoginLink.setAttribute("href", secondaryHref || QUOTA_LOGIN_URL);
      quotaLockLoginLink.classList.toggle("hidden", !secondaryLabel);
    }
  }

  const quotaExit = quotaLockOverlay.querySelector(".quota-exit");
  quotaLockOverlay.addEventListener("keydown", (event) => {
    if (event.key !== "Tab") return;
    if (event.shiftKey && event.target === quotaLockSignupLink) {
      event.preventDefault();
      quotaExit.focus();
    } else if (!event.shiftKey && event.target === quotaExit) {
      event.preventDefault();
      quotaLockSignupLink.focus();
    }
  });

  // Escape offers a way out without changing the quota lock.
  quotaLockOverlay.addEventListener("cancel", (event) => {
    event.preventDefault();
    quotaExit.focus();
  });

  function openQuotaLockOverlay(variant) {
    state.quotaLockVariant = variant || null;
    if (quotaLockOverlay) {
      if (variant) {
        quotaLockOverlay.dataset.variant = variant;
      } else {
        delete quotaLockOverlay.dataset.variant;
      }
      quotaLockOverlay.classList.remove("hidden");
      quotaLockOverlay.classList.add("is-open");
      if (!quotaLockOverlay.open) {
        if (typeof quotaLockOverlay.showModal === "function") quotaLockOverlay.showModal();
        else quotaLockOverlay.setAttribute("open", "");
      }
      quotaLockSignupLink.focus();
    }
    document.body.classList.add("quota-locked");
    convertBtn.disabled = true;
  }

  async function getSessionValidationState() {
    try {
      const resolvedUser = session ? await session.getCurrentUser() : null;
      currentUser = resolvedUser;
      persistOAuthDebug({
        stage: "ofx_convert_auth_me_result",
        path: window.location.pathname,
        hasSession: Boolean(resolvedUser),
      });
      return resolvedUser ? "valid" : "missing";
    } catch (_error) {
      persistOAuthDebug({
        stage: "ofx_convert_auth_me_network_error",
        path: window.location.pathname,
      });
      return "unknown";
    }
  }

  function redirectToInternalLogin() {
    window.location.replace(INTERNAL_LOGIN_URL);
  }

  async function enforceAuthenticatedAccess() {
    if (!requireAuthAccess) {
      return true;
    }
    const sessionState = await getSessionValidationState();
    if (sessionState !== "valid") {
      clearUserSession();
      redirectToInternalLogin();
      return false;
    }
    return true;
  }

  function parseDownloadFilenameFromContentDisposition(headerValue) {
    const raw = String(headerValue || "").trim();
    if (!raw) {
      return "";
    }
    const utf8Match = raw.match(/filename\*=UTF-8''([^;]+)/i);
    if (utf8Match && utf8Match[1]) {
      try {
        return decodeURIComponent(utf8Match[1].trim());
      } catch (_error) {
        return utf8Match[1].trim();
      }
    }
    const quotedMatch = raw.match(/filename=\"([^\"]+)\"/i);
    if (quotedMatch && quotedMatch[1]) {
      return quotedMatch[1].trim();
    }
    const plainMatch = raw.match(/filename=([^;]+)/i);
    if (plainMatch && plainMatch[1]) {
      return plainMatch[1].trim();
    }
    return "";
  }

  function buildFallbackDownloadFilename(extension) {
    const safeExtension = String(extension || "").trim().toLowerCase();
    const { file_name } = getCurrentFileMeta();
    const rawName = String(file_name || "").trim();
    if (rawName) {
      const stem = rawName.replace(/\.[^/.]+$/, "").trim();
      if (stem) {
        return `${stem}.${safeExtension}`;
      }
    }
    const processingId = state.processingId || state.analysisId;
    if (processingId) {
      return `ofxsimples-${processingId}.${safeExtension}`;
    }
    return `ofxsimples-convert.${safeExtension}`;
  }

  function buildIdentityQueryParams() {
    return new URLSearchParams();
  }

  function formatCurrency(value) {
    const scope = state.analysisSnapshot?.document_parts?.[0]?.statement_account;
    const currency = scope?.ofx_native && /^[A-Z]{3}$/.test(scope.currency) ? scope.currency : null;
    if (!currency) {
      return Number(value || 0).toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    }
    return new Intl.NumberFormat("pt-BR", {
      style: "currency", currency, currencyDisplay: currency === "BRL" ? "symbol" : "code",
      minimumFractionDigits: 2, maximumFractionDigits: 2,
    }).format(Number(value || 0));
  }

  function formatDate(value) {
    const raw = String(value || "").trim();
    const match = raw.match(/^(\d{4})-(\d{2})-(\d{2})$/);
    if (!match) {
      return raw || "-";
    }
    const [, year, month, day] = match;
    return `${day}-${month}-${year}`;
  }

  function normalizeDateInput(value) {
    const raw = String(value || "").trim();
    const isoMatch = raw.match(/^(\d{4})-(\d{2})-(\d{2})$/);
    if (isoMatch) {
      return raw;
    }
    const brMatch = raw.match(/^(\d{2})-(\d{2})-(\d{4})$/);
    if (brMatch) {
      const [, day, month, year] = brMatch;
      return `${year}-${month}-${day}`;
    }
    return null;
  }

  function toIsoDateInputValue(value) {
    const raw = String(value || "").trim();
    if (!raw) {
      return "";
    }
    if (/^\d{4}-\d{2}-\d{2}$/.test(raw)) {
      return raw;
    }
    const brMatch = raw.match(/^(\d{2})-(\d{2})-(\d{4})$/);
    if (brMatch) {
      const [, day, month, year] = brMatch;
      return `${year}-${month}-${day}`;
    }
    return "";
  }

  function applyDateInputMask(value) {
    const digits = String(value || "").replace(/\D/g, "").slice(0, 8);
    if (digits.length <= 2) {
      return digits;
    }
    if (digits.length <= 4) {
      return `${digits.slice(0, 2)}-${digits.slice(2)}`;
    }
    return `${digits.slice(0, 2)}-${digits.slice(2, 4)}-${digits.slice(4)}`;
  }

  function formatFileSize(bytes) {
    const value = Number(bytes || 0);
    if (value < 1024) {
      return `${value} B`;
    }
    if (value < 1024 * 1024) {
      return `${(value / 1024).toFixed(1)} KB`;
    }
    return `${(value / (1024 * 1024)).toFixed(2)} MB`;
  }

  function escapeAttr(value) {
    return String(value || "")
      .replace(/&/g, "&amp;")
      .replace(/"/g, "&quot;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;");
  }

  function isPdfFile(file) {
    if (!file) {
      return false;
    }
    const name = String(file.name || "").toLowerCase();
    const type = String(file.type || "").toLowerCase();
    return name.endsWith(".pdf") || type === "application/pdf";
  }

  function isQuotaLocked() {
    return document.body.classList.contains("quota-locked");
  }

  function buildApiError(status, detail) {
    const isDetailObject = detail && typeof detail === "object" && !Array.isArray(detail);
    const message = isDetailObject
      ? String(detail.message || detail.detail || "Falha ao converter arquivo.")
      : String(detail || "Falha ao converter arquivo.");
    const error = new Error(message);
    error.status = Number(status || 0);
    error.detail = detail;
    error.code = isDetailObject && typeof detail.code === "string" ? detail.code : null;
    return error;
  }

  function resolveSseFailedStatus(code) {
    const normalized = String(code || "").trim().toLowerCase();
    if (["weekly_quota_exceeded", "monthly_pages_quota_exceeded", "team_pages_unavailable"].includes(normalized)) {
      return 429;
    }
    if (normalized === "file_too_large") {
      return 413;
    }
    return 400;
  }

  function formatResetAt(resetAtRaw) {
    const parsed = new Date(String(resetAtRaw || ""));
    if (Number.isNaN(parsed.getTime())) {
      return null;
    }
    return new Intl.DateTimeFormat("pt-BR", { dateStyle: "medium", timeStyle: "short" }).format(parsed);
  }

  function showQuotaLockOverlay(detail) {
    if (!quotaLockOverlay) {
      return;
    }
    if (quotaLockBadge) {
      quotaLockBadge.textContent = "Limite semanal atingido";
    }
    if (quotaLockTitle) {
      quotaLockTitle.textContent = "Crie sua conta para continuar convertendo";
    }
    if (quotaLockMessage) {
      quotaLockMessage.textContent = quotaMessage("weekly_quota_exceeded", detail) +
        " Entre na sua conta ou cadastre-se para consultar o limite disponível.";
    }
    setQuotaLockActions("Criar conta", QUOTA_SIGNUP_URL, "Já tenho conta", QUOTA_LOGIN_URL);
    openQuotaLockOverlay(QUOTA_LOCK_VARIANT_ANONYMOUS);
  }

  function showRegisteredQuotaUpgradeOverlay(detail) {
    if (!quotaLockOverlay) {
      return;
    }
    const safeDetail = detail && typeof detail === "object" ? detail : {};
    if (quotaLockBadge) {
      quotaLockBadge.textContent = "Limite semanal atingido";
    }
    if (quotaLockTitle) {
      quotaLockTitle.textContent = "Seu plano gratuito chegou ao limite";
    }
    if (quotaLockMessage) {
      quotaLockMessage.textContent = quotaMessage("weekly_quota_exceeded", safeDetail) +
        " Para continuar agora, consulte os planos ou fale com o suporte.";
    }
    setQuotaLockActions(
      "Ver planos",
      QUOTA_PLANS_URL,
      "Falar com suporte",
      QUOTA_SUPPORT_URL,
    );
    openQuotaLockOverlay(QUOTA_LOCK_VARIANT_REGISTERED);
  }

  function closeQuotaDialog() {
    if (!quotaLockOverlay.open) return;
    if (typeof quotaLockOverlay.close === "function") quotaLockOverlay.close();
    else quotaLockOverlay.removeAttribute("open");
  }

  function hideQuotaLockOverlay() {
    if (!quotaLockOverlay) {
      return;
    }
    const wasOpen = quotaLockOverlay.open;
    closeQuotaDialog();
    quotaLockOverlay.classList.remove("is-open");
    quotaLockOverlay.classList.add("hidden");
    delete quotaLockOverlay.dataset.variant;
    document.body.classList.remove("quota-locked");
    state.quotaLockVariant = null;
    setSelectedFileLabel();
    if (wasOpen) chooseFileBtn.focus();
  }

  function forceUnlockUi() {
    if (quotaLockOverlay) {
      closeQuotaDialog();
      quotaLockOverlay.classList.remove("is-open");
      quotaLockOverlay.classList.add("hidden");
      delete quotaLockOverlay.dataset.variant;
    }
    document.body.classList.remove("quota-locked");
    state.quotaLockVariant = null;
  }

  async function syncQuotaLockState() {
    if (!isQuotaLocked()) {
      return;
    }
    const quotaLockVariant =
      state.quotaLockVariant ||
      (quotaLockOverlay && quotaLockOverlay.dataset ? quotaLockOverlay.dataset.variant : "") ||
      "";
    const response = await session.request(apiBase + "/auth/me", { cache: "no-store" }).catch(() => null);
    if (!response || !response.ok && response.status !== 401) return;
    currentUser = response.ok ? await response.json().catch(() => null) : null;
    const sessionState = currentUser ? "valid" : "missing";
    if (quotaLockVariant === QUOTA_LOCK_VARIANT_ANONYMOUS && sessionState !== "valid") return;
    if (sessionState === "missing") {
      hideQuotaLockOverlay();
      clearUserSession();
      syncHeroAuthLinks();
      setStatus("Sua sessão expirou. Faça login novamente para continuar.", "error");
      return;
    }
    if (quotaLockVariant === QUOTA_LOCK_VARIANT_ANONYMOUS && sessionState === "valid") {
      const current = await probeOwner().catch(() => null);
      if (current?.identity_type !== "user" || state.pendingBatch || state.heldResult || state.analysisSnapshot) return;
      owner = current;
      state.createKey = null;
      state.sentUploads = null;
      await syncConversionRuntime();
      hideQuotaLockOverlay();
      syncHeroAuthLinks();
      setStatus("Conta identificada. Confira o arquivo selecionado.", "success");
    }
  }

  function setStatus(message, kind, area) {
    const destination = area === "download" ? downloadStatus : statusMsg;
    if (rowEditor.open && destination === statusMsg) {
      const editorStatus = rowEditor.querySelector(".transaction-editor-status");
      editorStatus.textContent = message;
      editorStatus.hidden = !message;
      editorStatus.classList.toggle("is-error", kind === "error");
    }
    destination.textContent = message || "";
    destination.classList.remove("error", "success");
    if (kind) {
      destination.classList.add(kind);
    }
  }

  function setStatusHtml(html, kind) {
    statusMsg.innerHTML = html || "";
    statusMsg.classList.remove("error", "success");
    if (kind) {
      statusMsg.classList.add(kind);
    }
  }

  function buildPagesLimitStatusHtml(detail) {
    const context =
      detail && typeof detail === "object" ? String(detail.ocr_context || "").trim().toLowerCase() : "";
    const reason = context === "scanned_pdf"
      ? "O PDF parece escaneado e excede o limite de páginas para essa leitura."
      : context === "unidentified_model_fallback"
        ? "Não identificamos o modelo do extrato. O PDF excede o limite de páginas para a leitura alternativa."
        : "O PDF excede o limite de páginas para essa leitura.";
    const limit = detail?.max_pages_per_file;
    const split = Number.isSafeInteger(limit) && limit > 0
      ? `Divida o PDF em partes de até ${limit === 1 ? "1 página" : `${limit} páginas`}`
      : "Divida o PDF em arquivos menores";
    return `<strong>${reason}</strong> ${split} ou escolha outro arquivo.
      <a href="./contato.html">Falar com o suporte</a> (anexo de até 2 MB).`;
  }

  function updateProgressBarUI(percent) {
    if (!processingProgress || !processingProgressFill) {
      return;
    }
    const safePercent = Math.max(0, Math.min(100, Number(percent) || 0));
    processingProgressFill.style.width = `${safePercent.toFixed(1)}%`;
  }

  function animateProgressStep() {
    if (state.progressDisplay >= state.progressTarget) {
      state.progressFrame = null;
      return;
    }
    const distance = state.progressTarget - state.progressDisplay;
    const step = Math.max(0.25, Math.min(2.25, distance * 0.16));
    state.progressDisplay = Math.min(state.progressTarget, state.progressDisplay + step);
    updateProgressBarUI(state.progressDisplay);
    state.progressFrame = window.requestAnimationFrame(animateProgressStep);
  }

  function setProgressTarget(percent) {
    const safePercent = Math.max(0, Math.min(100, Number(percent) || 0));
    if (safePercent <= state.progressTarget) {
      return;
    }
    state.progressTarget = safePercent;
    if (state.progressFrame === null) {
      state.progressFrame = window.requestAnimationFrame(animateProgressStep);
    }
  }

  function startProgressDrift() {
    if (state.progressDriftTimer !== null) {
      window.clearInterval(state.progressDriftTimer);
    }
    state.progressDriftTimer = window.setInterval(() => {
      if (!state.isLoading) return;
      if (state.progressTarget >= 95) return;
      setProgressTarget(state.progressTarget + 0.8);
    }, 260);
  }

  function setStatusSmooth(message, kind) {
    const now = Date.now();
    const minGapMs = 420;
    const elapsed = now - Number(state.lastStatusAt || 0);
    const apply = () => {
      setStatus(message, kind || null);
      state.lastStatusAt = Date.now();
    };
    if (elapsed >= minGapMs) {
      apply();
      return;
    }
    if (state.statusPendingTimer !== null) {
      window.clearTimeout(state.statusPendingTimer);
      state.statusPendingTimer = null;
    }
    state.statusPendingTimer = window.setTimeout(apply, minGapMs - elapsed);
  }

  function showProgressBar() {
    if (!processingProgress) {
      return;
    }
    processingProgress.classList.remove("hidden");
    processingProgress.setAttribute("aria-hidden", "false");
  }

  function resetProgressBar() {
    if (state.progressFrame !== null) {
      window.cancelAnimationFrame(state.progressFrame);
      state.progressFrame = null;
    }
    if (state.progressDriftTimer !== null) {
      window.clearInterval(state.progressDriftTimer);
      state.progressDriftTimer = null;
    }
    if (state.statusPendingTimer !== null) {
      window.clearTimeout(state.statusPendingTimer);
      state.statusPendingTimer = null;
    }
    state.progressDisplay = 0;
    state.progressTarget = 0;
    state.lastStatusAt = 0;
    updateProgressBarUI(0);
    if (processingProgress) {
      processingProgress.classList.add("hidden");
      processingProgress.setAttribute("aria-hidden", "true");
    }
  }

  function isUnrecognizedPdfLayoutError(message) {
    const normalized = String(message || "").toLowerCase();
    return (
      normalized.includes("pdf text was extracted, but no recognizable transaction row pattern was found") ||
      normalized.includes("pdf text was extracted, but transactions are in an unsupported table layout")
    );
  }

  function syncHeroAuthLinks(profileEmail) {
    const fallbackEmail = String(profileEmail || currentUser?.email || "conta").trim() || "conta";
    const hasSession = Boolean(String(profileEmail || "").trim() || hasUserSession());
    if (topAuthLoginLink) topAuthLoginLink.classList.toggle("hidden", hasSession);
    if (topAuthPrimaryLink) {
      if (hasSession) {
        const email = fallbackEmail;
        const initial = email.charAt(0).toUpperCase();
        const avatar = document.createElement("span");
        avatar.className = "top-account-avatar";
        avatar.textContent = initial;
        const label = document.createElement("span");
        label.className = "top-account-email";
        label.textContent = email;
        const caret = document.createElement("span");
        caret.className = "top-account-caret";
        caret.textContent = "▾";
        topAuthPrimaryLink.replaceChildren(avatar, label, caret);
        topAuthPrimaryLink.classList.add("top-account-trigger");
      } else {
        topAuthPrimaryLink.textContent = "Conversor";
        topAuthPrimaryLink.classList.remove("top-account-trigger");
      }
      const container = hasSession ? document.querySelector(".top-actions") : topLinks;
      if (topAuthPrimaryLink.parentElement !== container) container.appendChild(topAuthPrimaryLink);
      topAuthPrimaryLink.setAttribute("href", hasSession ? "./client-area.html" : PUBLIC_CONVERT_PATH);
    }
  }

  async function hydrateTopAccountEmail() {
    if (!topAuthPrimaryLink) return;
    try {
      const payload = session ? await session.getCurrentUser() : null;
      currentUser = payload;
      if (!payload) {
        syncHeroAuthLinks();
        return;
      }
      const email = String(payload.email || "conta").trim() || "conta";
      syncHeroAuthLinks(email);
    } catch (_error) {
      // Keep fallback.
    }
  }

  function markChangedRow(rowId, kind) {
    state.lastChangedRowId = rowId || null;
    state.lastChangedRowKind = rowId ? (kind || "changed") : null;
    if (state.rowHighlightTimer) {
      window.clearTimeout(state.rowHighlightTimer);
      state.rowHighlightTimer = null;
    }
    if (!rowId) {
      return;
    }
    state.rowHighlightTimer = window.setTimeout(() => {
      state.lastChangedRowId = null;
      state.lastChangedRowKind = null;
      state.rowHighlightTimer = null;
      renderRows();
    }, 1800);
  }

  function saveViewState(payload) {
    if (state.activeJobId) state.batchViews.set(state.activeJobId, payload);
    try {
      sessionStorage.setItem(VIEW_STATE_KEY, JSON.stringify(payload));
    } catch (_error) {
      // A full storage quota must not leave the previous job restorable.
      clearViewState();
    }
  }

  function loadViewState() {
    try {
      const raw = sessionStorage.getItem(VIEW_STATE_KEY);
      if (!raw) {
        return null;
      }
      const parsed = JSON.parse(raw);
      if (!parsed || typeof parsed !== "object") {
        return null;
      }
      return parsed;
    } catch (_error) {
      return null;
    }
  }

  function clearViewState() {
    try {
      sessionStorage.removeItem(VIEW_STATE_KEY);
    } catch (_error) {
      // Ignore storage failures.
    }
  }

  function getNavigationType() {
    const entries = window.performance && typeof window.performance.getEntriesByType === "function"
      ? window.performance.getEntriesByType("navigation")
      : [];
    const navigationEntry = entries && entries.length > 0 ? entries[0] : null;
    if (navigationEntry && typeof navigationEntry.type === "string") {
      return navigationEntry.type;
    }
    if (window.performance && window.performance.navigation) {
      const legacyType = window.performance.navigation.type;
      if (legacyType === 1) return "reload";
      if (legacyType === 2) return "back_forward";
      return "navigate";
    }
    return "navigate";
  }

  function getCurrentFileMeta() {
    const file = input.files && input.files[0];
    if (state.activeBatchFilename) {
      const index = state.batchResults.findIndex((item) => item.job_id === state.activeJobId);
      const activeFile = input.files?.[index];
      return {
        file_name: state.activeBatchFilename,
        file_size: activeFile ? Number(activeFile.size || 0) : null,
      };
    }
    if (file) {
      return {
        file_name: file.name || null,
        file_size: Number(file.size || 0),
      };
    }
    if (state.restoredFileMeta && state.restoredFileMeta.name) {
      return {
        file_name: state.restoredFileMeta.name,
        file_size: Number(state.restoredFileMeta.size || 0),
      };
    }
    return {
      file_name: null,
      file_size: null,
    };
  }

  function persistCurrentViewState() {
    if (!state.analysisId || !state.processingId || !state.analysisSnapshot) {
      return;
    }
    const previewRowsNoRowId = state.previewRows.map(({ rowId, ...row }) =>
      isDraftRowId(rowId) ? { ...row, rowId } : row);
    const originalRowsNoRowId = state.originalRows.map(({ rowId, ...row }) => row);
    const { file_name, file_size } = getCurrentFileMeta();
    saveViewState({
      processing_id: state.processingId,
      owner_binding: owner?.binding,
      active_job: state.activeJobId || state.restoredJobId,
      active_batch: state.activeBatchId || state.restoredBatchId,
      trace,
      analysis_id: state.analysisId,
      identity_type: state.conversionIdentityType,
      analysis: {
        ...state.analysisSnapshot,
        preview_transactions: previewRowsNoRowId,
      },
      quota_text: quotaRemainingNode.textContent || "-",
      quota_mode: state.quotaMode,
      quota_remaining: state.quotaRemaining,
      quota_limit: state.quotaLimit,
      pending_settings: state.pendingSettings,
      opening_balance_override: state.openingBalanceManuallyEdited ? state.openingBalanceOverride : null,
      closing_balance_override: state.closingBalanceManuallyEdited ? state.closingBalanceOverride : null,
      bank_branch_override: state.bankBranchOverride,
      account_number_override: state.accountNumberOverride,
      bank_code_override: state.bankCodeOverride,
      file_name,
      file_size,
      batch_label: batchLabel(),
      preview_rows: previewRowsNoRowId,
      original_rows: originalRowsNoRowId,
      editing_row_id: state.editingRowId,
      edit_draft: state.editDraft ? { ...state.editDraft } : null,
      updated_at: state.analysisSnapshot.updated_at || null,
    });
  }

  function getCapacityRetrySeconds() {
    return Math.max(0, Math.ceil((Number(state.capacityRetryUntil || 0) - Date.now()) / 1000));
  }

  function syncConvertButton() {
    const retrySeconds = getCapacityRetrySeconds();
    const hasFile = Boolean(input.files && input.files.length > 0);
    chooseFileBtn.disabled = state.isLoading;
    clearFileBtn.disabled = state.isLoading;
    convertBtn.hidden = !hasFile && !state.pendingBatch;
    document.getElementById("upload-section").classList.toggle("has-pending", Boolean(state.pendingBatch || state.heldResult));
    convertBtn.disabled = isQuotaLocked() || state.isLoading || state.unknownUpload || retrySeconds > 0 ||
      (!hasFile && !state.pendingBatch);
    if (state.pendingBatch) {
      convertBtn.textContent = state.isLoading ? "Consultando…" :
        state.pendingBatch.awaitingSubmit ? "Iniciar processamento" : "Consultar andamento";
      return;
    }
    if (state.heldResult) {
      convertBtn.textContent = "Abrir resultado";
      return;
    }
    convertBtn.textContent = state.isLoading
      ? "Convertendo..."
      : retrySeconds > 0
        ? `Tentar novamente em ${retrySeconds}s`
        : hasDualDownloadButtons ? "Converter" : outputFormat === "excel" ? "Converter para Excel" : "Converter para OFX";
  }

  function startCapacityRetryCooldown(retryAfterSeconds) {
    const version = state.selectionVersion;
    const parsedRetrySeconds = Number(retryAfterSeconds);
    const safeRetrySeconds = Number.isFinite(parsedRetrySeconds)
      ? Math.max(1, Math.min(300, parsedRetrySeconds))
      : 15;
    state.capacityRetryUntil = Date.now() + safeRetrySeconds * 1000;
    if (state.capacityRetryTimer) {
      window.clearTimeout(state.capacityRetryTimer);
    }

    function updateCapacityRetryCountdown() {
      const remainingSeconds = getCapacityRetrySeconds();
      syncConvertButton();
      if (remainingSeconds > 0) {
        if (version === state.selectionVersion) setStatus(
          `Estamos processando outros arquivos. Tente novamente em ${remainingSeconds}s. Seu arquivo continua selecionado.`,
          "error",
        );
        state.capacityRetryTimer = window.setTimeout(updateCapacityRetryCountdown, 1000);
        return;
      }
      state.capacityRetryUntil = 0;
      state.capacityRetryTimer = null;
      syncConvertButton();
      if (version === state.selectionVersion) setStatus('Você já pode tentar converter novamente.', null);
    }

    updateCapacityRetryCountdown();
  }

  function setLoading(isLoading) {
    state.isLoading = isLoading;
    syncConvertButton();
    if (!isLoading) {
      resetProgressBar();
      if (statusMsg.classList.contains("error") && !isQuotaLocked()) statusMsg.focus();
    }
  }

  function setSelectedFileLabel() {
    const files = input.files ? Array.from(input.files) : [];
    const file = files[0];
    const filesCount = files.length;
    const restoredMeta = state.restoredFileMeta;
    const hasRestoredMeta = !file && restoredMeta && restoredMeta.name;
    const multiple = input.multiple;
    chooseFileBtn.textContent = (file || hasRestoredMeta ? "Trocar PDF" : "Escolher PDF") + (multiple ? "s" : "");
    clearFileBtn.textContent = filesCount > 1 ? "Remover arquivos" : "Remover arquivo";
    selectedFile.textContent = filesCount > 1
      ? `${filesCount} arquivos selecionados`
      : file
        ? `${file.name} (${formatFileSize(file.size)})`
      : hasRestoredMeta
        ? `${restoredMeta.name} (${formatFileSize(restoredMeta.size)})`
        : "Nenhum arquivo selecionado";
    syncConvertButton();
    if (dropzoneEmpty && dropzoneLoaded && dropzoneFileMeta) {
      if (file) {
        state.restoredFileMeta = null;
        dropzone.classList.add("is-filled");
        dropzoneEmpty.classList.add("hidden");
        dropzoneLoaded.classList.remove("hidden");
        dropzoneFileMeta.textContent = filesCount > 1
          ? `${filesCount} PDFs prontos para conversão`
          : `${file.name} - ${formatFileSize(file.size)}`;
      } else if (hasRestoredMeta) {
        dropzone.classList.add("is-filled");
        dropzoneEmpty.classList.add("hidden");
        dropzoneLoaded.classList.remove("hidden");
        dropzoneFileMeta.textContent = `${restoredMeta.name} - ${formatFileSize(restoredMeta.size)}`;
      } else {
        dropzone.classList.remove("is-filled");
        dropzoneEmpty.classList.remove("hidden");
        dropzoneLoaded.classList.add("hidden");
        dropzoneFileMeta.textContent = "Pronto para conversão";
      }
    }
  }

  function resetConversionSession(options) {
    const silent = Boolean(options && options.silent);
    state.selectionVersion += 1;
    shieldResults(false, false);
    state.pendingBatch = null;
    state.createKey = null;
    state.sentUploads = null;
    state.unknownUpload = false;
    state.heldResult = null;
    writeTab(pendingKey, null);
    if (state.reviewSaving) setReviewSaving(false);
    state.batchViews.clear();
    state.activeJobId = null;
    state.restoredJobId = null;
    state.restoredBatchId = null;
    state.restoredBatchLabel = "";
    setStatus("", null, "download");
    if (!options?.keepSelection) input.value = "";
    if (state.rowHighlightTimer) {
      window.clearTimeout(state.rowHighlightTimer);
      state.rowHighlightTimer = null;
    }
    state.analysisId = null;
    state.processingId = null;
    state.conversionIdentityType = null;
    state.feedback = null;
    feedbackPanel.classList.add("hidden");
    if (window.OfxCoursePromotion) window.OfxCoursePromotion.hide();
    if (window.OfxAcquisitionSurvey) window.OfxAcquisitionSurvey.hide();
    state.restoredFileMeta = null;
    state.previewRows = [];
    state.originalRows = [];
    state.editingRowId = null;
    state.editDraft = null;
    state.analysisSnapshot = null;
    setEditorBusy(false);
    syncRowEditor();
    state.lastChangedRowId = null;
    state.lastChangedRowKind = null;
    state.pendingSettings = {};
    state.openingBalanceOverride = null;
    state.openingBalanceManuallyEdited = false;
    state.closingBalanceOverride = null;
    state.closingBalanceManuallyEdited = false;
    state.bankBranchOverride = "";
    state.accountNumberOverride = "";
    state.bankCodeOverride = "";
    state.batchResults = [];
    state.activeBatchFilename = null;
    state.activeBatchId = null;
    batchResultsPanel.innerHTML = "";
    batchResultsPanel.classList.add("hidden");
    markChangedRow(null);
    if (addRowBtn) addRowBtn.disabled = true;
    setDownloadButtonsDisabled(true);
    reviewRows.innerHTML = "";
    kpis.innerHTML = "";
    reviewSection.classList.add("hidden");
    downloadSection.classList.add("hidden");
    if (analysisIdNode) analysisIdNode.textContent = "-";
    if (processingIdNode) processingIdNode.textContent = "-";
    setLoading(false);
    setSelectedFileLabel();
    clearViewState();
    if (silent) {
      setStatus("", null);
      return;
    }
    setStatus("Arquivo removido. Selecione outro PDF para continuar.", null);
  }

  function clearSelectedFile() {
    resetConversionSession({ silent: false });
    chooseFileBtn.focus();
  }

  function resolveConvertedPages(analysis) {
    if (statementScope(analysis)) {
      const pages = analysis.document_parts.filter((part) => part.included_in_statement)
        .flatMap((part) => part.pages || []);
      if (pages.length) return String(new Set(pages).size);
    }
    const metrics = analysis && typeof analysis === "object" ? analysis.pdf_processing_metrics : null;
    const pageCount = metrics && typeof metrics === "object" ? Number(metrics.page_count) : NaN;
    if (Number.isFinite(pageCount) && pageCount > 0) {
      return String(Math.trunc(pageCount));
    }
    return "1";
  }

  function optionalBalance(value) {
    if (value == null || typeof value === "boolean" || String(value).trim() === "") return null;
    const numeric = Number(value);
    return Number.isFinite(numeric) ? numeric : null;
  }

  function toMoneyInputValue(value) {
    const numeric = optionalBalance(value);
    if (numeric === null) return "";
    return numeric.toLocaleString("pt-BR", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    });
  }

  function parsePtBrMoney(value) {
    const raw = String(value || "").trim();
    if (!raw) {
      return null;
    }

    let normalized = raw.replace(/\s+/g, "");
    let negative = false;

    if (normalized.startsWith("(") && normalized.endsWith(")")) {
      negative = true;
      normalized = normalized.slice(1, -1);
    }
    if (/[dD]$/.test(normalized)) {
      negative = true;
      normalized = normalized.slice(0, -1);
    }
    if (normalized.startsWith("-")) {
      negative = true;
      normalized = normalized.slice(1);
    }
    if (normalized.startsWith("+")) {
      normalized = normalized.slice(1);
    }

    if (!/^(?:\d+|\d{1,3}(?:\.\d{3})+)(?:,\d+)?$/.test(normalized)) return null;
    const parsed = parseMoneyInput(normalized.replace(/\./g, ""));
    if (parsed === null) return null;
    return negative ? -parsed : parsed;
  }

  function normalizeDigits(value) {
    return String(value || "").replace(/\D+/g, "");
  }

  function normalizeDashedNumeric(value, maxLeft, maxRight) {
    const sanitized = String(value || "").replace(/[^\d-]/g, "");
    const firstHyphen = sanitized.indexOf("-");
    if (firstHyphen < 0) {
      return normalizeDigits(sanitized).slice(0, maxLeft);
    }
    const left = normalizeDigits(sanitized.slice(0, firstHyphen)).slice(0, maxLeft);
    const right = normalizeDigits(sanitized.slice(firstHyphen + 1)).slice(0, maxRight);
    if (!right) {
      return `${left}-`;
    }
    return `${left}-${right}`;
  }

  function bankIdentifierForEdit(value) {
    if (financialDocument(state.analysisSnapshot)) return normalizeDigits(value);
    return value.trim().replace(/^([0-9]+)[.-]([0-9])$/, "$1$2");
  }

  function normalizeBankBranchDisplay(value) {
    if (!financialDocument(state.analysisSnapshot)) return String(value || "");
    return normalizeDashedNumeric(value, 4, 1);
  }

  function normalizeAccountDisplay(value) {
    if (!financialDocument(state.analysisSnapshot)) return String(value || "");
    // BCB DICT: up to 20 digits, including the check digit. Preserve leading zeros.
    const sanitized = String(value || "").replace(/[^\d-]/g, "");
    const hyphen = sanitized.indexOf("-");
    if (hyphen < 0) return normalizeDigits(sanitized).slice(0, 20);
    const checkDigit = normalizeDigits(sanitized.slice(hyphen + 1)).slice(0, 1);
    const account = normalizeDigits(sanitized.slice(0, hyphen)).slice(0, 20 - checkDigit.length);
    return `${account}-${checkDigit}`;
  }

  function normalizeTextToken(value) {
    const raw = String(value || "").trim().toLowerCase();
    if (!raw) {
      return "";
    }
    const folded = raw.normalize("NFD").replace(/[\u0300-\u036f]/g, "");
    return folded.replace(/[^a-z0-9]+/g, " ").trim();
  }

  function isOpeningBalanceRow(row) {
    if (row?.statement_account?.ofx_native) return false;
    const normalized = normalizeTextToken(row && row.description);
    return normalized === "saldo anterior" || normalized === "saldo inicial";
  }

  function inferBankCodeFromLayout(layoutName) {
    const normalized = normalizeTextToken(String(layoutName || "").replace(/[_-]+/g, " "));
    if (!normalized) {
      return "";
    }
    for (const option of bankCodeOptions) {
      const candidates = [
        option.name,
        option.short_name,
        ...(Array.isArray(option.aliases) ? option.aliases : []),
      ];
      for (const candidate of candidates) {
        const token = normalizeTextToken(candidate);
        if (!token) continue;
        if (matchesWholeTokenPhrase(normalized, token)) {
          return String(option.code || "");
        }
      }
    }
    return "";
  }

  function matchesWholeTokenPhrase(source, phrase) {
    const normalizedSource = ` ${normalizeTextToken(source)} `;
    const normalizedPhrase = normalizeTextToken(phrase);
    if (!normalizedPhrase) {
      return false;
    }
    return normalizedSource.includes(` ${normalizedPhrase} `);
  }

  function resolveInitialBankCode(analysis, preferredOverride) {
    const overrideCode = normalizeDigits(preferredOverride || "").slice(0, 3);
    if (overrideCode) {
      return overrideCode;
    }
    const analysisBankCode = normalizeDigits((analysis && analysis.bank_code) || "").slice(0, 3);
    if (analysisBankCode) {
      return analysisBankCode;
    }
    if (analysis?.pdf_processing_metrics?.statement_issuer_source) return "";
    return inferBankCodeFromLayout((analysis && analysis.layout_inference_name) || "");
  }

  function resolveOfxAccountType(analysis) {
    return String((analysis && analysis.ofx_account_type) || "").trim().toLowerCase();
  }

  function hasStatementAccounts(analysis) {
    return Boolean(analysis && Array.isArray(analysis.document_parts) &&
      analysis.document_parts.some((part) => part.statement_account));
  }

  function accountLabel(scope) {
    return [
      scope.ofx_native && (scope.bank_code || scope.fid) && `Banco ${scope.bank_code || scope.fid}`,
      scope.bank_branch && `Agência ${scope.bank_branch}`,
      scope.account_number && `${scope.ofx_kind === "CCACCTFROM" ? "Cartão" : "Conta"} ${scope.account_number}`,
      scope.ofx_native && scope.account_type === "SAVINGS" && "Poupança",
      scope.ofx_native && scope.account_type === "CHECKING" && "Conta corrente",
      scope.ofx_native && scope.currency,
      scope.ofx_native && scope.period_start && scope.period_start.split("-").reverse().join("/"),
    ].filter(Boolean).join(" · ") || "Conta não informada";
  }

  function ofxReviewNotice(scope) {
    const review = scope.ofx_review || scope.account_review;
    if (!review) return "";
    const warnings = [];
    if (review.difference) {
      warnings.push(`O saldo calculado é ${formatCurrency(review.calculated_closing_balance)}. A diferença em relação ao saldo impresso é de ${formatCurrency(Math.abs(review.difference))}.`);
    } else if (review.net_change) {
      const direction = review.net_change > 0 ? "aumentou" : "diminuiu";
      warnings.push(`O líquido dos lançamentos ${direction} ${formatCurrency(Math.abs(review.net_change))} em relação ao original.`);
    }
    if (scope.account_review) {
      if (review.outside_start) warnings.push("Há lançamento antes do início do período do extrato.");
      if (review.outside_end) warnings.push("Há lançamento depois do fim do período do extrato.");
    } else if (review.outside_start || review.outside_end) {
      warnings.push("Há uma data fora do período original. O OFX ficará sem o limite de período afetado.");
    }
    if (!warnings.length) warnings.push("Os lançamentos foram alterados.");
    if (scope.ledger_asof || scope.available_balance) warnings.push("Os saldos são do extrato original.");
    warnings.push("Confira os lançamentos antes de exportar.");
    return warnings.join(" ");
  }

  function renderAccountKpis(analysis) {
    const rows = state.previewRows.length ? state.previewRows : analysis.preview_transactions || [];
    const derived = buildDerivedSummaryFromRows(rows);
    const accounts = analysis.document_parts.filter((part) => part.statement_account);
    const balances = accounts.map((part) => {
      const scope = part.statement_account;
      const current = rows.find((row) => row.statement_account?.block_id === scope.block_id)?.statement_account || scope;
      const notice = ofxReviewNotice(current);
      if (scope.ofx_native) {
        const observations = [
          ["Saldo contábil", scope.closing_balance, scope.ledger_asof],
          ["Saldo disponível", scope.available_balance?.amount, scope.available_balance?.asof],
        ].filter(([, amount]) => amount != null).map(([label, amount, date]) =>
          `<p>${label} em ${escapeAttr(date.slice(0, 8).replace(/(....)(..)(..)/, "$3/$2/$1"))} · ${formatCurrency(amount)}</p>`
        ).join("");
        return `<article class="kpi"><p class="kpi-label">${escapeAttr(accountLabel(scope))}</p>
          ${observations}${notice ? `<p role="alert">${escapeAttr(notice)}</p>` : ""}</article>`;
      }
      const opening = part.opening_balance == null ? "Não informado" : formatCurrency(part.opening_balance);
      const closing = part.closing_balance == null ? "Não informado" : formatCurrency(part.closing_balance);
      return `<article class="kpi"><p class="kpi-label">${escapeAttr(accountLabel(scope))}</p>
        <p>Saldo anterior impresso: ${escapeAttr(opening)}</p><p>Saldo final impresso: ${escapeAttr(closing)}</p>
        ${notice ? `<p role="alert">${escapeAttr(notice)}</p>` : ""}</article>`;
    }).join("");
    kpis.innerHTML = `${buildReviewWarningsMarkup(analysis)}
      ${accounts.length > 1 ? '<p class="kpi-hint">Os extratos estão separados nos lançamentos e nos arquivos para download.</p>' : ""}
      <article class="kpi"><p class="kpi-label">Transações</p><p class="kpi-value">${derived.transactionsTotal}</p></article>
      <article class="kpi"><p class="kpi-label">Entradas${accounts.length > 1 ? " (todas as contas)" : ""}</p><p class="kpi-value">${formatCurrency(derived.totalInflows)}</p></article>
      <article class="kpi"><p class="kpi-label">Saídas${accounts.length > 1 ? " (todas as contas)" : ""}</p><p class="kpi-value">${formatCurrency(derived.totalOutflows)}</p></article>
      ${balances}`;
  }

  function renderKpis(analysis) {
    if (hasStatementAccounts(analysis)) {
      renderAccountKpis(analysis);
      return;
    }
    if (financialDocument(analysis)) {
      renderFinancialDocumentKpis(analysis);
      return;
    }
    if (isPayablesReport(analysis)) {
      renderPayablesKpis(analysis);
      return;
    }
    const hasPreviewRows = Array.isArray(state.previewRows) && state.previewRows.length > 0;
    const derived = hasPreviewRows
      ? buildDerivedSummaryFromRows(state.previewRows)
      : {
          transactionsTotal: Number((analysis && analysis.transactions_total) || 0),
          totalInflows: Number((analysis && analysis.total_inflows) || 0),
          totalOutflows: Number((analysis && analysis.total_outflows) || 0),
          netTotal: Number((analysis && analysis.net_total) || 0),
        };
    const pagesConverted = resolveConvertedPages(analysis);
    const openingBalance = optionalBalance(state.openingBalanceOverride);
    const closingBalance = optionalBalance(state.closingBalanceOverride);
    const reviewWarningsMarkup = buildReviewWarningsMarkup(analysis);

    const inflows = formatCurrency(derived.totalInflows);
    const outflows = formatCurrency(derived.totalOutflows);
    const balancesUnavailable = hasUnavailableBalanceBounds(analysis);
    const openingBalanceValue = balancesUnavailable || openingBalance === null ? "" : toMoneyInputValue(openingBalance);
    const closingBalanceValue = balancesUnavailable || closingBalance === null ? "" : toMoneyInputValue(closingBalance);
    const isOfxFlow = outputFormat === "ofx";
    const isCreditCardFlow = isOfxFlow && resolveOfxAccountType(analysis) === "credit_card";
    const bankBranchValue = escapeAttr(normalizeBankBranchDisplay(state.bankBranchOverride));
    const accountNumberValue = escapeAttr(normalizeAccountDisplay(state.accountNumberOverride));
    const bankCodeValue = String(state.bankCodeOverride || "").trim();
    const bankOptionsMarkup = bankCodeOptions.map((item) => {
      const selected = item.code === bankCodeValue ? " selected" : "";
      return `<option value="${item.code}"${selected}>${item.label}</option>`;
    }).join("");
    const ofxMetaRow = isOfxFlow
      ? `
      <div class="ofx-meta-row">
        <div class="ofx-meta-fields">
          <label>Banco<select id="bank-code-select" class="kpi-edit-input">${bankOptionsMarkup}</select></label>
          <label>Agência<input id="bank-branch-input" class="kpi-edit-input" type="text" inputmode="numeric" placeholder="Agência (ex: 1234-5)" value="${bankBranchValue}" /></label>
          <label>Conta<input id="account-number-input" class="kpi-edit-input" type="text" inputmode="numeric" placeholder="Conta (ex: 123456-7)" value="${accountNumberValue}" /></label>
        </div>
      </div>
      `
      : "";

    kpis.innerHTML = `
      ${reviewWarningsMarkup}
      ${ofxMetaRow}
      <article class="kpi">
        <p class="kpi-label">Transações</p>
        <p class="kpi-value">${derived.transactionsTotal}</p>
      </article>
      <article class="kpi">
        <p class="kpi-label">Páginas convertidas</p>
        <p class="kpi-value">${pagesConverted}</p>
      </article>
      <article class="kpi">
        <p class="kpi-label">Entradas</p>
        <p class="kpi-value">${inflows}</p>
      </article>
      <article class="kpi">
        <p class="kpi-label">Saídas</p>
        <p class="kpi-value">${outflows}</p>
      </article>
      <article class="kpi">
        <p class="kpi-label">Saldo anterior</p>
        ${
          isOfxFlow
            ? `<p class="kpi-value-editable"><input id="opening-balance-input" aria-label="Saldo anterior" class="kpi-edit-input" type="text" inputmode="decimal" placeholder="Não informado" value="${openingBalanceValue}"${balancesUnavailable ? " disabled" : ""} /></p>`
            : `<p class="kpi-value">${balancesUnavailable || openingBalance === null ? "Não informado" : formatCurrency(openingBalance)}</p>`
        }
      </article>
      <article class="kpi">
        <p class="kpi-label">Saldo final</p>
        ${
          isOfxFlow
            ? `<p class="kpi-value-editable"><input id="closing-balance-input" aria-label="Saldo final" class="kpi-edit-input" type="text" inputmode="decimal" placeholder="Não informado" value="${closingBalanceValue}"${balancesUnavailable ? " disabled" : ""} /></p>`
            : `<p class="kpi-value">${balancesUnavailable || closingBalance === null ? "Não informado" : formatCurrency(closingBalance)}</p>`
        }
      </article>
    `;
  }

  function isPayablesReport(analysis) {
    return Boolean(analysis && analysis.document_type === "accounts_payable_report");
  }

  function financialObservationValue(item) {
    if (item.observation_type === "investment_monthly_summary") {
      const labels = { applications: "Aplicações", redemptions: "Resgates", paid_income: "Rendimentos pagos",
        withheld_irrf: "IRRF", withheld_iof: "IOF", month_income: "Rendimento do mês",
        provisioned_income: "Rendimentos provisionados", principal: "Saldo atual" };
      return Object.entries(item.amounts || {}).map(([key, value]) =>
        `${escapeAttr(labels[key] || key)}: ${value == null ? "Não informado" : formatCurrency(Number(value))}`).join("; ");
    }
    if (item.observation_type === "investment_fund_quote") return escapeAttr((item.attributes || {}).unit_quote || "Não informado");
    if (item.observation_type === "investment_fund_performance") return `${escapeAttr((item.attributes || {}).rate_percent || "0")}%`;
    const value = Object.values(item.amounts || {})[0];
    if (value != null && Number.isFinite(Number(value))) return formatCurrency(Number(value));
    return escapeAttr((item.attributes || {}).printed_value || "Não informado");
  }

  function financialObservationDate(item) {
    return item.dates.as_of || item.dates.period_end
      ? formatDate(item.dates.as_of || item.dates.period_end)
      : escapeAttr((item.attributes || {}).statement_month || "Não informado");
  }

  function financialObservationLabel(item) {
    const attrs = item.attributes || {};
    return escapeAttr([attrs.fund_name || attrs.product, attrs.label || "Posição do período"].filter(Boolean).join(" — "));
  }

  function financialDocument(analysis) {
    return analysis && analysis.financial_document ? analysis.financial_document : null;
  }

  function renderFinancialDocumentKpis(analysis) {
    const report = financialDocument(analysis);
    const observations = Array.isArray(report.observations) ? report.observations : [];
    const failed = report.validations.filter((item) => item.status === "failed").length;
    const fiscal = report.document_type === "fiscal_summary";
    const labels = { receivables_report: "Títulos recebidos", investment_statement: "Investimentos", fiscal_summary: "Resumo fiscal",
      accounts_payable_report: "Contas a pagar", accounts_receivable_report: "Contas a receber" };
    const titleReport = ["accounts_payable_report", "accounts_receivable_report"].includes(report.document_type);
    const summaryOnly = report.events.length === 0 && observations.length > 0;
    const perBlock = report.metadata && report.metadata.summary_scope === "per_block";
    const stonePayments = (report.evidence || []).includes("stone_payment_receipt_rows");
    const positionCount = report.metadata && report.metadata.product === "CDB" ? Number(report.metadata.position_count) : null;
    const hasPositionCount = Number.isInteger(positionCount) && positionCount > 0;
    const periodAmounts = Object.assign({}, ...observations.map((item) => item.amounts || {}));
    const hasPeriodFlows = ["applications", "net_redemptions"].every((key) =>
      Object.prototype.hasOwnProperty.call(periodAmounts, key));
    const summaryAmount = (key) => periodAmounts[key] == null ? "Não informado" : formatCurrency(Number(periodAmounts[key]));
    const fundPositions = Array.isArray(report.evidence) && report.evidence.includes("btg_fund_positions_and_lots");
    const fields = report.export.requires_destination_account ? `
      <div class="ofx-meta-row">
        <p class="kpi-hint">Conta de destino dos recebimentos para exportação OFX</p>
        <div class="ofx-meta-fields">
          <select id="bank-code-select" class="kpi-edit-input" aria-label="Banco de destino">${bankCodeOptions.map((item) =>
            `<option value="${item.code}"${item.code === state.bankCodeOverride ? " selected" : ""}>${item.label}</option>`).join("")}</select>
          <input id="bank-branch-input" class="kpi-edit-input" aria-label="Agência de destino" placeholder="Agência" value="${escapeAttr(state.bankBranchOverride || "")}" />
          <input id="account-number-input" class="kpi-edit-input" aria-label="Conta de destino" placeholder="Conta" value="${escapeAttr(state.accountNumberOverride || "")}" />
        </div>
      </div>` : "";
    const total = report.events.reduce((sum, event) => sum + Number(event.amount || 0), 0);
    kpis.innerHTML = `
      <section class="review-warning-card" role="status">
        <h3>${escapeAttr(labels[report.document_type] || "Relatório financeiro")}</h3>
        <p>${escapeAttr(report.notice)}</p>
        ${failed ? `<p>${failed === 1 ? "Uma verificação apontou diferença" : `${failed} verificações apontaram diferenças`}. Confira os detalhes no Excel.</p>` : ""}
        <p>Os campos de origem são preservados. Confira datas, valores e situações no Excel.</p>
      </section>${fields}
      <article class="kpi"><p class="kpi-label">${hasPositionCount ? "Posições de CDB" : summaryOnly ? "Campos do resumo" : "Eventos listados"}</p><p class="kpi-value">${hasPositionCount ? positionCount : summaryOnly ? observations.length : report.events.length}</p></article>
      ${summaryOnly && perBlock
        ? `<article class="kpi"><p class="kpi-label">Saldos e rendimentos</p><p class="kpi-value">Por investimento e período</p><p class="kpi-hint">Confira cada posição na tabela e no Excel.</p></article>`
        : stonePayments
        ? `<article class="kpi"><p class="kpi-label">Valor dos repasses listados</p><p class="kpi-value">${formatCurrency(total)}</p></article>`
        : summaryOnly
        ? `<article class="kpi"><p class="kpi-label">${hasPeriodFlows ? "Aplicações no período" : "Saldo bruto final"}</p><p class="kpi-value">${summaryAmount(hasPeriodFlows ? "applications" : "closing_gross")}</p></article>
           <article class="kpi"><p class="kpi-label">${hasPeriodFlows ? "Resgates líquidos no período" : "Saldo líquido final"}</p><p class="kpi-value">${summaryAmount(hasPeriodFlows ? "net_redemptions" : "closing_net")}</p></article>`
        : titleReport
        ? `<article class="kpi"><p class="kpi-label">Valor dos títulos</p><p class="kpi-value">${formatCurrency(total)}</p></article>
           <article class="kpi"><p class="kpi-label">Saldo em aberto informado</p><p class="kpi-value">${report.events.every((event) => event.amounts.outstanding != null) ? formatCurrency(report.events.reduce((sum, event) => sum + Number(event.amounts.outstanding), 0)) : "Não informado"}</p></article>`
        : fiscal
        ? `<article class="kpi"><p class="kpi-label">Valor dos documentos listados</p><p class="kpi-value">${formatCurrency(total)}</p></article>`
        : `<article class="kpi"><p class="kpi-label">Recebimentos / resgates</p><p class="kpi-value">${formatCurrency(analysis.total_inflows)}</p></article>
           <article class="kpi"><p class="kpi-label">Pagamentos / aplicações</p><p class="kpi-value">${formatCurrency(Math.abs(analysis.total_outflows))}</p></article>`}
      <p class="kpi-hint">${fiscal ? "Emissão fiscal não comprova recebimento." : fundPositions ? "Posições de investimentos não representam movimentações bancárias." : "Este relatório não informa saldo da conta corrente."} Formatos: ${escapeAttr(report.export.available_formats.join(", ").toUpperCase())}.</p>`;
  }

  function renderPayablesKpis(analysis) {
    const rows = (state.previewRows || []).filter((row) => row && !row.is_deleted);
    const pending = rows.filter((row) => (row.warning_types || []).some((value) =>
      value === "accounts_payable_pending" || value === "accounts_payable_partial"
    )).length;
    const total = rows.reduce((sum, row) => sum + Math.abs(Number(row.amount) || 0), 0);
    kpis.innerHTML = `${buildReviewWarningsMarkup(analysis)}
      <article class="kpi"><p class="kpi-label">Contas listadas</p><p class="kpi-value">${rows.length}</p></article>
      <article class="kpi"><p class="kpi-label">Pagas</p><p class="kpi-value">${rows.length - pending}</p></article>
      <article class="kpi"><p class="kpi-label">Pendentes ou parciais</p><p class="kpi-value">${pending}</p></article>
      <article class="kpi"><p class="kpi-label">Valor total das contas</p><p class="kpi-value">${formatCurrency(total)}</p></article>
      <p class="kpi-hint">Este relatório não informa saldos bancários.</p>`;
  }

  function hasUnavailableBalanceBounds(analysis) {
    return Number(analysis && analysis.pdf_processing_metrics && analysis.pdf_processing_metrics.balance_bounds_unavailable) === 1;
  }

  function isNoActivityStatement(analysis) {
    return Boolean(analysis && analysis.pdf_processing_metrics &&
      Number(analysis.pdf_processing_metrics.statement_no_activity) === 1);
  }

  function statementScope(analysis) {
    const parts = Array.isArray(analysis?.document_parts) ? analysis.document_parts : [];
    const extra = parts.filter((p) => p.document_type === "additional_entries" && p.included_in_statement === false);
    if (!extra.length) return "";
    if (extra.some((part) => part.reason === "post_period_entries")) {
      return extra.map((part) => part.reason === "post_period_entries"
        ? part.scope_notice || "Os lançamentos posteriores ao período solicitado ficaram fora dos arquivos."
        : "Outra seção adicional ficou fora dos arquivos. Confira o PDF.").join(" ");
    }
    if (extra.length === 1 && extra[0].reason === "undated_grid_excluded") {
      return "Os arquivos incluem somente a primeira tabela. A outra contém um lançamento sem data confirmada. Confira possíveis repetições no PDF.";
    }
    const included = parts.filter((p) => p.included_in_statement);
    const period = included.length === 1 && included[0].period;
    const range = period?.start_date && period.end_date
      ? `Período convertido de ${formatDate(period.start_date).replaceAll("-", "/")} a ${formatDate(period.end_date).replaceAll("-", "/")}.`
      : "A conversão inclui os períodos indicados no extrato.";
    const names = { recent: "Últimos Lançamentos", future: "Lançamentos Futuros", scheduled: "Agendamentos" };
    const title = extra.length === 1 && names[extra[0].role];
    return range + (title ? ` Os lançamentos da seção “${title}” ficaram fora dos arquivos.`
      : "Os lançamentos das seções adicionais ficaram fora dos arquivos.");
  }

  // A missing date, an unpaired amount or an unreadable column can all contribute.
  // This count does not identify the cause or the number of missing movements.
  function unresolvedRowCount(analysis) {
    const raw = analysis?.pdf_processing_metrics?.ocr_unresolved_rows;
    const count = typeof raw === "number" || typeof raw === "string" ? Number(raw) : 0;
    return Number.isSafeInteger(count) && count > 0 ? count : 0;
  }

  function supportedInference(code) {
    return [
      "date_year_from_statement_period", "ocr_date_year_completed", "ocr_duplicate_sign_normalized",
      "ocr_numeric_separator_normalized", "ocr_direction_normalized", "ocr_trailing_mark_confirmed",
      "ocr_sign_stroke_overlap_confirmed", "ocr_amount_recovered_from_summary",
    ].includes(code);
  }

  function reviewCodes(analysis) {
    const codes = analysis.pdf_processing_metrics?.canonical_warning_types_list;
    const rows = Array.isArray(analysis.preview_transactions) ? analysis.preview_transactions : [];
    return [...new Set([
      ...(Array.isArray(codes) ? codes : []),
      ...rows.filter((row) => row && !row.is_deleted).flatMap((row) => Array.isArray(row.warning_types) ? row.warning_types : []),
    ])];
  }

  function buildReviewWarningsMarkup(analysis) {
    const codes = reviewCodes(analysis);
    const guidance = getReviewGuidance(analysis);
    const warnings = collectReviewWarnings(analysis, {
      codes, guidance,
      excluded: (n) => (n === 1 ? "Uma linha ficou de fora da leitura." : `${n} linhas ficaram de fora da leitura.`) +
        " Os totais podem estar incompletos. Confira o PDF antes de baixar.",
      inconsistent: (n) => n === 1 ? "O saldo de um lançamento não confere. Compare com o PDF."
        : `Os saldos de ${n} lançamentos não conferem. Compare com o PDF.`,
      sparse: (count, pages) =>
        `Encontramos ${count === 1 ? "1 transação" : `${count} transações`} em ${pages} páginas. Confira se falta algum lançamento no PDF.`,
      attachment: (pages, label, review) =>
        `${pages.length === 1 ? "Página" : "Páginas"} ${pages.join(", ")}: ${label} ficam fora dos lançamentos do extrato.${review ? " Confira o PDF original." : ""}`,
    });
    const inferenceOnly = codes.length > 0 && codes.every(supportedInference) && codes.length === warnings.length;
    const previous = analysis.original_review_guidance;
    const original = previous && previous.category !== "information" && previous.message !== guidance?.message
      ? `<p class="review-original"><strong>Leitura original</strong> · ${escapeAttr(previous.message)}
         Esta orientação é anterior às alterações. Confira a versão atual no PDF.</p>` : "";
    if (!warnings.length && !original && isNoActivityStatement(analysis) && state.previewRows.length === 0) {
      return `<section class="review-warning-card" data-review-category="information" role="status">
        <h3 class="review-warning-title">Extrato sem movimentação no período.</h3>
        <p>Você pode baixar o OFX sem lançamentos.</p>
      </section>`;
    }
    if (!warnings.length && !original) return "";
    // Keep document evidence separate from the uncertainty of individual fields.
    const fieldNotes = new Set(codes.filter((code) => /^ocr_(date|amount|description|reference)_confidence_unconfirmed$/.test(code))
      .map(mapWarningTypeExplanation));
    const list = (notes) => notes.length
      ? `<ul class="review-warning-list">${notes.map((item) => `<li>${escapeAttr(item)}</li>`).join("")}</ul>` : "";
    const documentMessages = warnings.filter((item) => !fieldNotes.has(item));
    let items = list(documentMessages);
    const fieldMessages = warnings.filter((item) => fieldNotes.has(item));
    const fieldNames = {
      ocr_date_confidence_unconfirmed: "data",
      ocr_amount_confidence_unconfirmed: "valor, centavos e sinal",
      ocr_description_confidence_unconfirmed: "histórico",
      ocr_reference_confidence_unconfirmed: "número do documento",
    };
    const fields = fieldMessages.length > 1
      ? `<p>Há dúvidas na leitura automática de ${new Intl.ListFormat("pt-BR").format(
        Object.entries(fieldNames).filter(([code]) => codes.includes(code)).map(([, name]) => name)
      )}. Compare com o original e mantenha os dados corretos.</p>
      <details><summary>Como conferir cada campo</summary>${list(fieldMessages)}</details>`
      : list(fieldMessages);
    const specific = guidance && warnings.length === 1 && warnings[0] === guidance.message;
    const partial = !isPayablesReport(analysis) && unresolvedRowCount(analysis) > 0;
    const metrics = analysis.pdf_processing_metrics || {};
    const mismatch = Number(metrics.balance_consistency_failed) > 0 || Number(analysis.statement_balance_check?.difference) ||
      codes.some((code) => ["balance_consistency_failed", "printed_summary_balance_mismatch",
        "printed_totals_differ_from_extracted_movements"].includes(code));
    let category = "validation_incomplete";
    let title = "Atenção na revisão";
    if (guidance?.category === "financial_discrepancy" || mismatch) {
      category = "financial_discrepancy";
      title = guidance?.category === category ? guidance.title : "Divergência financeira encontrada";
    } else if (partial) {
      title = "Resultado parcial";
    } else if (warnings.length === 1 && warnings[0] === statementScope(analysis)) {
      category = "information";
      title = "Período dos arquivos";
    } else if (specific) {
      category = guidance.category;
      title = guidance.title;
    } else if (inferenceOnly) {
      category = "inference";
      title = "Dados completados na leitura";
    }
    if (fields && !partial && !mismatch && category === "validation_incomplete") {
      if (!items || fieldMessages.length > 1) title = "Confira os campos sinalizados";
      else if (guidance?.category === category && warnings.every((item) => item === guidance.message || fieldNotes.has(item))) title = guidance.title;
    }
    const check = analysis.statement_balance_check;
    // Preserve the document message verbatim, including any additional account instructions.
    const textOnly = category === "validation_incomplete" && !partial && !original &&
      fieldMessages.length > 0 && codes.every((code) => /^ocr_(description|reference)_confidence_unconfirmed$/.test(code)) &&
      (!documentMessages.length || (documentMessages.length === 1 && guidance?.title === "Confira os textos marcados" &&
        documentMessages[0] === guidance.message));
    const historyOnly = textOnly && codes.length === 1 && codes[0] === "ocr_description_confidence_unconfirmed" &&
      guidance?.message === "A leitura de alguns históricos ou números de documento ficou incerta. Compare os campos marcados com o extrato antes de exportar.";
    if (historyOnly) {
      const single = analysis.preview_transactions?.filter((row) =>
        row && !row.is_deleted && row.warning_types?.includes(codes[0])).length === 1;
      title = single ? "Confira o histórico marcado" : "Confira os históricos marcados";
      items = "<p>A leitura automática pode confundir letras e números. Compare com o extrato antes de exportar.</p>";
    }
    if (partial && documentMessages.includes(mapWarningTypeExplanation("partial_statement")) &&
        documentMessages.includes(mapWarningTypeExplanation("document_period_unavailable"))) {
      // Combine only the known coverage reminders. Preserve additional document evidence.
      const coverage = new Set([mapWarningTypeExplanation("partial_statement"), mapWarningTypeExplanation("document_period_unavailable")]);
      const generic = "A cobertura do documento está incompleta ou não foi confirmada. Confira as páginas e os períodos incluídos. " +
        "O período completo não foi confirmado no documento; confira as datas inicial e final. " +
        "A validação automática não dispõe de controles suficientes para confirmar todos os dados. " +
        "Confira os lançamentos e a cobertura do período no PDF; confiança técnica reduzida, por si só, não indica erro financeiro.";
      items = list([
        ...documentMessages.filter((message) => !coverage.has(message) && message !== generic),
        "O período completo não foi confirmado. Confira as datas inicial e final, as páginas, os lançamentos e os saldos no PDF. " +
          "Se houver limite de consulta no banco, baixe o extrato consolidado completo.",
        ...(documentMessages.includes(generic)
          ? ["A leitura automática não confirmou todos os dados. Isso, por si só, não indica erro financeiro."]
          : []),
      ]);
    }
    const reading = textOnly && items ? "<p>Se os dados estiverem corretos, mantenha os originais.</p>" : fields;
    const comparison = check?.difference && [check.expected_balance, check.reported_balance, check.difference].every(Number.isFinite)
      ? `<dl class="review-comparison">${[
        ["Saldo calculado", check.expected_balance], ["Saldo informado", check.reported_balance],
        ["Diferença (informado − calculado)", check.difference],
      ].map(([label, value]) => `<div><dt>${label}</dt><dd>${formatCurrency(value)}</dd></div>`).join("")}</dl>` : "";
    return `
      <section class="review-warning-card" data-review-category="${category}"${textOnly ? ' data-review-tone="suggestion"' : ""} role="status" aria-live="polite">
        <h3 class="review-warning-title">${escapeAttr(title)}</h3>
        ${comparison}
        ${items}
        ${reading ? `<div class="review-reading">${!textOnly && items && fieldMessages.length === 1 ? "<strong>Campos a comparar com o PDF</strong>" : ""}${reading}</div>` : ""}
        ${original}
      </section>
    `;
  }

  function getReviewGuidance(analysis) {
    const guidance = analysis && analysis.review_guidance;
    if (!guidance || !["information", "validation_incomplete", "financial_discrepancy"].includes(guidance.category) ||
        typeof guidance.title !== "string" || !guidance.title.trim() ||
        typeof guidance.message !== "string" || !guidance.message.trim()) return null;
    const metrics = analysis.pdf_processing_metrics || {};
    const warnings = reviewCodes(analysis);
    if (guidance.category !== "financial_discrepancy" &&
        (Number(metrics.balance_consistency_failed) > 0 || analysis.statement_balance_check ||
         warnings.some((code) => ["balance_consistency_failed", "printed_summary_balance_mismatch"].includes(code)))) return null;
    if (guidance.category === "information" &&
        (warnings.some((code) => !["manual_review_recommended", "shared_operation_reference"].includes(code)) ||
         ["partial_statement", "opening_balance_ambiguous", "ocr_unresolved_rows", "document_period_unavailable"].some((key) => Number(metrics[key]) > 0) ||
         (analysis.document_parts || []).some((part) => part.requires_review))) return null;
    return guidance;
  }

  // Keep the plain list of findings available independently of the review UI.
  function collectReviewWarnings(analysis, options = {}) {
    const {
      codes: warningTypes = reviewCodes(analysis), guidance = getReviewGuidance(analysis),
      excluded = (n) => `${n} linha(s) ficaram fora da leitura. Os totais podem estar incompletos.`,
      inconsistent = (n) => `Saldo linha a linha com inconsistências: ${n} lançamento(s) não bateram no cálculo de saldo.`,
      sparse = (count, pages) => `Leitura parcial detectada: ${count} transações em ${pages} páginas. Confira o PDF.`,
      attachment = (pages, label, review) =>
        `Páginas ${pages.join(", ")}: ${label}, separados dos lançamentos do extrato.${review ? " Confira essas páginas no PDF original." : ""}`,
    } = options;
    const list = [];
    const metrics = analysis && typeof analysis.pdf_processing_metrics === "object" && analysis.pdf_processing_metrics
      ? analysis.pdf_processing_metrics : {};
    const insights = analysis && Array.isArray(analysis.insights) ? analysis.insights : [];
    const reviewRecommended = String(metrics.export_recommendation || "").trim().toLowerCase() === "review_recommended" ||
      warningTypes.includes("manual_review_recommended") ||
      insights.some((insight) => insight && insight.type === "pdf_export_review_recommended");
    if (isPayablesReport(analysis)) {
      list.push("Documento identificado: relatório de contas a pagar. Este documento não é um extrato bancário.");
      list.push("Os valores representam o total de cada conta. Itens pagos usam a data de pagamento; pendentes e parciais usam o vencimento e estão identificados no histórico. Todos os itens listados podem ser exportados.");
      if (analysis.pdf_processing_metrics && analysis.pdf_processing_metrics.export_recommendation_reason === "accounts_payable_filtered_report") {
        list.push("Os itens listados conferem com o subtotal de pagos, mas diferem do total geral impresso. Foram mantidos apenas os itens presentes no documento.");
      }
      return list;
    }
    const parts = analysis && Array.isArray(analysis.document_parts) ? analysis.document_parts : [];
    const documentNotices = [];
    const scope = statementScope(analysis);
    const undatedGrid = scope && parts.some((part) =>
      part?.reason === "undated_grid_excluded" && part.included_in_statement === false);
    if (scope && !(undatedGrid && guidance?.category === "validation_incomplete" && warningTypes.includes("undated_grid_excluded"))) documentNotices.push(scope);
    let documentRequiresReview = false;
    const documentLabels = { fiscal_invoice: "notas fiscais", bank_receipt: "comprovantes", unknown: "documentos não identificados", mixed: "conteúdo misturado na mesma página" };
    for (const part of parts) {
      if (!part || part.included_in_statement || part.document_type === "additional_entries" || !Array.isArray(part.pages)) {
        continue;
      }
      const label = documentLabels[part.document_type] || "outros documentos";
      documentNotices.push(attachment(part.pages, label, part.requires_review));
      if (part.requires_review) documentRequiresReview = true;
    }
    const txCount = Number((analysis && analysis.transactions_total) || 0);
    const pageCount = Number(metrics.page_count || 0);
    const parser = String(metrics.selected_parser || "").trim().toLowerCase();
    const layout = String((analysis && analysis.layout_inference_name) || "").trim().toLowerCase();
    const balanceFailed = Number(metrics.balance_consistency_failed || 0);
    const unresolvedRows = unresolvedRowCount(analysis);
    const laterEntries = scope && parts.some((part) => part?.reason === "post_period_entries");
    if (!undatedGrid && !laterEntries && (warningTypes.includes("partial_statement") || Number(metrics.partial_statement) > 0)) {
      list.push(mapWarningTypeExplanation("partial_statement"));
    }
    const intervalWarning = Number(metrics.printed_interval_discrepancies) > 0 &&
      guidance?.category === "financial_discrepancy" && !Number(analysis.statement_balance_check?.difference);
    if (warningTypes.includes("financial_validation_failed") && !intervalWarning) {
      list.push(mapWarningTypeExplanation("financial_validation_failed"));
    }
    if (warningTypes.includes("document_period_unavailable") || Number(metrics.document_period_unavailable) > 0) {
      list.push(mapWarningTypeExplanation("document_period_unavailable"));
    }
    if (warningTypes.includes("statement_blocks_not_contiguous")) {
      list.push(mapWarningTypeExplanation("statement_blocks_not_contiguous"));
    }
    if (warningTypes.includes("combined_cash_investment_balance_not_comparable")) {
      list.push("Os saldos impressos incluem conta corrente e Rende Fácil. Eles não foram usados para conferir apenas a conta corrente. Não há saldo inicial ou final mensal confirmado.");
    }
    if (warningTypes.includes("printed_summary_balance_mismatch")) {
      list.push(guidance?.category === "financial_discrepancy"
        ? "Os valores do documento foram preservados, sem ajustes para forçar o fechamento."
        : "O saldo calculado difere do saldo final impresso. Os valores foram preservados. Confira os lançamentos no PDF.");
    }
    if (unresolvedRows > 0) {
      list.unshift(excluded(unresolvedRows));
    }
    if (warningTypes.includes("opening_balance_ambiguous") && !Number(metrics.opening_balance_ambiguous)) {
      list.push(mapWarningTypeExplanation("opening_balance_ambiguous"));
    }
    if (Number(metrics.opening_balance_ambiguous || 0) > 0) {
      list.push(metrics.opening_balance_ambiguity_reason === "conflicting_printed_balances"
        ? "O extrato apresenta saldos iniciais diferentes. Confira qual saldo corresponde ao período antes de exportar."
        : "Não foi possível confirmar o saldo inicial. Confira o saldo e o período no PDF antes de exportar.");
    }
    const inferences = [];
    for (const warning of ["date_year_from_statement_period", "native_amount_recovered_from_balances",
      "ocr_control_confidence_unconfirmed", "ocr_controls_unavailable", "ocr_structure_review_required",
      "ocr_date_confidence_unconfirmed", "ocr_amount_confidence_unconfirmed",
      "ocr_description_confidence_unconfirmed", "ocr_reference_confidence_unconfirmed",
      "ocr_date_year_completed", "ocr_numeric_separator_normalized", "ocr_direction_normalized", "ocr_amount_recovered_from_summary",
      "scheduled_transactions_excluded", "pending_deposits_excluded", "ocr_duplicate_sign_normalized",
      "amount_sign_from_printed_balances", "amount_sign_from_explicit_payment_label", "ocr_sign_stroke_overlap_confirmed", "ocr_trailing_mark_confirmed",
      "printed_totals_differ_from_extracted_movements"]) {
      if (!warningTypes.includes(warning)) continue;
      (supportedInference(warning) ? inferences : list).push(mapWarningTypeExplanation(warning));
    }

    if (
      !isNoActivityStatement(analysis) &&
      pageCount >= 2 &&
      txCount <= Math.max(3, pageCount) &&
      (layout === "generic_statement_ptbr" || parser === "grouped")
    ) {
      list.push(sparse(txCount, pageCount));
    }
    if (balanceFailed > 0) {
      list.push(inconsistent(balanceFailed));
    }
    if (!guidance && (Number(analysis.statement_balance_check?.difference) ||
        (!balanceFailed && warningTypes.includes("balance_consistency_failed")))) {
      list.unshift("Há uma diferença de saldo. Compare os lançamentos e os saldos com o PDF.");
    }
    if (guidance && guidance.category !== "information" && !list.includes(guidance.message)) {
      if (unresolvedRows && guidance.category !== "financial_discrepancy") list.push(guidance.message);
      else list.unshift(guidance.message);
    }
    if (!list.length && !documentRequiresReview && !(scope && guidance?.category === "information")) {
      if (guidance) list.push(guidance.message);
      else if (reviewRecommended) list.push("Revise os lançamentos com o PDF antes de baixar. Há uma recomendação de revisão manual.");
      else if (analysis.review_guidance || warningTypes.some((code) => code !== "layout_fallback" && !supportedInference(code))) {
        list.push("Confira o documento original antes de baixar. Não foi possível detalhar o aviso de leitura.");
      }
    }
    const findings = unresolvedRows || balanceFailed || guidance?.category === "financial_discrepancy"
      ? [...list, ...documentNotices] : [...documentNotices, ...list];
    return [...findings, ...inferences];
  }

  function toPositiveMoneyString(value) {
    const numeric = Math.abs(Number(value || 0));
    if (!Number.isFinite(numeric) || numeric === 0) {
      return "";
    }
    return toMoneyInputValue(numeric);
  }

  function parseMoneyInput(value) {
    const raw = String(value || "").trim();
    if (!raw) {
      return null;
    }
    let normalized = raw.replace(/\s+/g, "");
    if (normalized.includes(",") && normalized.includes(".")) {
      if (!/^\d{1,3}(?:\.\d{3})+,\d+$/.test(normalized)) return null;
      normalized = normalized.replace(/\./g, "");
    }
    const match = /^\+?(\d+)(?:[.,](\d{1,2})0*)?$/.exec(normalized);
    if (!match) return null;
    const units = match[1].replace(/^0+(?=\d)/, "");
    const expected = units + "." + (match[2] || "").padEnd(2, "0");
    const parsed = Number(expected);
    return Number.isFinite(parsed) && parsed.toFixed(2) === expected ? parsed : null;
  }

  function getCreditAmount(row) {
    const amount = Number(row.amount || 0);
    return amount > 0 ? amount : null;
  }

  function getDebitAmount(row) {
    const amount = Number(row.amount || 0);
    return amount < 0 ? Math.abs(amount) : null;
  }

  function getRunningBalanceAmount(row) {
    return optionalBalance(row?.running_balance);
  }

  function roundMoney(value) {
    return Math.round((Number(value) + Number.EPSILON) * 100) / 100;
  }

  function buildDisplayedRunningBalances(rows) {
    if (hasUnavailableBalanceBounds(state.analysisSnapshot)) {
      return (rows || []).map(getRunningBalanceAmount);
    }
    if ((rows || []).some((row) => row.statement_account)) {
      return (rows || []).map(getRunningBalanceAmount);
    }
    if (isPayablesReport(state.analysisSnapshot) || financialDocument(state.analysisSnapshot)) {
      return (rows || []).map(() => null);
    }
    // The reader owns the accounting order. Never replace withheld positions
    // with a running sum over the display order.
    const metrics = state.analysisSnapshot?.pdf_processing_metrics;
    if (metrics?.selected_parser || metrics?.partial_statement || metrics?.column_dates_descending ||
        state.analysisSnapshot?.document_parts?.some((part) => "opening_origin" in part) ||
        (rows || []).some((row, i) => i > 0 && row.date < rows[i - 1].date)) {
      return (rows || []).map(getRunningBalanceAmount);
    }
    let cursor = optionalBalance(state.openingBalanceOverride);
    // Preserve sparse checkpoints. A printed position is not an opening
    // balance for the remaining rows.
    if (cursor === null || (rows || []).some((row) => getRunningBalanceAmount(row) !== null)) {
      return (rows || []).map(getRunningBalanceAmount);
    }
    return (rows || []).map((row) => {
      if (row.is_deleted) return null;
      const amount = optionalBalance(row.amount);
      cursor = cursor === null || amount === null ? null : roundMoney(cursor + amount);
      return cursor;
    });
  }

  function buildDerivedSummaryFromRows(rows) {
    const activeRows = (rows || []).filter(
      (row) => row && row.is_deleted !== true && !isOpeningBalanceRow(row)
    );
    let inflows = 0n;
    let outflows = 0n;
    for (const row of activeRows) {
      const amount = Number(row.amount);
      if (!Number.isFinite(amount)) continue;
      const cents = Number.isInteger(amount) ? BigInt(amount) * 100n : BigInt(amount.toFixed(2).replace(".", ""));
      if (cents > 0n) inflows += cents;
      else outflows += cents;
    }
    const fromCents = (cents) => Number(String(cents) + "e-2");
    return {
      transactionsTotal: activeRows.length,
      totalInflows: fromCents(inflows),
      totalOutflows: fromCents(outflows),
      netTotal: fromCents(inflows + outflows),
    };
  }

  function syncBalancesFromPayload(payload) {
    const unavailable = hasUnavailableBalanceBounds(payload) || hasUnavailableBalanceBounds(state.analysisSnapshot);
    for (const side of ["opening", "closing"]) {
      const field = side + "_balance";
      if (!unavailable && !Object.hasOwn(payload, field)) continue;
      const value = unavailable ? null : optionalBalance(payload[field]);
      state.analysisSnapshot[field] = value;
      if (unavailable || !state[side + "BalanceManuallyEdited"]) {
        state[side + "BalanceOverride"] = value;
      }
    }
  }

  function applySavedReview(payload) {
    const analysis = state.analysisSnapshot;
    if (!Object.hasOwn(analysis, "original_review_guidance")) {
      analysis.original_review_guidance = analysis.review_guidance || null;
      analysis.original_statement_check = analysis.statement_balance_check || null;
    }
    setPreviewRows(payload.preview_transactions);
    for (const field of ["preview_transactions", "transactions_total", "total_inflows", "total_outflows",
      "net_total", "updated_at", "statement_balance_check", "document_parts"]) {
      if (Object.hasOwn(payload, field)) analysis[field] = payload[field];
    }
    syncBalancesFromPayload(payload);
    const check = analysis.statement_balance_check;
    if (check?.difference && [check.expected_balance, check.reported_balance, check.difference].every(Number.isFinite)) {
      analysis.review_guidance = {
        category: "financial_discrepancy",
        title: "Confira o saldo final",
        message: `O saldo calculado é ${formatCurrency(check.expected_balance)} e o saldo de referência é ${formatCurrency(check.reported_balance)}. A diferença (referência − calculado) é de ${formatCurrency(check.difference)}. Confira os lançamentos no extrato antes de exportar.`,
      };
    } else {
      analysis.review_guidance = analysis.original_statement_check && analysis.original_review_guidance?.category === "financial_discrepancy"
        ? null : analysis.original_review_guidance;
    }
    renderKpis(analysis);
  }

  function setPreviewRows(rows) {
    state.previewRows = (rows || []).map((row, idx) => ({
      ...row,
      rowId: row.transaction_id || row.rowId || `row_${idx + 1}`,
    }));
  }

  function setOriginalRows(rows) {
    state.originalRows = (rows || []).map((row, idx) => ({
      ...row,
      rowId: row.transaction_id || row.rowId || `row_${idx + 1}`,
    }));
  }

  function recordInsertedOriginal(inserted) {
    // Historical rows without a stable transaction ID are positional.
    const originals = state.originalRows.map(({ rowId, ...row }) => row);
    setOriginalRows([inserted, ...originals]);
    rowEditor.dataset.rowId = inserted.rowId;
  }

  function buildPatchFromHistoryRow(rowId, row, action) {
    const amount = Number(row.amount || 0);
    return {
      row_id: rowId,
      action: action || "update",
      date: String(row.date || ""),
      description: String(row.description || ""),
      document_number: row.document_number || null,
      credit: amount > 0 ? amount : null,
      debit: amount < 0 ? Math.abs(amount) : null,
    };
  }

  function getOriginalRow(rowId) {
    return state.originalRows.find((item) => item.rowId === rowId) || null;
  }

  function isRowChanged(row) {
    const original = getOriginalRow(row.rowId);
    if (!original) {
      return false;
    }
    return (
      String(original.date || "") !== String(row.date || "") ||
      String(original.description || "") !== String(row.description || "") ||
      String(original.document_number || "") !== String(row.document_number || "") ||
      Number(original.amount || 0) !== Number(row.amount || 0) ||
      Boolean(original.is_deleted) !== Boolean(row.is_deleted)
    );
  }

  // Keep the confirmed review and its exports together while a write is in flight.
  // Replacing the whole selection is still allowed and retires this snapshot.
  function setReviewSaving(saving) {
    state.reviewSaving = saving;
    if (saving) state.reviewVersion += 1;
    reviewRows.inert = saving;
    kpis.inert = saving;
    if (addRowBtn) addRowBtn.disabled = saving || Boolean(financialDocument(state.analysisSnapshot));
    setDownloadButtonsDisabled(saving);
    batchResultsPanel.querySelectorAll(".batch-result-completed button").forEach((button) => {
      button.disabled = saving;
    });
  }

  async function revertRowToOriginal(rowId) {
    const snapshot = state.analysisSnapshot;
    if (state.reviewSaving) return;
    const original = getOriginalRow(rowId);
    if (!original) {
      setStatus("Não há versão original para esta linha.", "error");
      return;
    }
    if (!state.processingId || !state.analysisSnapshot) {
      setStatus("Converta um arquivo antes de voltar alterações.", "error");
      return;
    }
    try {
      setReviewSaving(true);
      setStatus("Voltando para versão original...", null);
      const payload = await postConvertEdit(state.processingId, buildPatchFromHistoryRow(rowId, original, "restore"));
      if (snapshot !== state.analysisSnapshot) return;
      applySavedReview(payload);
      markChangedRow(rowId);
      renderRows();
      persistCurrentViewState();
      setStatus("Linha voltou ao valor original.", "success");
    } catch (error) {
      if (snapshot === state.analysisSnapshot) setStatus(error instanceof Error ? error.message : "Falha ao voltar linha.", "error");
    } finally {
      if (snapshot === state.analysisSnapshot) setReviewSaving(false);
    }
  }

  async function deleteRow(rowId) {
    const snapshot = state.analysisSnapshot;
    if (state.reviewSaving) return;
    if (!state.processingId || !state.analysisSnapshot) {
      setStatus("Converta um arquivo antes de apagar linhas.", "error");
      return;
    }
    const row = state.previewRows.find((item) => item.rowId === rowId);
    if (!row) {
      setStatus("Linha não encontrada para exclusão.", "error");
      return;
    }
    try {
      setReviewSaving(true);
      const payload = await postConvertEdit(state.processingId, {
        row_id: rowId,
        action: "delete",
      });
      if (snapshot !== state.analysisSnapshot) return;
      applySavedReview(payload);
      markChangedRow(rowId);
      renderRows();
      persistCurrentViewState();
    } catch (error) {
      if (snapshot === state.analysisSnapshot) setStatus(error instanceof Error ? error.message : "Falha ao apagar linha.", "error");
    } finally {
      if (snapshot === state.analysisSnapshot) setReviewSaving(false);
    }
  }

  function startInsertRow() {
    if (financialDocument(state.analysisSnapshot)) return;
    if (!state.processingId) {
      setStatus("Converta um arquivo antes de adicionar linhas.", "error");
      return;
    }
    if (state.editingRowId) {
      setStatus("Salve ou cancele a edição atual antes de criar nova linha.", "error");
      return;
    }
    const parts = state.analysisSnapshot?.document_parts || [];
    if (parts.length > 1 && parts[0].statement_account?.ofx_native) {
      setStatus("Para adicionar um lançamento, use um OFX com um único extrato. Assim a conta e o período ficam identificados.", "error");
      return;
    }
    const draftId = `row_draft_${Date.now()}`;
    state.previewRows.unshift({
      rowId: draftId,
      date: "",
      description: "",
      amount: 0,
      category: "Outros",
      reconciliation_status: "unmatched",
      is_deleted: false,
    });
    state.editingRowId = draftId;
    state.editDraft = {
      date: "",
      description: "",
      document_number: "",
      credit: "",
      debit: "",
    };
    markChangedRow(draftId, "new");
    renderRows();
    focusEditingDateInput();
    persistCurrentViewState();
  }

  function focusEditingDateInput() {
    const dateInput = rowEditor.querySelector('input[data-edit-field="date"]');
    if (rowEditor.open && dateInput instanceof HTMLInputElement) {
      dateInput.focus({ preventScroll: true });
    }
  }

  function startEditingRow(rowId) {
    if (financialDocument(state.analysisSnapshot)) return;
    const row = state.previewRows.find((item) => item.rowId === rowId);
    if (!row) {
      return;
    }
    state.editingRowId = rowId;
    state.editDraft = {
      date: toIsoDateInputValue(row.date),
      description: row.description || "",
      document_number: row.document_number || "",
      credit: toPositiveMoneyString(getCreditAmount(row)),
      debit: toPositiveMoneyString(getDebitAmount(row)),
    };
    renderRows();
    persistCurrentViewState();
  }

  function cancelEditingRow() {
    if (editorSaving) return;
    if (isDraftRowId(state.editingRowId)) {
      state.previewRows = state.previewRows.filter((row) => row.rowId !== state.editingRowId);
    }
    state.editingRowId = null;
    state.editDraft = null;
    renderRows();
    persistCurrentViewState();
  }

  function updateEditDraft(field, value) {
    if (!state.editDraft) {
      return;
    }
    state.editDraft[field] = value;
    persistCurrentViewState();
  }

  async function saveEditingRow(rowId) {
    const snapshot = state.analysisSnapshot;
    if (!state.editDraft || editorSaving || state.reviewSaving) {
      return;
    }
    const normalizedDate = normalizeDateInput(state.editDraft.date);
    if (!normalizedDate) {
      setStatus("Data inválida. Use o calendário ou o formato dd-mm-aaaa.", "error");
      return;
    }

    const description = String(state.editDraft.description || "").trim();
    if (!description) {
      setStatus("Histórico é obrigatório.", "error");
      return;
    }

    const credit = parseMoneyInput(state.editDraft.credit);
    const debit = parseMoneyInput(state.editDraft.debit);
    if ((credit === null && state.editDraft.credit.trim()) || (debit === null && state.editDraft.debit.trim())) {
      setStatus("Confira o valor do crédito ou débito. Use centavos exatos, como 12,34.", "error");
      return;
    }
    const documentNumber = String(state.editDraft.document_number || "").trim();

    if ((credit === null && debit === null) || (credit !== null && debit !== null)) {
      setStatus("Preencha apenas crédito ou débito.", "error");
      return;
    }

    if (!state.processingId) {
      setStatus("Converta um arquivo antes de editar.", "error");
      return;
    }

    const rowBeforeSave = state.previewRows.find((item) => item.rowId === rowId);
    if (!rowBeforeSave) {
      setStatus("Linha não encontrada para edição.", "error");
      return;
    }

    try {
      setReviewSaving(true);
      setEditorBusy(true);
      setStatus("Salvando edição...", null);
      const isDraft = isDraftRowId(rowId);
      const payload = await postConvertEdit(
        state.processingId,
        isDraft
          ? {
              action: "insert",
              insert_position: 0,
              date: normalizedDate,
              description,
              document_number: documentNumber || null,
              credit,
              debit,
            }
          : {
              row_id: rowId,
              date: normalizedDate,
              description,
              document_number: documentNumber || null,
              credit,
              debit,
            },
      );
      if (snapshot !== state.analysisSnapshot) return;

      state.editingRowId = null;
      state.editDraft = null;
      applySavedReview(payload);
      const insertedRow = isDraft ? state.previewRows[0] : null;
      if (insertedRow) {
        // The new row gets its own restore point. Earlier edits keep theirs.
        recordInsertedOriginal(insertedRow);
      }
      markChangedRow(insertedRow ? insertedRow.rowId : rowId, isDraft ? "new" : "changed");
      renderRows();
      persistCurrentViewState();
      setStatus("Linha atualizada na prévia.", "success");
    } catch (error) {
      if (snapshot === state.analysisSnapshot) setStatus(error instanceof Error ? error.message : "Falha ao salvar edição.", "error");
    } finally {
      if (snapshot === state.analysisSnapshot) {
        setEditorBusy(false);
        setReviewSaving(false);
      }
    }
  }

  function setEditorBusy(busy) {
    editorSaving = busy;
    rowEditor.setAttribute("aria-busy", String(busy));
    rowEditor.querySelectorAll("input, textarea, button").forEach((field) => { field.disabled = busy; });
    rowEditor.querySelector('[data-action="save-row"]').textContent = busy ? "Salvando..." : "Salvar alterações";
  }

  function syncRowEditor() {
    if (!state.editingRowId || !state.editDraft) {
      if (!rowEditor.open) return;
      const rowId = rowEditor.dataset.rowId;
      if (typeof rowEditor.close === "function") rowEditor.close();
      else rowEditor.removeAttribute("open");
      document.body.classList.remove("has-transaction-editor");
      window.requestAnimationFrame(() => {
        const button = Array.from(reviewRows.querySelectorAll('[data-action="edit-row"]'))
          .find((item) => item.dataset.rowId === rowId);
        (button || addRowBtn)?.focus({ preventScroll: true });
      });
      return;
    }
    if (rowEditor.open && rowEditor.dataset.rowId === state.editingRowId) return;
    rowEditor.dataset.rowId = state.editingRowId;
    rowEditor.querySelector("#transaction-editor-title").textContent = isDraftRowId(state.editingRowId)
      ? "Novo lançamento" : "Editar lançamento";
    rowEditor.querySelectorAll("[data-edit-field]").forEach((field) => {
      field.value = field.dataset.editField === "date"
        ? toIsoDateInputValue(state.editDraft.date) : state.editDraft[field.dataset.editField] || "";
    });
    rowEditor.querySelector(".transaction-editor-status").hidden = true;
    if (!rowEditor.open) {
      if (typeof rowEditor.showModal === "function") rowEditor.showModal();
      else rowEditor.setAttribute("open", "");
    }
    document.body.classList.add("has-transaction-editor");
    focusEditingDateInput();
  }

  function focusSection(section, target) {
    target.focus({ preventScroll: true });
    section.scrollIntoView?.({ block: "start", behavior: "instant" });
  }

  function focusReview() {
    focusSection(reviewSection, document.getElementById("review-title"));
  }

  jumpDownload.addEventListener("click", () => focusSection(downloadSection, document.getElementById("download-title")));
  document.getElementById("back-review").addEventListener("click", focusReview);
  jumpWarning.addEventListener("click", () => {
    const row = reviewRows.querySelector(".row-has-warning[data-discrepancy]:not(.row-deleted)") ||
      reviewRows.querySelector(".row-has-warning:not(.row-deleted)");
    if (row) focusSection(row, row);
  });

  function syncReviewActions(analysis) {
    const card = kpis.querySelector(".review-warning-card");
    const field = reviewRows.querySelector(".row-has-warning:not(.row-deleted)");
    const report = financialDocument(analysis);
    const partial = !report && !isPayablesReport(analysis) && (unresolvedRowCount(analysis) > 0 ||
      (!statementScope(analysis) && (Number(analysis.pdf_processing_metrics?.partial_statement) > 0 ||
        reviewCodes(analysis).includes("partial_statement"))));
    const balanceRow = reviewRows.querySelector(".row-has-warning[data-discrepancy]:not(.row-deleted)");
    const discrepancy = card?.dataset.reviewCategory === "financial_discrepancy" || Boolean(balanceRow);
    const reminders = [];
    if (partial) reminders.push("Resultado parcial. Os totais podem estar incompletos.");
    if (discrepancy) {
      const title = card?.dataset.reviewCategory === "financial_discrepancy" ? card.querySelector("h3").textContent : "";
      const fact = balanceRow ? "Há uma divergência de saldo." : "Há uma divergência financeira.";
      const heading = title && !/[.!?]$/.test(title) ? `${title}.` : title;
      reminders.push(/diverg|não confer|diferença/i.test(heading) ? heading : [fact, heading].filter(Boolean).join(" "));
    }
    if (field) reminders.push("Compare os lançamentos sinalizados com o original. Mantenha os dados que estiverem corretos.");
    const scope = statementScope(analysis);
    if (scope) reminders.push(scope);
    // Repeat only explicit export instructions, without inferring a cause or a count.
    const guidance = getReviewGuidance(analysis);
    for (const sentence of guidance?.message.trim().split(/(?<=[.!?])\s+/) ?? []) {
      const account = /^Confira .*agência\b/i.test(sentence);
      const exclusion = /\bfora\b/i.test(sentence) && /lançamentos? futuros?|depósitos pendentes/i.test(sentence);
      if ((account || exclusion) && !reminders.some((note) => note.includes(sentence))) reminders.push(sentence);
    }
    downloadRisk.hidden = !reminders.length;
    downloadRisk.classList.toggle("is-discrepancy", discrepancy);
    downloadRisk.classList.toggle("is-suggestion", !partial && !discrepancy && card?.dataset.reviewTone === "suggestion");
    riskText.textContent = reminders.join(" ");
    downloadStatus.textContent = "";
    jumpWarning.hidden = !field;
    const flagged = reviewRows.querySelectorAll(".row-has-warning:not(.row-deleted)").length;
    jumpWarning.textContent = balanceRow ? "Ir à primeira divergência de saldo"
      : flagged > 1 ? "Ir ao primeiro lançamento sinalizado" : "Conferir lançamento sinalizado";

    jumpDownload.hidden = Boolean(card || field || hasStatementAccounts(analysis) || state.batchResults.length > 1);
    const hint = document.getElementById("review-hint");
    hint.dataset.original ||= hint.textContent;
    const active = reviewRows.querySelectorAll("tr[data-movement]:not(.row-deleted)").length;
    const progress = !report && active && flagged;
    hint.hidden = !progress && Boolean(card || field);
    const onlyHistory = flagged && flagged === reviewRows.querySelectorAll("tr[data-history-only]:not(.row-deleted)").length;
    const scopeLabel = onlyHistory
      ? (flagged === 1 ? "1 histórico a conferir" : `${flagged} históricos a conferir`)
      : (flagged === 1 ? "1 sinalizado" : `${flagged} sinalizados`);
    hint.textContent = progress
      ? `${active} ${active === 1 ? "lançamento" : "lançamentos"} na prévia · ${scopeLabel}`
      : hint.dataset.original;
    updateOfxNotices();
  }

  function renderRows() {
    const label = batchLabel();
    for (const id of ["review-title", "download-title"]) {
      const title = document.getElementById(id);
      title.dataset.heading ||= title.textContent;
      title.textContent = title.dataset.heading + (label ? " · " + label : "");
    }
    renderReviewTable();
    if (state.analysisSnapshot) syncReviewActions(state.analysisSnapshot);
  }

  function renderReviewTable() {
    syncRowEditor();
    const report = financialDocument(state.analysisSnapshot);
    if (addRowBtn) {
      addRowBtn.hidden = Boolean(report);
      addRowBtn.disabled = Boolean(report);
    }
    const hasDocument = !report;
    const headings = report ? ["Data", "Evento", "Valor", "Situação", "Referência", "Origem"]
      : ["Data", "Histórico", "Documento", "Crédito", "Débito", "Saldo", "Ações"];
    const table = reviewRows.closest("table");
    if (table) {
      table.classList.toggle("review-transactions-table", !report);
      table.parentElement.classList.toggle("review-table-wrap", !report);
      table.setAttribute("aria-label", report ? "Relatório financeiro" : "Lançamentos extraídos");
      const header = table.querySelector("thead tr");
      const documentHeader = header.querySelector("[data-document-column]");
      if (hasDocument && !documentHeader) {
        const cell = document.createElement("th");
        cell.dataset.documentColumn = "true";
        header.insertBefore(cell, header.children[2]);
      } else if (!hasDocument && documentHeader) {
        documentHeader.remove();
      }
    }
    if (table) table.querySelectorAll("thead th").forEach((cell, index) => { cell.textContent = headings[index]; });
    if (report) {
      const observations = Array.isArray(report.observations) ? report.observations : [];
      if (report.events.length === 0 && observations.length > 0) {
        if (table) table.querySelectorAll("thead th").forEach((cell, index) => {
          cell.textContent = ["Período / data", "Campo", "Valor", "Natureza", "Referência", "Origem"][index];
        });
        reviewRows.innerHTML = observations.map((item) => `<tr>
          <td>${financialObservationDate(item)}</td>
          <td>${financialObservationLabel(item)}</td>
          <td>${financialObservationValue(item)}</td>
          <td>${item.observation_type === "investment_lot" ? "Lote de aquisição" : "Posição / resumo do período"}</td>
          <td>${item.dates.application ? `Compra em ${formatDate(item.dates.application)}` : "Sem data de movimento individual"}</td>
          <td>${escapeAttr(item.source_refs.map((ref) => `Pág. ${ref.page}, linha ${ref.line}`).join("; "))}</td></tr>`).join("");
        return;
      }
      const types = { receipt: "Recebimento de título", investment_application: "Aplicação CDB", investment_redemption: "Resgate CDB", investment_movement: "Movimentação de investimento", fiscal_document: "Documento fiscal",
        acquirer_payment: "Repasse informado",
        payable_title: "Título a pagar", receivable_title: "Título a receber" };
      const statuses = { paid: "Pago", confirmed: "Confirmado", issued: "Emitido", voided: "Inutilizado", cancelled: "Cancelado", unknown: "Não identificado",
        settled: "Liquidado no relatório", pending: "Em aberto", partial: "Parcial" };
      const titleReport = ["accounts_payable_report", "accounts_receivable_report"].includes(report.document_type);
      const titleDateRole = titleReport ? ["due", "issue", "movement"].find((role) => report.events.some((event) => event.dates?.[role])) : undefined;
      if (titleReport && table) {
        table.querySelector("thead th").textContent = { due: "Vencimento", issue: "Emissão", movement: "Data do movimento" }[titleDateRole] || "Data informada";
      }
      reviewRows.innerHTML = report.events.map((event, index) => `<tr>
        <td>${formatDate(titleReport ? event.dates[titleDateRole] : (state.previewRows[index] || {}).date)}</td>
        <td>${escapeAttr(types[event.event_type] || event.event_type)} — ${escapeAttr(event.counterparty || event.description)}</td>
        <td>${formatCurrency(Number(event.amount))}</td><td>${escapeAttr(statuses[event.status] || event.status)}</td>
        <td>${escapeAttr(event.reference || "—")}</td>
        <td>${escapeAttr(event.source_refs.map((ref) => `Pág. ${ref.page}, linha ${ref.line}`).join("; "))}</td></tr>`).join("")
        || `<tr><td colspan="6">${titleReport ? "Nenhum título listado." : "Sem movimentos; posições disponíveis no Excel."}</td></tr>`;
      return;
    }
    const rows = (state.previewRows || []).filter((row) => !isOpeningBalanceRow(row));
    if (!rows || rows.length === 0) {
      reviewRows.innerHTML = `<tr><td colspan="${headings.length}">Nenhuma transação para exibir.</td></tr>`;
      return;
    }

    // Compute balances in accounting order, then use immutable source order
    // only for display. Legacy conversions retain their existing array order.
    const displayedRunningBalances = buildDisplayedRunningBalances(rows);
    const balancesById = new Map(rows.map((row, index) => [row.rowId, displayedRunningBalances[index]]));
    const displayRows = rows.every((row) => row.source_sequence != null)
      ? [...rows].sort((a, b) => a.source_sequence - b.source_sequence || (a.source_subsequence || 0) - (b.source_subsequence || 0))
      : rows;
    const rowsWithWarnings = displayRows.map((row) => {
      const codes = fieldReviewWarnings(Array.isArray(row.warning_types) ? row.warning_types : [])
        .filter((code) => String(code || "").trim().toLowerCase() !== "layout_fallback" &&
          !((row.statement_account?.ofx_review || row.statement_account?.account_review) && code === "statement_account_edited") &&
          !["opening_balance_ambiguous", "combined_cash_investment_balance_not_comparable",
            "scheduled_transactions_excluded", "pending_deposits_excluded", "printed_totals_differ_from_extracted_movements"].includes(code));
      return { row, codes: [...new Set(codes)] };
    });
    const count = rowsWithWarnings.filter(({ row, codes }) => !row.is_deleted && codes.length).length;
    let position = 0;
    reviewRows.innerHTML = rowsWithWarnings
      .map(({ row, codes }, index) => {
        const rowClass =
          row.rowId === state.lastChangedRowId
            ? state.lastChangedRowKind === "new"
              ? "row-new"
              : "row-changed"
            : "";
        const rowDeleted = Boolean(row.is_deleted);
        const rowChanged = isRowChanged(row);
        const discrepancy = codes.some(isBalanceDiscrepancy);
        const hasWarning = codes.length > 0;
        const historyOnly = codes.length === 1 && codes[0] === "ocr_description_confidence_unconfirmed";
        if (hasWarning && !rowDeleted) position++;
        const creditAmount = getCreditAmount(row);
        const debitAmount = getDebitAmount(row);
        const creditMarkup = creditAmount !== null
          ? `<span class="amount-credit">${formatCurrency(creditAmount)}</span>`
          : '<span class="amount-empty">—</span>';
        const debitMarkup = debitAmount !== null
          ? `<span class="amount-debit">${formatCurrency(debitAmount)}</span>`
          : '<span class="amount-empty">—</span>';
        const runningBalanceAmount = balancesById.get(row.rowId);
        const wideAmount = [creditAmount, debitAmount, runningBalanceAmount]
          .some((value) => value !== null && formatCurrency(value).length > 11);
        const runningBalanceMarkup = runningBalanceAmount !== null
          ? `<span class="amount-balance">${formatCurrency(runningBalanceAmount)}</span>`
          : '<span class="amount-empty">—</span>';
        const descriptionText = String(row.description || "").trim();
        const descriptionCellText = descriptionText || "-";
        const descriptionTitleAttr = descriptionText ? ` title="${escapeAttr(descriptionText)}"` : "";
        const accountScope = row.statement_account;
        const accountMarkup = accountScope
          ? `<br><small>${escapeAttr(accountLabel(accountScope))}</small>`
          : "";
        const supported = Boolean(state.analysisSnapshot && hasWarning && codes.every(supportedInference));
        const tone = discrepancy ? "discrepancy" : supported ? "information"
          : codes.every((code) => /^ocr_(description|reference)_confidence_unconfirmed$/.test(code)) ? "suggestion" : "attention";
        const amountField = creditAmount !== null ? "credit" : "debit";
        const labels = {
          ocr_date_confidence_unconfirmed: "date", posting_outside_period: "date", date_year_from_statement_period: "date",
          daily_position_date_unconfirmed: "balance", balance_consistency_failed: "balance", position_interval_mismatch: "balance",
          ocr_description_confidence_unconfirmed: "description", ocr_reference_confidence_unconfirmed: "document",
          shared_operation_reference: "document",
          ocr_direction_from_printed_shape: amountField, ocr_position_from_printed_shape: "balance",
          ocr_decimal_separator_recovered: amountField, ocr_merged_direction_separated: "balance",
          ocr_amount_confidence_unconfirmed: amountField, native_amount_overlap: amountField,
          amount_sign_from_printed_balances: amountField, amount_inferred_from_balances: amountField,
          native_amount_recovered_from_balances: amountField, ocr_amount_recovered_from_balances: amountField,
          ocr_amount_recovered_from_summary: amountField, amount_sign_from_explicit_payment_label: amountField,
          ocr_numeric_separator_normalized: amountField, ocr_duplicate_sign_normalized: amountField,
          ocr_sign_stroke_overlap_confirmed: amountField, ocr_trailing_mark_confirmed: amountField,
          ocr_direction_normalized: amountField, ocr_date_year_completed: "date", invoice_due_date_used_for_undated_fee: "date",
          ocr_balance_recovered_from_context: "balance", balance_indicator_from_independent_controls: "balance",
          ocr_balance_sign_validated_from_ledger: "balance",
        };
        const detailId = `review-note-${index}`;
        const badge = (field) => {
          const topics = codes.filter((code) => labels[code] === field ||
            (code === "ocr_merged_direction_separated" && field === amountField) ||
            (code === "native_amount_overlap" && field === "description") ||
            (code === "daily_position_date_unconfirmed" && field === "date"));
          if (!topics.length) return "";
          const symbol = topics.some(isBalanceDiscrepancy) ? "≠" : supported ? "i" : "?";
          return `<button class="row-warning-badge" type="button" data-action="explain" aria-controls="${detailId}"
            aria-label="${escapeAttr(topics.map(mapWarningTypeLabel).join(" · "))}">${symbol}</button>`;
        };
        const warningDetail = hasWarning ? rowWarningDetail(row, codes, detailId, position, count, index) : "";
        const secondaryActions = !isDraftRowId(row.rowId) && !rowDeleted
          ? `<details class="row-actions-menu">
              <summary aria-label="Mais opções do lançamento" title="Mais opções">&#8943;</summary>
              <div class="row-actions-options">
                <button class="btn btn-inline btn-ghost" type="button" data-action="delete-row" data-row-id="${row.rowId}" aria-label="Apagar linha">Apagar lançamento</button>
                ${rowChanged ? `<button class="btn btn-inline btn-ghost" type="button" data-action="revert-row" data-row-id="${row.rowId}" aria-label="Voltar para valor original">Voltar ao valor original</button>` : ""}
              </div>
            </details>` : "";
        return `
          <tr class="${rowClass} ${rowDeleted ? "row-deleted" : ""} ${hasWarning ? "row-has-warning" : ""}" data-movement ${hasWarning ? `tabindex="-1" data-supported="${supported}" data-review-tone="${tone}"` : ""} ${historyOnly ? "data-history-only" : ""} ${discrepancy ? "data-discrepancy" : ""} ${wideAmount ? "data-wide-amount" : ""}>
            <td data-label="Data">${formatDate(row.date)}${badge("date")}</td>
            <td data-label="Histórico"${descriptionTitleAttr}><span class="review-history-text">${escapeAttr(descriptionCellText)}</span>${historyOnly ? "" : badge("description")}${warningDetail}${accountMarkup}</td>
            <td data-label="Documento"><span class="review-document-text" title="${escapeAttr(row.document_number || "")}">${escapeAttr(row.document_number || "—")}</span>${badge("document")}</td>
            <td data-label="Crédito">${badge("credit")}${creditMarkup}</td>
            <td data-label="Débito">${badge("debit")}${debitMarkup}</td>
            <td data-label="Saldo">${badge("balance")}${runningBalanceMarkup}</td>
            <td class="actions-cell" data-label="Ações">
              ${
                !rowDeleted && !isDraftRowId(row.rowId)
                  ? `<button class="btn btn-inline btn-secondary" type="button" data-action="edit-row" data-row-id="${row.rowId}" aria-label="Editar linha">
                <span class="btn-icon" aria-hidden="true">&#9998;</span><span>Editar</span>
              </button>`
                  : ""
              }
              ${secondaryActions}
              ${
                rowChanged && rowDeleted
                  ? `<button class="btn btn-inline btn-ghost" type="button" data-action="revert-row" data-row-id="${row.rowId}" aria-label="Voltar para valor original">
                Restaurar
              </button>`
                  : ""
              }
            </td>
          </tr>
        `;
      })
      .join("");
  }

  function isBalanceDiscrepancy(code) {
    return code === "balance_consistency_failed" || code === "position_interval_mismatch";
  }

  function rowWarningDetail(row, codes, id, position, count, index) {
    const ordered = [...codes].sort((a, b) => Number(isBalanceDiscrepancy(b)) - Number(isBalanceDiscrepancy(a)));
    // OCR line indices can identify blocks rather than printed lines.
    const location = (page) => Number.isInteger(page) && page > 0 ? `Pág. ${page}` : "";
    const page = location(row.source_page);
    const check = row.balance_check;
    const compare = ordered.some(isBalanceDiscrepancy) && check?.difference &&
      [check.expected_balance, check.reported_balance, check.difference].every(Number.isFinite);
    const reference = compare && location(check.reference_page);
    const comparison = compare ? `<strong>${reference ? `Referência · ${reference}. ` : ""}
      Calculado ${formatCurrency(check.expected_balance)} · Informado ${formatCurrency(check.reported_balance)} ·
      Diferença (informado − calculado) ${formatCurrency(check.difference)}</strong>` : "";
    const topics = ordered.map((code) => escapeAttr(mapWarningTypeLabel(code)));
    if (compare) topics.splice(1, 0, `Diferença de <bdi>${formatCurrency(check.difference)}</bdi>`);
    const navigation = count > 1 && !row.is_deleted ? `<span class="signal-navigation">
      <button type="button" data-action="previous-signal" aria-label="Sinalização anterior">‹</button>
      <span>${position} de ${count}</span>
      <button type="button" data-action="next-signal" aria-label="Próxima sinalização">›</button>
    </span>` : "";
    return `<div class="row-guidance"><details id="${id}" class="row-warning-detail">
      <summary>${topics.join(" · ")}${page ? ` <small>· ${page}</small>` : ""}</summary>
      <small>Linha ${index + 1} da prévia${row.is_deleted ? " · Excluída" : ""}</small>
      ${comparison}${ordered.map((code) => `<span>${escapeAttr(mapWarningTypeExplanation(code))}</span>`).join("")}
    </details>${navigation}</div>`;
  }

  // Document-level uncertainty must not imply that each field is incorrect.
  // Parity with the PRO policy is exercised in review-warnings.test.ts.
  function fieldReviewWarnings(warnings) {
    const documentWarnings = new Set([
      "manual_review_recommended", "partial_statement", "undated_grid_excluded", "document_period_unavailable",
      "statement_blocks_not_contiguous", "printed_summary_balance_mismatch",
      "financial_validation_failed", "ocr_control_confidence_unconfirmed",
      "ocr_controls_unavailable", "ocr_structure_review_required",
    ]);
    return warnings.filter((code) => !documentWarnings.has(code));
  }

  function mapWarningTypeLabel(value) {
    if (value === "ocr_decimal_separator_recovered") return "Centavos a conferir";
    if (value === "ocr_merged_direction_separated") return "Sinal e saldo a conferir";
    if (value === "amount_sign_from_explicit_pix_label") return "Entrada ou saída a conferir";
    if (value === "ocr_direction_from_printed_shape") return "Sinal a conferir";
    if (value === "ocr_position_from_printed_shape") return "Saldo a conferir";
    if (value === "posting_outside_period") return "Data fora do período";
    if (value === "daily_position_date_unconfirmed") return "Data do saldo a conferir";
    if (value === "native_amount_overlap") return "Valor e histórico a conferir";
    if (value === "position_interval_mismatch") return "Saldos do intervalo não conferem";
    if (value === "ocr_amount_confidence_unconfirmed") return "Valor a conferir";
    if (value === "ocr_date_confidence_unconfirmed") return "Data a conferir";
    if (value === "ocr_description_confidence_unconfirmed") return "Histórico a conferir";
    if (value === "ocr_reference_confidence_unconfirmed") return "Documento a conferir";
    if (value === "statement_account_edited") return "Extrato editado";
    if (value === "date_year_from_statement_period") return "Ano completado pelo período";
    if (value === "native_amount_recovered_from_balances") return "Centavos estimados";
    if (value === "amount_inferred_from_balances") return "Valor estimado";
    if (value === "scheduled_transactions_excluded") return "Agendamentos separados";
    if (value === "pending_deposits_excluded") return "Depósitos bloqueados";
    if (value === "ocr_duplicate_sign_normalized") return "Sinal duplicado conferido";
    if (value === "ocr_sign_stroke_overlap_confirmed") return "Caractere junto ao sinal conferido";
    if (value === "ocr_trailing_mark_confirmed") return "Marca junto ao valor conferida";
    if (value === "printed_totals_differ_from_extracted_movements") return "Totais a conferir";
    if (value === "amount_sign_from_printed_balances") return "Sinal estimado";
    if (value === "amount_sign_from_explicit_payment_label") return "Débito a conferir";
    if (value === "opening_balance_ambiguous") return "Saldo inicial a conferir";
    if (value === "accounts_payable_pending") return "Pendente";
    if (value === "accounts_payable_partial") return "Parcial / pendente";
    const key = String(value || "").trim().toLowerCase();
    if (key === "ocr_amount_recovered_from_balances") return "Valor recuperado";
    if (key === "ocr_amount_recovered_from_summary") return "Valor recuperado";
    if (key === "ocr_balance_recovered_from_context") return "Saldo recuperado";
    if (key === "partial_statement") return "Possível extrato incompleto";
    if (key === "document_period_unavailable") return "Período não identificado";
    if (key === "statement_blocks_not_contiguous") return "Blocos do extrato precisam de conferência";
    if (key === "shared_operation_reference") return "Referência de operação compartilhada";
    if (key === "ocr_date_year_completed") return "Ano completado pelo extrato";
    if (key === "financial_validation_failed") return "Conferência pendente";
    if (key === "combined_cash_investment_balance_not_comparable") return "Saldo com aplicações";
    if (key === "printed_summary_balance_mismatch") return "Resumo com divergência";
    if (key === "invoice_due_date_used_for_undated_fee") return "Data da anuidade";
    if (key === "partial_statement_unpaired_credit") return "Tarifa fora do trecho";
    if (key === "ocr_numeric_separator_normalized") return "Separador conferido";
    if (key === "ocr_balance_sign_validated_from_ledger" || key === "balance_indicator_from_independent_controls") return "Sinal do saldo estimado";
    if (key === "ocr_direction_normalized") return "Tipo conferido";
    if (value === "balance_consistency_failed") return "Saldo não confere";
    if (key === "layout_fallback") {
      return "Modelo genérico";
    }
    if (key === "manual_review_recommended") {
      return "Revisão manual";
    }
    if (key === "textract_layout_inferred") {
      return "Layout inferido";
    }
    if (key === "textract_table_row_candidate") {
      return "Linha inferida";
    }
    return "Linha com alerta";
  }

  function mapWarningTypeExplanation(value) {
    if (value === "ocr_decimal_separator_recovered") return "A leitura automática recuperou o separador decimal. Compare os centavos com o PDF. Se estiverem corretos, mantenha o valor.";
    if (value === "ocr_merged_direction_separated") return "A leitura automática separou o sinal do lançamento e o saldo. Compare ambos com o PDF. Se estiverem corretos, mantenha os dados.";
    if (value === "amount_sign_from_explicit_pix_label") return "Confira a indicação de entrada ou saída e o sinal do saldo, quando houver, no extrato. Mantenha os dados corretos.";
    if (value === "ocr_direction_from_printed_shape") return "A leitura do sinal usou o formato dos caracteres. Confira se é entrada ou saída no PDF. Se estiver correto, mantenha o sinal.";
    if (value === "ocr_position_from_printed_shape") return "A leitura do saldo usou o formato dos caracteres. Compare o saldo com o PDF. Se estiver correto, mantenha o valor.";
    if (value === "posting_outside_period") return "A data impressa está fora do período indicado. Compare a data deste lançamento com o período do extrato antes de exportar.";
    if (value === "daily_position_date_unconfirmed") return "Não foi possível confirmar a data do saldo diário. Compare a data e a posição da conta no PDF.";
    if (value === "native_amount_overlap") return "Há texto sobre o valor no PDF. Compare o valor, os centavos e o histórico com o original antes de exportar.";
    if (value === "position_interval_mismatch") return "A variação dos saldos não confere com os lançamentos deste intervalo. Compare os valores e os saldos das linhas marcadas no PDF. Não ajuste um valor só para fechar a diferença.";
    if (value === "statement_account_edited") return "Confira os lançamentos alterados com o extrato de origem antes de exportar.";
    if (value === "amount_sign_from_explicit_payment_label") return "A indicação de débito não foi lida. O lançamento foi tratado como saída pelo histórico de pagamento e pela conferência do saldo impresso. Confira a indicação no PDF antes de exportar.";
    if (value === "ocr_date_confidence_unconfirmed") return "Confira a data no PDF. A leitura automática pode ter confundido números. Compare o dia, o mês e o ano. Se estiver correta, mantenha a data.";
    if (value === "ocr_amount_confidence_unconfirmed") return "Confira o valor no PDF. A leitura automática pode ter confundido dígitos ou o sinal. Compare os centavos e veja se é entrada ou saída. Se estiver correto, mantenha o valor.";
    if (value === "ocr_description_confidence_unconfirmed") return "Confira o histórico no PDF. A leitura automática pode ter confundido letras ou números da descrição. Se estiver correto, mantenha o histórico como está.";
    if (value === "ocr_reference_confidence_unconfirmed") return "Confira o número do documento no PDF. A leitura automática pode ter confundido caracteres da referência. Se estiver correto, mantenha o número como está.";
    if (value === "ocr_control_confidence_unconfirmed") return "Confira os saldos no PDF. A leitura automática pode ter confundido os números usados na comparação. Mesmo se a soma conferir, compare os saldos com o original.";
    if (value === "ocr_controls_unavailable") return "Não foi possível identificar os saldos de abertura e fechamento para conferir o documento.";
    if (value === "ocr_structure_review_required") return "A organização de algumas linhas precisa de conferência no PDF. Verifique se cada data e valor acompanha o histórico certo.";
    if (value === "date_year_from_statement_period") return "O ano cortado na coluna de data foi completado com o único ano compatível com o período impresso e os dígitos visíveis. Confira a data no documento original.";
    if (value === "native_amount_recovered_from_balances") return "Os centavos cortados no PDF foram recuperados pela diferença entre dois saldos impressos, preservando todos os dígitos visíveis. Confira o valor no documento original.";
    if (value === "scheduled_transactions_excluded") return "Os movimentos agendados foram separados dos lançamentos já efetivados e não entraram no arquivo exportado.";
    if (value === "pending_deposits_excluded") return "Os depósitos identificados como bloqueados ou pendentes não entraram como dinheiro disponível na conta. Confira a liberação no banco.";
    if (value === "ocr_duplicate_sign_normalized") return "A leitura repetiu o sinal de um valor. O sinal duplicado foi normalizado e conferido pelos dois saldos impressos da operação.";
    if (value === "ocr_sign_stroke_overlap_confirmed") return "A leitura recuperou um caractere junto ao sinal do valor, confirmado pelo saldo impresso da linha. Confira o valor e o sinal no PDF original antes de exportar.";
    if (value === "ocr_trailing_mark_confirmed") return "A leitura encontrou uma marca após o valor. O número e o sinal foram preservados e conferidos pelo saldo da linha. Confira o lançamento no PDF original.";
    if (value === "printed_totals_differ_from_extracted_movements") return "Os totais impressos de créditos e débitos diferem da soma dos movimentos extraídos. Os lançamentos foram preservados; confira o período e os totais no documento original.";
    if (value === "amount_inferred_from_balances") return "Na leitura original, estimamos o valor pela diferença entre os saldos. Confira o valor e o sinal no PDF antes de exportar.";
    if (value === "amount_sign_from_printed_balances") return "Na leitura original, estimamos o sinal pela diferença entre os saldos impressos. Confira no PDF se é uma entrada ou saída.";
    if (value === "opening_balance_ambiguous") return "Não foi possível confirmar o saldo inicial. Confira o saldo e o período no PDF antes de exportar.";
    if (value === "combined_cash_investment_balance_not_comparable") return "Os controles incluem conta corrente e aplicações automáticas. Eles não validam isoladamente o saldo da conta corrente; eventuais diferenças podem incluir rendimentos.";
    if (value === "printed_summary_balance_mismatch") return "O saldo inicial e os totais de entradas e saídas não fecham com o saldo final impresso. Os valores foram preservados para conferência no documento original.";
    if (value === "partial_statement") return "O arquivo pode estar incompleto. Os movimentos disponíveis foram convertidos. Confira o período, as páginas e os saldos antes de usar os totais. Se o banco informar limite de consulta, baixe o extrato consolidado completo.";
    if (value === "shared_operation_reference") return "Há movimentos com a mesma referência de operação. Eles foram preservados como aparecem no extrato, pois podem representar retenções, liberações ou outros eventos relacionados. Confira os lançamentos antes de exportar.";
    if (value === "ocr_date_year_completed") return "A leitura cortou o último dígito de um ano. A data foi completada com o único ano informado nas demais datas do extrato. Confira a data no documento original.";
    if (value === "financial_validation_failed") return "Os movimentos legíveis foram convertidos, mas não foi possível confirmar todos os saldos e totais impressos. Confira os valores no documento original antes de exportar.";
    if (value === "document_period_unavailable") return "Não foi possível identificar o período completo do documento. Os movimentos legíveis foram convertidos; confira a cobertura no PDF original. As datas dos lançamentos não comprovam que o mês está completo.";
    if (value === "statement_blocks_not_contiguous") return "Os movimentos de todos os blocos foram convertidos. Não foi possível confirmar uma sequência contínua de períodos e saldos entre eles. Confira cada bloco no documento original; não há saldo global confirmado.";
    if (value === "invoice_due_date_used_for_undated_fee") return "Esta anuidade não tem data impressa. Foi usada a data de vencimento da fatura. Confira ou ajuste a data antes de exportar.";
    if (value === "partial_statement_unpaired_credit") return "A tarifa associada ao primeiro crédito está fora deste trecho. O valor bruto foi preservado; a conferência dos saldos começa no próximo par completo de tarifa e crédito.";
    if (value === "ocr_numeric_separator_normalized") return "A leitura trocou ou omitiu um separador numérico. A escrita foi normalizada e conferida pelos saldos das linhas vizinhas, sem alterar os dígitos.";
    if (value === "ocr_balance_sign_validated_from_ledger" || value === "balance_indicator_from_independent_controls") return "Estimamos o sinal do saldo a partir dos lançamentos. Confira o sinal no PDF.";
    if (value === "ocr_direction_normalized") return "A leitura trocou um caractere na coluna Entrada/Saída. O tipo foi normalizado pela coluna e conferido pelos saldos.";
    if (value === "ocr_amount_recovered_from_balances") return "O valor ilegível da tarifa foi recuperado pela conferência dos saldos e movimentos vizinhos. Confira no documento original antes de exportar.";
    if (value === "ocr_amount_recovered_from_summary") return "O valor foi recuperado pela conferência independente do resumo mensal e do saldo diário. Confira no documento original antes de exportar.";
    if (value === "ocr_balance_recovered_from_context") return "Um dígito ilegível do saldo foi recuperado pela conferência dos saldos e movimentos vizinhos. Confira no documento original antes de exportar.";
    if (value === "accounts_payable_pending") return "Conta em aberto: valor total com data de vencimento, ainda sem pagamento confirmado.";
    if (value === "accounts_payable_partial") return "Conta parcialmente paga: valor total com data de vencimento; o valor em aberto está no histórico.";
    const key = String(value || "").trim().toLowerCase();
    if (value === "balance_consistency_failed") return "Saldo não confere. Confira o valor deste lançamento e os saldos de referência no PDF. Não ajuste um valor só para fechar a diferença.";
    if (key === "layout_fallback") {
      return "O PDF foi lido com o modelo genérico porque o layout específico do extrato não foi identificado com confiança.";
    }
    if (key === "manual_review_recommended") {
      return "Esta linha foi marcada para revisão manual antes da exportação.";
    }
    if (key === "textract_layout_inferred") {
      return "O formato desta linha foi estimado. Confira os dados no PDF.";
    }
    if (key === "textract_table_row_candidate") {
      return "Confira os campos desta linha com a tabela do PDF.";
    }
    return "Não foi possível identificar o campo que gerou o aviso. Compare esta linha com o original antes de exportar.";
  }

  function restoreViewFromState(viewState) {
    state.restoredBatchId = viewState.active_batch || null;
    state.restoredJobId = viewState.active_job || null;
    state.restoredBatchLabel = viewState.batch_label || "";
    const analysis = viewState.analysis;
    if (!analysis || !analysis.analysis_id) {
      return;
    }

    state.analysisId = viewState.analysis_id || analysis.analysis_id;
    state.processingId = viewState.processing_id || analysis.analysis_id;
    state.conversionIdentityType = viewState.identity_type || null;
    state.analysisSnapshot = { ...analysis };
    if (viewState.updated_at && !state.analysisSnapshot.updated_at) {
      state.analysisSnapshot.updated_at = viewState.updated_at;
    }
    // Old sessions persisted display defaults as overrides without user intent.
    const pending = viewState.pending_settings;
    state.pendingSettings = {};
    for (const field of ["bank_branch", "account_number", "bank_code"]) {
      if (pending?.[field] != null) state.pendingSettings[field] = pending[field];
    }
    const canRestore = pending && !hasUnavailableBalanceBounds(analysis);
    for (const side of ["opening", "closing"]) {
      const field = side + "_balance";
      const value = canRestore ? optionalBalance(viewState[field + "_override"]) : null;
      state[side + "BalanceManuallyEdited"] = value !== null;
      state[side + "BalanceOverride"] = value;
      if (value !== null && optionalBalance(pending[field]) !== null) state.pendingSettings[field] = value;
    }
    syncBalancesFromPayload(analysis);
    state.bankBranchOverride = normalizeBankBranchDisplay(viewState.bank_branch_override || "");
    state.accountNumberOverride = normalizeAccountDisplay(viewState.account_number_override || "");
    state.bankCodeOverride = resolveInitialBankCode(analysis, viewState.bank_code_override || "");
    state.restoredFileMeta = {
      name: String(viewState.file_name || "").trim() || "arquivo_restaurado.pdf",
      size: Number(viewState.file_size || 0),
    };

    const restoredRows = Array.isArray(viewState.preview_rows)
      ? viewState.preview_rows
      : analysis.preview_transactions || [];
    const restoredOriginalRows = Array.isArray(viewState.original_rows)
      ? viewState.original_rows
      : analysis.preview_transactions || [];
    setPreviewRows(restoredRows);
    setOriginalRows(restoredOriginalRows);
    renderKpis(analysis);
    markChangedRow(null);
    if (viewState.editing_row_id && viewState.edit_draft && state.previewRows.some((row) => row.rowId === viewState.editing_row_id)) {
      state.editingRowId = viewState.editing_row_id;
      const editingRow = state.previewRows.find((row) => row.rowId === state.editingRowId);
      state.editDraft = { document_number: editingRow.document_number || "", ...viewState.edit_draft };
    } else {
      state.editingRowId = null;
      state.editDraft = null;
    }
    renderRows();
    setSelectedFileLabel();

    if (analysisIdNode) analysisIdNode.textContent = state.analysisId || "-";
    if (processingIdNode) processingIdNode.textContent = state.processingId || "-";
    state.quotaMode = normalizeQuotaMode(viewState.quota_mode || inferQuotaModeFromText(viewState.quota_text));
    const restoredQuotaRemaining = Number(viewState.quota_remaining);
    const restoredQuotaLimit = Number(viewState.quota_limit);
    state.quotaRemaining = Number.isFinite(restoredQuotaRemaining) ? restoredQuotaRemaining : null;
    state.quotaLimit = Number.isFinite(restoredQuotaLimit) ? restoredQuotaLimit : null;
    if (state.quotaRemaining !== null && state.quotaLimit !== null) {
      updateQuotaRemainingValue(state.quotaRemaining, state.quotaLimit);
    } else {
      updateQuotaRemainingLabel();
      quotaRemainingNode.textContent = viewState.quota_text || "-";
    }

    reviewSection.classList.remove("hidden");
    downloadSection.classList.remove("hidden");
    if (addRowBtn) addRowBtn.disabled = false;

    const canDownload = Boolean(state.analysisId || state.processingId);
    setDownloadButtonsDisabled(!canDownload);

    setStatus("Sessão restaurada. Você pode continuar o download.", "success");
    showConversionFeedback();
    globalThis.OfxAnalytics?.capture('preview_viewed');
  }

  async function postConvert(formData, options) {
    const onStatusEvent = options && typeof options.onStatusEvent === "function" ? options.onStatusEvent : null;
    const headers = {
      Accept: "text/event-stream", ...journeyHeaders(),
    };
    const response = await session.request(`${apiBase}/api/conversions/upload`, {
      method: "POST",
      headers,
      body: formData,
    }, { refresh: false });
    const contentType = String(response.headers.get("content-type") || "").toLowerCase();

    if (contentType.includes("text/event-stream") && response.body) {
      const reader = response.body.getReader();
      const decoder = new TextDecoder("utf-8");
      let buffer = "";
      let completedPayload = null;

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const events = buffer.split("\n\n");
        buffer = events.pop() || "";
        for (const rawEvent of events) {
          const dataLine = rawEvent
            .split("\n")
            .find(function (line) {
              return line.startsWith("data: ");
            });
          if (!dataLine) continue;
          const event = JSON.parse(dataLine.slice(6));
          if (onStatusEvent) onStatusEvent(event);
          if (event.stage === "failed") {
            const failedCode = String(event.code || "processing_failed");
            throw buildApiError(resolveSseFailedStatus(failedCode), {
              code: failedCode,
              message: String(event.message || "Falha ao converter arquivo."),
              retryable: Boolean(event.retryable),
              identity_type: event.identity_type || null,
              quota_mode: event.quota_mode || null,
              quota_limit: event.quota_limit || null,
              quota_remaining: event.quota_remaining ?? null,
              reset_at: event.reset_at || null,
              upgrade_url: event.upgrade_url || null,
              support_url: event.support_url || null,
              plan_name: event.plan_name || null,
              ocr_context: event.ocr_context || null,
              pages_count: event.pages_count || null,
              max_pages_per_file: event.max_pages_per_file || null,
            });
          }
          if (event.stage === "completed") {
            completedPayload = event.convertPayload || null;
          }
        }
      }

      if (completedPayload && typeof completedPayload === "object") {
        return completedPayload;
      }
      throw buildApiError(500, "Conversão finalizada sem dados de retorno.");
    }

    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw buildApiError(response.status, payload.detail || "Falha ao converter arquivo.");
    }
    return payload;
  }

  function setUploadLimitsText(maxUploadBytes, maxPagesPerFile) {
    if (!uploadLimitsText) return;
    const textMb = Number(maxUploadBytes || 0) / (1024 * 1024);
    const safeTextMb = Number.isFinite(textMb) && textMb > 0 ? Math.max(textMb, TEXT_PDF_MAX_UPLOAD_SIZE_BYTES / (1024 * 1024)) : TEXT_PDF_MAX_UPLOAD_SIZE_BYTES / (1024 * 1024);
    void maxPagesPerFile;
    uploadLimitsText.textContent = `PDF com texto: até ${safeTextMb.toFixed(0)} MB.`;
  }

  async function syncUploadLimitsBySession(refreshTeam = false) {
    if (refreshTeam && currentUser?.plan_code !== "equipe") return;
    const version = ++quotaSyncVersion;
    try {
      let me;
      if (refreshTeam) {
        const response = await session.request(session.apiBase + "/auth/me", { cache: "no-store" });
        if (!response.ok) return;
        me = await response.json();
      } else {
        me = session ? await session.getCurrentUser() : null;
      }
      if (version !== quotaSyncVersion) return;
      currentUser = me;
      if (!me) {
        state.quotaMode = "conversion";
        updateQuotaRemainingLabel();
        setUploadLimitsText(5 * 1024 * 1024, 6);
        return;
      }
      state.quotaMode = normalizeQuotaMode(me.quota_mode);
      if (me.plan_code === "equipe" || refreshTeam) {
        state.quotaRemaining = me.quota_remaining;
        state.quotaLimit = me.quota_limit;
        updateQuotaRemainingValue(state.quotaRemaining, state.quotaLimit);
      } else if (state.quotaRemaining !== null && state.quotaLimit !== null) {
        updateQuotaRemainingValue(state.quotaRemaining, state.quotaLimit);
      } else {
        const parsedQuota = parseQuotaNumbersFromText(quotaRemainingNode ? quotaRemainingNode.textContent : "");
        if (parsedQuota) {
          state.quotaRemaining = parsedQuota.remaining;
          state.quotaLimit = parsedQuota.limit;
          updateQuotaRemainingValue(state.quotaRemaining, state.quotaLimit);
        } else {
          updateQuotaRemainingLabel();
        }
      }
      setUploadLimitsText(Number(me.max_upload_size_bytes || 5 * 1024 * 1024), Number(me.max_pages_per_file || 10));
    } catch (_error) {
      if (refreshTeam || version !== quotaSyncVersion) return;
      state.quotaMode = "conversion";
      updateQuotaRemainingLabel();
      setUploadLimitsText(5 * 1024 * 1024, 6);
    }
  }

  async function loadBankOptions() {
    try {
      const response = await fetch(`${apiBase}/banks`, {
        method: "GET",
        credentials: "include",
      });
      if (!response.ok) {
        return;
      }
      const payload = await response.json();
      const rows = payload && Array.isArray(payload.banks) ? payload.banks : [];
      const options = rows
        .map((item) => ({
          code: normalizeDigits(item.code || "").slice(0, 3),
          label: String(item.label || "").trim(),
          name: String(item.name || "").trim(),
          short_name: String(item.short_name || "").trim(),
          aliases: Array.isArray(item.aliases) ? item.aliases.map((value) => String(value || "").trim()).filter(Boolean) : [],
        }))
        .filter((item) => item.code && item.label);
      if (!options.length) {
        return;
      }
      bankCodeOptions = [{ code: "", label: "Selecione o banco", name: "", short_name: "", aliases: [] }, ...options];
      if ((!state.bankCodeOverride || !String(state.bankCodeOverride).trim()) && state.analysisSnapshot) {
        state.bankCodeOverride = resolveInitialBankCode(state.analysisSnapshot, state.bankCodeOverride);
      }
      if (state.analysisSnapshot) {
        renderKpis(state.analysisSnapshot);
      }
    } catch (_error) {
      // Keep fallback option when the catalog endpoint is unavailable.
    }
  }

  async function ensureReviewSession() {
    try {
      await confirmOwner();
    } catch (error) {
      throw buildApiError(error.status || 503, sessionMessage(error));
    }
  }

  function reviewError(status, detail, fallback) {
    if (status === 403) return state.conversionIdentityType === "user"
      ? "Esta conta não tem acesso ao arquivo. Entre na conta usada para converter."
      : "Esta sessão não tem acesso ao arquivo. Volte à sessão usada para converter.";
    if (status === 404) return "O arquivo não está disponível. Confira se você está na sessão usada para converter.";
    if (status === 401) return "Não foi possível confirmar o acesso. Volte à sessão usada para converter.";
    if (status === 409) return publicMessage(detail) || "A revisão mudou. Confira a versão atual antes de continuar.";
    if (status === 429) return "Há muitas solicitações. Aguarde um momento e tente novamente.";
    if (status >= 500) return "Serviço indisponível. Aguarde um momento e tente novamente." + supportCode("export");
    return publicMessage(detail) || fallback;
  }

  const pendingWrites = new Map();

  function writeKey(id) {
    return "ofx_review_receipt_" + id;
  }

  function pendingWrite(id) {
    return pendingWrites.get(id) || readTab(writeKey(id));
  }

  function rememberWrite(id, operation) {
    if (operation) pendingWrites.set(id, operation);
    else pendingWrites.delete(id);
    writeTab(writeKey(id), operation);
  }

  async function confirmWrite(id, receipt, allowRepeat = false) {
    const snapshot = state.analysisSnapshot;
    const operation = receipt.operation;
    let missing = false;
    try {
      const response = await session.request(apiBase + "/convert-edits/" + encodeURIComponent(id) +
        "/operations/" + encodeURIComponent(operation), { cache: "no-store", headers: journeyHeaders() });
      missing = response.status === 404;
      const payload = response.ok && await response.json();
      if (payload?.processing_id === id && payload.operation_id === operation && Array.isArray(payload.preview_transactions)) {
        await ensureReviewSession();
        if (snapshot !== state.analysisSnapshot) return;
        rememberWrite(id, null);
        return payload;
      }
    } catch (_) { /* A missing receipt cannot prove that the write was rejected. */ }
    if (snapshot !== state.analysisSnapshot) return;
    if (missing && allowRepeat && window.confirm(
      "A alteração ainda não foi confirmada. Deseja enviar a mesma alteração novamente? Ela será aplicada uma única vez."
    )) {
      await ensureReviewSession();
      return null;
    }
    throw buildApiError(503, "Não foi possível confirmar a alteração anterior. Tente salvar a mesma alteração ou fale com o suporte." + supportCode("edit"));
  }

  async function resolvePendingWrite(id, sameWrite = false) {
    const receipt = pendingWrite(id);
    if (!receipt) return;
    const payload = await confirmWrite(id, receipt, sameWrite);
    if (!payload) return;
    applySavedReview(payload);
    if (receipt.insert && state.previewRows[0]) recordInsertedOriginal(state.previewRows[0]);
    if (sameWrite && receipt.settings) state.pendingSettings = {};
    state.editDraft = null;
    state.editingRowId = null;
    renderRows();
    persistCurrentViewState();
    throw buildApiError(409, "A alteração anterior foi confirmada. Confira a prévia antes de continuar.");
  }

  async function saveReview(id, changes) {
    const snapshot = state.analysisSnapshot;
    const previous = pendingWrite(id);
    const operation = previous?.operation || newTrace();
    const job = state.activeJobId || state.restoredJobId;
    const batch = state.activeBatchId || state.restoredBatchId;
    const body = { ...changes, operation_id: operation, expected_updated_at: snapshot.updated_at || null };
    if (job && batch) Object.assign(body, { job_id: job, batch_id: batch });
    // Keep only the operation reference and a digest bound to this exact revision and patch.
    const digest = body.expected_updated_at && window.crypto?.subtle
      ? await sha256File(new Blob([JSON.stringify(body)])) : null;
    if (snapshot !== state.analysisSnapshot) return;
    if (previous) await resolvePendingWrite(id, Boolean(digest && digest === previous.digest));
    if (snapshot !== state.analysisSnapshot) return;
    const receipt = { operation, digest, insert: changes.edits[0]?.action === "insert", settings: !changes.edits.length };
    rememberWrite(id, receipt);
    let response, payload;
    try {
      response = await session.request(apiBase + "/convert-edits/" + encodeURIComponent(id) + "?" + buildIdentityQueryParams(), {
        method: "POST", headers: { "content-type": "application/json", ...journeyHeaders() },
        body: JSON.stringify(body),
      }, { refresh: false });
      payload = await response.json();
    } catch (_) {
      return confirmWrite(id, receipt);
    }
    if (response.status >= 500 || response.status === 408 || (response.ok &&
        ((!Array.isArray(payload?.preview_transactions) && !(changes.edits.length === 0 && payload?.updated_at)) ||
         payload.processing_id && payload.processing_id !== id || payload.operation_id && payload.operation_id !== operation))) {
      return confirmWrite(id, receipt);
    }
    if (!response.ok) {
      rememberWrite(id, null);
      throw buildApiError(response.status, reviewError(response.status, payload.detail, "Não foi possível salvar. Confira os dados da edição."));
    }
    await ensureReviewSession();
    rememberWrite(id, null);
    return payload;
  }

  async function postConvertEdit(processingId, editPatch) {
    const snapshot = state.analysisSnapshot;
    await ensureReviewSession();
    if (snapshot !== state.analysisSnapshot) return;
    const payload = await saveReview(processingId, { edits: [editPatch] });
    if (snapshot !== state.analysisSnapshot) return;
    if (Object.prototype.hasOwnProperty.call(editPatch, "document_number")) {
      const index = state.previewRows.findIndex((row) => row.rowId === editPatch.row_id);
      const previous = index >= 0 ? state.previewRows[index] : null;
      const expected = editPatch.document_number || null;
      if (expected !== (previous?.document_number || null)) {
        const saved = editPatch.action === "insert"
          ? payload.preview_transactions?.[editPatch.insert_position || 0]
          : payload.preview_transactions?.find((row) => row.transaction_id === editPatch.row_id)
            || payload.preview_transactions?.[index];
        if (!saved || (saved.document_number || null) !== expected) {
          throw new Error("Não foi possível confirmar o documento. Sua edição foi mantida; tente salvar novamente.");
        }
      }
    }
    return payload;
  }

  function applyConversionPayload(payload) {
    state.quotaMode = normalizeQuotaMode(payload.quota_mode);
    const analysis = payload.analysis;
    state.analysisId = analysis.analysis_id;
    state.processingId = payload.processing_id || analysis.analysis_id;
    state.conversionIdentityType = payload.identity_type || null;
    state.analysisSnapshot = { ...analysis };
    state.pendingSettings = {};
    state.openingBalanceManuallyEdited = false;
    state.closingBalanceManuallyEdited = false;
    state.openingBalanceOverride = null;
    state.closingBalanceOverride = null;
    syncBalancesFromPayload(analysis);
    state.bankBranchOverride = normalizeBankBranchDisplay(analysis.bank_branch || "");
    state.accountNumberOverride = normalizeAccountDisplay(analysis.account_number || "");
    state.bankCodeOverride = resolveInitialBankCode(analysis, "");
    markChangedRow(null);
    if (addRowBtn) addRowBtn.disabled = false;

    setPreviewRows(analysis.preview_transactions || []);
    setOriginalRows(analysis.preview_transactions || []);
    renderKpis(analysis);
    renderRows();

    if (analysisIdNode) analysisIdNode.textContent = analysis.analysis_id || "-";
    if (processingIdNode) processingIdNode.textContent = state.processingId || "-";
    state.quotaRemaining = Number(payload.quota_remaining);
    state.quotaLimit = Number(payload.quota_limit);
    updateQuotaRemainingValue(state.quotaRemaining, state.quotaLimit);
    void syncUploadLimitsBySession(true);

    reviewSection.classList.remove("hidden");
    downloadSection.classList.remove("hidden");
    setDownloadButtonsDisabled(!state.analysisId);
    persistCurrentViewState();
    showConversionFeedback();
    globalThis.OfxAnalytics?.capture('preview_viewed');
  }

  function renderConversionFeedback(message) {
    const feedback = state.feedback;
    feedbackButtons.forEach(function (button) {
      const selected = Boolean(feedback && feedback.answer === button.dataset.answer);
      button.disabled = Boolean(feedback && feedback.pending);
      button.setAttribute("aria-pressed", String(selected));
      button.querySelector(".feedback-check").hidden = !selected;
    });
    feedbackStatus.textContent = message || (feedback && feedback.answer
      ? "Obrigado pela sua avaliação! Você pode alterar sua resposta."
      : "");
  }

  async function showConversionFeedback() {
    const processingId = state.processingId || state.analysisId;
    if (!processingId) return;
    feedbackPanel.classList.add("hidden");
    state.feedback = null;
    if (window.OfxAcquisitionSurvey) {
      const surveyed = await window.OfxAcquisitionSurvey.show(processingId, state.quotaMode);
      if (surveyed || processingId !== (state.processingId || state.analysisId)) return;
    }
    if (window.OfxCoursePromotion) {
      const promoted = await window.OfxCoursePromotion.show(processingId, state.quotaMode);
      if (promoted || processingId !== (state.processingId || state.analysisId)) return;
    }
    state.feedback = { processingId, answer: null, pending: false, revision: 0 };
    feedbackPanel.classList.remove("hidden");
    renderConversionFeedback();
    void submitConversionFeedback(null);
  }

  async function submitConversionFeedback(answer) {
    const feedback = state.feedback;
    if (!feedback || feedback.pending) return;
    const revision = ++feedback.revision;
    if (answer !== null) {
      feedback.pending = true;
      renderConversionFeedback("Salvando sua avaliação...");
    }
    try {
      const response = await session.request(`${apiBase}/conversion-feedback/${encodeURIComponent(feedback.processingId)}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ answer }),
      });
      if (!response.ok) throw new Error("feedback_failed");
      const payload = await response.json();
      if (state.feedback !== feedback || feedback.revision !== revision) return;
      feedback.answer = payload.answer;
      feedback.pending = false;
      renderConversionFeedback();
    } catch (_) {
      if (state.feedback !== feedback || feedback.revision !== revision) return;
      feedback.pending = false;
      renderConversionFeedback(answer === null ? "" : "Não foi possível salvar. Tente responder novamente.");
    }
  }

  async function resumeLegacyResult() {
    const version = state.selectionVersion;
    setLoading(true);
    try {
      await confirmOwner();
      if (version !== state.selectionVersion) return;
      shieldResults(false);
      applyConversionPayload(state.heldResult);
      state.heldResult = null;
      setStatus("Leitura concluída. Confira a prévia.", "success");
      focusReview();
    } catch (error) {
      if (version === state.selectionVersion) setStatus(sessionMessage(error) + " Depois, escolha “Abrir resultado”.", "error");
    } finally {
      if (version === state.selectionVersion) setLoading(false);
    }
  }

  async function runLegacyConvert(fileOverride) {
    const version = state.selectionVersion;
    if (isQuotaLocked()) {
      setStatus("Limite semanal atingido. Crie sua conta para continuar.", "error");
      return;
    }
    if (getCapacityRetrySeconds() > 0) {
      syncConvertButton();
      return;
    }
    const file = fileOverride || (input.files && input.files[0]);
    if (!file) {
      setStatus("Selecione um arquivo antes de converter.", "error");
      return;
    }
    if (!isPdfFile(file)) {
      setStatus("Este conversor aceita somente arquivos PDF.", "error");
      return;
    }

    setLoading(true);
    setStatus("Processando arquivo...", null);
    showProgressBar();
    setProgressTarget(3);
    startProgressDrift();

    let submitted = false;
    try {
      const formData = new FormData();
      formData.append("file", file);
      await confirmOwner();
      if (version !== state.selectionVersion) return;
      submitted = true;
      const payload = await postConvert(formData, {
        onStatusEvent: function (event) {
          if (version !== state.selectionVersion) return;
          const stage = String((event && event.stage) || "").trim();
          const message = String((event && event.message) || "").trim();
          const progress = Number((event && event.progress) || 0);
          if (Number.isFinite(progress) && progress > 0) {
            setProgressTarget(progress);
          }
          if (!stage || !message || stage === "failed") return;
          if (
            stage === "document_processing" &&
            Number.isFinite(Number(event.currentPage)) &&
            Number.isFinite(Number(event.totalPages))
          ) {
            setStatusSmooth(`Lendo página ${Number(event.currentPage)} de ${Number(event.totalPages)}...`, null);
            return;
          }
          setStatusSmooth(publicMessage(message) || "Processando o documento…", null);
        },
      });
      if (version !== state.selectionVersion) return;
      if (!payload?.analysis?.analysis_id) throw buildApiError(502, null);
      state.heldResult = payload;
      await confirmOwner();
      if (version !== state.selectionVersion) return;
      applyConversionPayload(payload);
      state.heldResult = null;

      setStatus("Leitura concluída.", "success");
      setProgressTarget(100);
      focusReview();
    } catch (error) {
      if (version !== state.selectionVersion) return;
      if (state.heldResult) {
        setStatus(sessionMessage(error) + " Depois, escolha “Abrir resultado”." + supportCode("legacy"), "error");
        return;
      }
      const message = error instanceof Error ? error.message : "Erro inesperado.";
      const detail = error && typeof error === "object" ? error.detail : null;
      const status = error && typeof error === "object" ? Number(error.status || 0) : 0;
      const code = error && typeof error === "object" ? String(error.code || "") : "";
      if (status === 503 && code === "conversion_capacity_exceeded") {
        const retryAfterSeconds =
          detail && typeof detail === "object" ? Number(detail.retry_after_seconds || 15) : 15;
        startCapacityRetryCooldown(retryAfterSeconds);
        return;
      }
      if (isUnrecognizedPdfLayoutError(message)) {
        setStatusHtml(
          'Não conseguimos identificar as transações neste PDF. <a href="./contato.html">Falar com suporte</a> ou tente outro arquivo.',
          "error",
        );
        return;
      }
      if (status === 429 && code === "weekly_quota_exceeded") {
        const detailIdentityType =
          detail && typeof detail === "object" ? String(detail.identity_type || "").trim().toLowerCase() : "";
        const detailQuotaMode =
          detail && typeof detail === "object" ? String(detail.quota_mode || "").trim().toLowerCase() : "";
        const shouldShowAnonymousQuotaLock =
          detailIdentityType === "anonymous" || (!detailIdentityType && !hasUserSession());
        if (shouldShowAnonymousQuotaLock) {
          showQuotaLockOverlay(detail);
          setStatus("Você atingiu o limite gratuito desta semana.", "error");
          return;
        }
        if (detailIdentityType === "user" && (!detailQuotaMode || detailQuotaMode === "conversion")) {
          showRegisteredQuotaUpgradeOverlay(detail);
          setStatus("Seu plano gratuito chegou ao limite. Veja os planos ou fale com o suporte.", "error");
          return;
        }
      }
      if (code === "team_pages_unavailable") {
        setStatusHtml('Não foi possível usar a franquia da equipe para este arquivo. <a href="./client-area.html#team-section">Conferir acesso e saldo</a>.', "error");
        return;
      }
      if (status === 429 && code === "monthly_pages_quota_exceeded") {
        setStatus(quotaMessage(code, detail), "error");
        return;
      }
      if (status === 400 && code === "pages_limit_exceeded") {
        setStatusHtml(buildPagesLimitStatusHtml(detail), "error");
        return;
      }
      const uncertain = submitted && (!status || status >= 500 || code === "processing_failed");
      state.unknownUpload = uncertain;
      setStatus(journeyError(error, submitted ? "legacy" : "session") + (uncertain ? supportCode("legacy") : ""), "error");
    } finally {
      if (version === state.selectionVersion) setLoading(false);
    }
  }

  async function sha256File(file) {
    if (!window.crypto || !window.crypto.subtle) {
      throw new Error("Seu navegador não oferece o recurso seguro necessário para o upload direto.");
    }
    const digest = await window.crypto.subtle.digest("SHA-256", await file.arrayBuffer());
    return Array.from(new Uint8Array(digest))
      .map((value) => value.toString(16).padStart(2, "0"))
      .join("");
  }

  function publicMessage(detail) {
    const message = String(typeof detail === "string" ? detail : detail?.message || "").trim();
    // Only customer instructions from the document/review contracts may pass through.
    if (!/^(Confira |Verifique |Não (foi possível|encontramos|conseguimos|há) |O (PDF|arquivo|extrato|saldo|valor|campo|OFX) |Este (PDF|arquivo|extrato) |A (leitura|coluna|data|identificação informada|edição|inserção) |Há |Os (dados do extrato|valores|lançamentos) |Remova |Informe |Use |Escolha |Selecione |Para (baixar|converter|exportar) |Encontramos |Não identificamos )/i.test(message)) return "";
    if (/\b(?:token|traceback|exception|worker|job|bucket|s3|undefined|error|sql|stack|http|ocr)\b|https?:|[{}<>]/i.test(message)) return "";
    return message.slice(0, 500);
  }

  function quotaMessage(code, detail) {
    const reset = formatResetAt(detail?.reset_at);
    const when = reset ? " O limite será renovado em " + reset + "." : "";
    switch (code) {
      case "weekly_quota_exceeded":
        return (detail?.quota_remaining > 0
          ? "Não há conversões suficientes para todos os arquivos. Selecione menos PDFs."
          : "Você atingiu o limite semanal de conversões." + (reset ? "" : " Aguarde a renovação do limite.")) + when;
      case "monthly_pages_quota_exceeded":
        return "Não há páginas suficientes no seu plano para esta conversão. Confira o saldo mensal na sua conta." + when;
      case "monthly_document_quota_exceeded":
        return "Você atingiu o limite mensal de conversões. Confira seu plano na Área do Cliente." + when;
      case "team_pages_unavailable":
        return "Não foi possível usar a franquia da equipe. Confira o acesso e o saldo na Área do Cliente.";
      case "quota_exceeded": case "QuotaExceededError":
        return "O limite disponível não cobre esta conversão. Confira seu saldo ou aguarde a renovação.";
      default: return "";
    }
  }

  function journeyError(error, stage) {
    const status = Number(error?.status);
    const code = error?.code;
    if (stage === "prepare") return "Não foi possível preparar o PDF neste navegador. Abra o conversor em um navegador atualizado.";
    const quota = quotaMessage(code, error?.detail);
    if (quota) return quota;
    if (code === "batch_plan_required") return "Seu acesso não permite converter vários arquivos juntos. Escolha um PDF por vez.";
    if (code === "batch_file_limit_exceeded") return selectionLimitMessage();
    if (status === 401 || ["identity_changed", "access_invalid", "anonymous_invalid", "identity_missing"].includes(code)) {
      return sessionMessage(error);
    }
    if (status === 403) return "Esta sessão não tem acesso à conversão. Volte à conta usada no início.";
    if (status === 404) return "A conversão não está disponível nesta sessão. Confira se está na conta usada no início.";
    if (code === "public_request_limit" || status === 429) return "Há muitas solicitações no momento. Aguarde alguns minutos.";
    if (stage === "session") return sessionMessage(error);
    if (status === 413 || code === "file_too_large") return "O arquivo ultrapassa o tamanho permitido. Escolha um PDF menor.";
    if (stage === "upload") return "Não foi possível confirmar o envio. A conversão ainda não começou. Verifique a conexão.";
    if (code === "conversion_upload_not_ready") return "O envio ainda não foi confirmado para todos os arquivos.";
    if (stage === "submit") return "Não foi possível confirmar o início do processamento.";
    if (stage === "retry") return "Não foi possível confirmar a nova tentativa.";
    if (stage === "poll") return "Não foi possível confirmar o resultado da conversão.";
    if (stage === "legacy" && status === 400 && code !== "processing_failed") {
      return publicMessage(error.detail) || "Não foi possível interpretar o PDF. Confira se as datas e os valores estão legíveis.";
    }
    if (stage === "legacy") return "Não foi possível confirmar o resultado. Antes de reenviar, fale com o suporte.";
    if (status === 400 || status === 409) return "Não foi possível preparar a conversão. Confira a quantidade e o tamanho dos PDFs.";
    return "O serviço está indisponível no momento. Aguarde e tente novamente.";
  }

  async function fetchBatchJson(path, options) {
    const response = await session.request(apiBase + path, {
      ...options, cache: "no-store", headers: { ...options.headers, ...journeyHeaders() },
    }, { refresh: options.method === "GET" });
    const payload = await response.json().catch(() => null);
    if (!response.ok) throw buildApiError(response.status, payload?.detail);
    if (!payload) throw buildApiError(502, null);
    return payload;
  }

  async function uploadPreparedBatchFiles(files, uploads) {
    const version = state.selectionVersion;
    if (!Array.isArray(uploads) || uploads.length !== files.length) {
      throw new Error("O servidor não retornou instruções de upload para todos os arquivos.");
    }
    let nextIndex = 0;
    const sent = state.sentUploads ||= new Set();
    let uploadedCount = sent.size;
    const concurrency = Math.min(3, files.length);
    const workers = Array.from({ length: concurrency }, async function () {
      while (nextIndex < files.length && version === state.selectionVersion) {
        const index = nextIndex;
        nextIndex += 1;
        const file = files[index];
        const upload = uploads[index];
        if (sent.has(upload.job_id)) continue;
        const body = new FormData();
        Object.entries(upload.fields || {}).forEach(function ([key, value]) {
          body.append(key, String(value));
        });
        body.append("file", file);
        const response = await fetch(upload.url, { method: "POST", body, credentials: "omit", referrerPolicy: "no-referrer" });
        if (version !== state.selectionVersion || !state.isLoading) return;
        if (!response.ok) {
          throw new Error(`Não foi possível enviar ${file.name} para o armazenamento seguro.`);
        }
        sent.add(upload.job_id);
        uploadedCount += 1;
        setProgressTarget(Math.max(20, Math.round((uploadedCount / files.length) * 45)));
        setStatus(`Enviando arquivos diretamente: ${uploadedCount} de ${files.length}...`, null);
      }
    });
    const results = await Promise.allSettled(workers);
    const failure = results.find((result) => result.status === "rejected");
    if (failure) throw failure.reason;
  }

  function isFiscalBatchJob(job) {
    return job.error_code === "fiscal_invoice" || (
      ["UnsupportedDocumentContentError", "unsupported_document_type"].includes(job.error_code) &&
      String(job.error_message || "").startsWith("Este arquivo é uma nota fiscal eletrônica (NF-e ou NFS-e)")
    );
  }

  function batchFailureMessage(job) {
    if (job.status === "expired") return "O arquivo expirou. Selecione-o novamente para converter.";
    if (isFiscalBatchJob(job)) return "Nota fiscal identificada. No PRO, selecione a empresa e importe a nota na gestão fiscal, quando habilitada.";
    if (job.error_code === "upload_failed") return "O envio deste arquivo falhou. Selecione-o novamente para enviar.";
    const quota = quotaMessage(job.failure_reason || job.error_code);
    if (quota) return quota;
    if (["TimeoutError", "ConnectionError", "ocr_service_unavailable"].includes(job.error_code)) {
      return "O serviço de leitura está indisponível. Aguarde alguns minutos antes de tentar novamente." + supportCode("processing");
    }
    if (job.error_code === "password_protected_pdf") return "O PDF está protegido por senha. Use uma cópia sem senha.";
    if (["FileTooLargeError", "file_too_large"].includes(job.error_code)) return "O arquivo ultrapassa o tamanho permitido. Escolha um PDF menor.";
    if (["MaxPagesPerFileExceededError", "pages_limit_exceeded"].includes(job.error_code)) return "O PDF excede o limite de páginas. Escolha um arquivo menor.";
    const publicCodes = ["InvalidFileContentError", "PdfFinancialValidationError", "OcrFinancialAmbiguityError",
      "MonetaryPrecisionError", "ConflictingPostingError",
      "UnsupportedDocumentContentError", "CrossPageTransactionSplitError", "invalid_pdf_content", "insufficient_text",
      "pages_limit_exceeded", "quota_exceeded", "password_protected_pdf", "file_too_large", "unsupported_document_type",
      "unsupported_type", "cross_page_transaction_split", "ocr_service_unavailable"];
    const message = publicCodes.includes(job.error_code) ? String(job.error_message || "").trim().slice(0, 500) : "";
    if (message.startsWith("PDF text was extracted")) return "O texto foi lido, mas não foi possível associar datas e valores aos lançamentos. Confira o PDF original.";
    if (["PdfFinancialValidationError", "OcrFinancialAmbiguityError", "MonetaryPrecisionError", "ConflictingPostingError"].includes(job.error_code)) {
      return publicMessage(message) ||
        "Arquivo não convertido. Não foi possível confirmar os dados financeiros. Confira as datas, os valores e os sinais no documento original.";
    }
    return publicMessage(message) || (publicCodes.includes(job.error_code)
      ? "Não foi possível interpretar o documento. Confira as datas e os valores no PDF."
      : "Não foi possível concluir o processamento. Aguarde um momento antes de tentar novamente." + supportCode("processing"));
  }

  function jobLabel(job) {
    const index = state.batchResults.indexOf(job);
    return state.batchResults.length > 1 ? `${index + 1} de ${state.batchResults.length} · ${job.filename}` : job.filename;
  }

  function batchLabel() {
    const job = state.batchResults.find((item) => item.job_id === state.activeJobId);
    return job ? (state.batchResults.length > 1 ? jobLabel(job) : "") : state.restoredBatchLabel || "";
  }

  function openBatchJob(job) {
    if (!state.batchResults.includes(job) || job.status !== "completed" || !job.result?.analysis?.analysis_id) return;
    if (state.activeJobId === job.job_id) return;
    state.activeJobId = job.job_id;
    state.activeBatchFilename = job.filename;
    state.editingRowId = null;
    state.editDraft = null;
    setEditorBusy(false);
    const saved = state.batchViews.get(job.job_id);
    if (saved && saved.analysis_id === job.result.analysis.analysis_id) {
      restoreViewFromState(saved);
      persistCurrentViewState();
    } else {
      applyConversionPayload(job.result);
    }
  }

  // The server can return jobs in a different order. Upload IDs preserve the
  // input order even when two different PDFs share the same filename.
  function orderedBatchJobs(payload, batchId, expected) {
    const jobs = new Map((payload.jobs || []).map((job) => [job.job_id, job]));
    if (!batchId || payload.batch_id !== batchId || jobs.size !== expected.length || jobs.size !== payload.jobs?.length ||
        new Set(expected.map((item) => item.job_id)).size !== expected.length ||
        !expected.length || expected.some((item) => !item.job_id || !jobs.has(item.job_id))) {
      throw new Error("Não foi possível confirmar os arquivos desta conversão. Tente novamente.");
    }
    return expected.map((item) => jobs.get(item.job_id));
  }

  async function retryBatchJob(job) {
    const batchId = state.activeBatchId;
    if (state.isLoading || state.pendingBatch || !batchId || !state.batchResults.includes(job)) return;
    const version = state.selectionVersion;
    setLoading(true);
    renderBatchResults(state.batchResults);
    setStatus(`Processando novamente ${job.filename}...`, null);
    try {
      await confirmOwner();
      if (version !== state.selectionVersion) return;
      rememberBatch(batchId, state.batchResults, job.job_id);
      const queued = await fetchBatchJson(`/api/conversion-batches/${encodeURIComponent(batchId)}/jobs/${encodeURIComponent(job.job_id)}/retry`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: "{}",
      });
      if (version !== state.selectionVersion || state.activeBatchId !== batchId) return;
      renderBatchResults(orderedBatchJobs(queued, batchId, state.batchResults));
      const completed = await pollConversionBatch(batchId);
      if (version !== state.selectionVersion || state.activeBatchId !== batchId) return;
      await confirmOwner();
      if (version !== state.selectionVersion) return;
      renderBatchResults(orderedBatchJobs(completed, batchId, state.batchResults));
      forgetPending();
      const retried = completed.jobs.find((item) => item.job_id === job.job_id);
      if (completed.jobs.length === 1 && retried && retried.status !== "completed") {
        setStatus(batchFailureMessage(retried), "error");
        return;
      }
      setStatus(retried && retried.status === "completed"
        ? `${job.filename} foi convertido. Escolha Revisar para abrir o resultado.`
        : `${job.filename} ainda precisa de atenção. Confira o motivo na lista.`, null);
    } catch (error) {
      if (version === state.selectionVersion && state.activeBatchId === batchId) reportInterruption(error, "retry");
    } finally {
      if (version === state.selectionVersion) {
        setLoading(false);
        renderBatchResults(state.batchResults);
      }
    }
  }

  let reviewIntent = 0;

  function renderBatchResults(jobs) {
    state.batchResults = Array.isArray(jobs) ? jobs : [];
    batchResultsPanel.innerHTML = "";
    if (!state.batchResults.length) {
      batchResultsPanel.classList.add("hidden");
      return;
    }
    const title = document.createElement("strong");
    title.textContent = "Resultados do lote";
    batchResultsPanel.appendChild(title);
    const list = document.createElement("div");
    list.className = "batch-results-list";
    state.batchResults.forEach(function (job) {
      const row = document.createElement("div");
      row.className = `batch-result-row batch-result-${String(job.status || "unknown")}`;
      const label = document.createElement("span");
      const details = document.createElement("div");
      details.className = "batch-result-details";
      const statusLabel = job.status === "completed"
        ? "Concluído"
        : isFiscalBatchJob(job) ? "Nota fiscal identificada"
        : job.status === "failed" || job.status === "expired"
          ? "Falhou"
          : "Processando";
      label.textContent = `${jobLabel(job)}: ${statusLabel}`;
      label.id = "batch-item-" + state.batchResults.indexOf(job);
      details.appendChild(label);
      if (state.batchResults.length > 1 && ["failed", "expired"].includes(job.status)) {
        const message = document.createElement("p");
        message.textContent = batchFailureMessage(job);
        details.appendChild(message);
      }
      row.appendChild(details);
      if (isFiscalBatchJob(job)) row.classList.add("batch-result-fiscal");
      if (job.status === "completed" && job.result?.analysis?.analysis_id) {
        const reviewButton = document.createElement("button");
        reviewButton.type = "button";
        reviewButton.className = "btn btn-inline btn-ghost";
        reviewButton.textContent = "Revisar";
        reviewButton.disabled = state.reviewSaving;
        reviewButton.setAttribute("aria-describedby", label.id);
        reviewButton.addEventListener("click", async function () {
          if (state.reviewSaving || !state.batchResults.includes(job)) return;
          const intent = ++reviewIntent;
          const current = () => intent === reviewIntent && !state.reviewSaving && state.batchResults.includes(job);
          try { await confirmOwner(); } catch (error) {
            if (current()) setStatus(sessionMessage(error), "error");
            return;
          }
          if (!current()) return;
          openBatchJob(job);
          setStatus(`Exibindo o resultado de ${job.filename}.`, "success");
          focusReview();
        });
        row.appendChild(reviewButton);
      } else if (job.status === "failed" && !isFiscalBatchJob(job) && job.ocr_mode !== "pro" &&
        !quotaMessage(job.failure_reason || job.error_code) &&
        !["upload_failed", "unsupported_type", "unsupported_document_type", "UnsupportedDocumentContentError",
          "file_too_large", "FileTooLargeError", "MaxPagesPerFileExceededError", "pages_limit_exceeded", "password_protected_pdf"].includes(job.error_code)) {
        const retry = document.createElement("button");
        retry.type = "button";
        retry.className = "btn btn-inline btn-ghost";
        retry.textContent = "Tentar este arquivo novamente";
        retry.disabled = state.isLoading || !state.activeBatchId || Boolean(state.pendingBatch);
        retry.setAttribute("aria-describedby", label.id);
        retry.addEventListener("click", () => void retryBatchJob(job));
        row.appendChild(retry);
      }
      list.appendChild(row);
    });
    batchResultsPanel.appendChild(list);
    batchResultsPanel.classList.remove("hidden");
  }

  async function pollConversionBatch(batchId) {
    const version = state.selectionVersion;
    const deadline = Date.now() + 15 * 60 * 1000;
    while (version === state.selectionVersion && Date.now() < deadline) {
      const payload = await fetchBatchJson(`/api/conversion-batches/${encodeURIComponent(batchId)}`, {
        method: "GET",
      });
      if (version !== state.selectionVersion) return;
      const jobs = orderedBatchJobs(payload, batchId, state.pendingBatch.jobs);
      if (!state.pendingBatch.retry && jobs.some(job => ["uploading", "uploaded"].includes(job.status))) {
        state.pendingBatch.awaitingSubmit = true;
        writeTab(pendingKey, state.pendingBatch);
        throw buildApiError(409, { code: "conversion_upload_not_ready" });
      }
      const terminalCount = jobs.filter(function (job) {
        return ["completed", "failed", "expired"].includes(String(job.status || ""));
      }).length;
      setStatus(jobs.length === 1 ? "Processando arquivo..." : `Processando lote: ${terminalCount} de ${jobs.length} concluídos...`, null);
      if (jobs.length) {
        setProgressTarget(50 + Math.round((terminalCount / jobs.length) * 50));
      }
      if (["completed", "completed_with_errors", "failed"].includes(String(payload.status || ""))) {
        return payload;
      }
      await new Promise((resolve) => window.setTimeout(resolve, 2500));
    }
    throw new Error("O lote continua em processamento. Tente consultar novamente em alguns minutos.");
  }

  function rememberBatch(id, jobs, retry = null) {
    // Keep only owner-scoped references. Never persist upload credentials or PDF metadata.
    state.pendingBatch = { id, jobs: jobs.map(({ job_id }) => ({ job_id })), retry, trace, binding: owner.binding };
    writeTab(pendingKey, state.pendingBatch);
  }

  function forgetPending() {
    state.pendingBatch = null;
    state.createKey = null;
    writeTab(pendingKey, null);
  }

  function reportInterruption(error, stage) {
    let message = journeyError(error, stage);
    if (state.pendingBatch) message += state.pendingBatch.awaitingSubmit
      ? " Escolha “Iniciar processamento” para continuar com os mesmos arquivos." : " Use “Consultar andamento” antes de reenviar.";
    if (!quotaMessage(error?.code) && error?.status !== 429) message += supportCode(stage);
    setStatus(message, "error");
  }

  function showBatchOutcome(completed, pending) {
    const ordered = orderedBatchJobs(completed, pending.id, pending.jobs);
    if (ordered.some(job => !["failed", "completed", "expired"].includes(job.status) ||
        (job.status === "completed" && !job.result?.analysis?.analysis_id))) {
      throw buildApiError(502, null);
    }
    shieldResults(false);
    if (pending.retry && state.analysisSnapshot && !state.activeJobId) {
      const matches = ordered.filter(job => job.job_id === state.restoredJobId &&
        job.result?.analysis?.analysis_id === state.analysisId &&
        (job.result.processing_id || state.analysisId) === state.processingId);
      if (matches.length !== 1) throw buildApiError(409, null);
      state.activeJobId = matches[0].job_id;
      state.activeBatchFilename = matches[0].filename;
    }
    state.activeBatchId = pending.id;
    renderBatchResults(ordered);
    if (state.activeJobId) persistCurrentViewState();
    forgetPending();
    const successful = ordered.filter(job => job.status === "completed");
    if (!successful.length) {
      setStatus(ordered.length === 1
        ? batchFailureMessage(ordered[0])
        : "Nenhum arquivo foi convertido. Confira os motivos abaixo.", "error");
      return;
    }
    if (!state.analysisSnapshot) openBatchJob(successful[0]);
    const partial = successful.length < ordered.length;
    setProgressTarget(100);
    setStatus(ordered.length === 1
      ? "Arquivo convertido. Confira a prévia e baixe o resultado."
      : partial
        ? successful.length + " de " + ordered.length + " arquivos convertidos. Confira as falhas e escolha um resultado para revisar."
        : successful.length + " arquivos convertidos. Escolha o resultado que deseja revisar.",
    partial ? null : "success");
    focusReview();
  }

  async function runAsyncBatchConvert(files) {
    const version = state.selectionVersion;
    const resuming = Boolean(state.pendingBatch);
    let stage = "session";
    setLoading(true);
    setStatus(resuming ? "Consultando a conversão…" : files.length === 1 ? "Preparando o PDF…" : "Preparando os PDFs…", null);
    showProgressBar();
    setProgressTarget(3);
    startProgressDrift();
    try {
      await confirmOwner();
      if (version !== state.selectionVersion) return;
      if (!resuming) {
        stage = "prepare";
        const contracts = [];
        for (const file of files) {
          contracts.push({ filename: file.name, content_type: file.type || "application/pdf", size_bytes: file.size,
            sha256_hex: await sha256File(file) });
          if (version !== state.selectionVersion) return;
        }
        stage = "create";
        state.createKey ||= newTrace();
        const created = await fetchBatchJson("/api/conversion-batches", {
          method: "POST", headers: { "Content-Type": "application/json", "Idempotency-Key": state.createKey },
          body: JSON.stringify({ files: contracts }),
        });
        if (version !== state.selectionVersion) return;
        stage = "upload";
        if (!created.batch_id || created.uploads?.length !== files.length ||
            created.uploads.some(item => !item.job_id) || new Set(created.uploads.map(item => item.job_id)).size !== files.length) {
          throw buildApiError(502, null);
        }
        if (created.created === false && created.jobs?.some(item => item.status !== "uploading")) {
          rememberBatch(created.batch_id, created.uploads);
        } else {
          await confirmOwner();
          if (version !== state.selectionVersion) return;
          await uploadPreparedBatchFiles(files, created.uploads);
          if (version !== state.selectionVersion) return;
          rememberBatch(created.batch_id, created.uploads);
          state.pendingBatch.awaitingSubmit = true;
          writeTab(pendingKey, state.pendingBatch);
        }
      }
      const pending = state.pendingBatch;
      if (pending.awaitingSubmit) {
        await confirmOwner();
        if (version !== state.selectionVersion) return;
        stage = "submit";
        setStatus("Envio concluído. Iniciando a conversão…", null);
        setProgressTarget(48);
        // Persist the uncertain state before dispatch. A lost response only permits GET.
        pending.awaitingSubmit = false;
        writeTab(pendingKey, pending);
        await fetchBatchJson("/api/conversion-batches/" + encodeURIComponent(pending.id) + "/submit", {
          method: "POST", headers: { "Content-Type": "application/json" }, body: "{}",
        });
        if (version !== state.selectionVersion) return;
      }
      stage = "poll";
      const completed = await pollConversionBatch(pending.id);
      if (version !== state.selectionVersion) return;
      await confirmOwner();
      if (version !== state.selectionVersion) return;
      showBatchOutcome(completed, pending);
    } catch (error) {
      if (version !== state.selectionVersion) return;
      if (stage === "create" && error?.status === 409 && error.code === "async_conversion_disabled") {
        state.conversionRuntime = { directBatchEnabled: false, batchMaxFiles: 1 };
        input.multiple = false;
        emptyHint.textContent = "Arraste o arquivo aqui";
        if (files.length === 1) return await runLegacyConvert(files[0]);
        input.value = "";
        setSelectedFileLabel();
        setStatus("A conversão de vários arquivos está indisponível. Escolha um PDF por vez.", "error");
        return;
      }
      if (stage === "submit" && error?.status === 401 && state.pendingBatch) {
        state.pendingBatch.awaitingSubmit = true;
        writeTab(pendingKey, state.pendingBatch);
      }
      if (stage === "create" && error?.code === "weekly_quota_exceeded" && !error.detail.quota_remaining) {
        if (error.detail.identity_type === "anonymous") showQuotaLockOverlay(error.detail);
        else if (error.detail.identity_type === "user") showRegisteredQuotaUpgradeOverlay(error.detail);
      }
      reportInterruption(error, stage);
    } finally {
      if (version === state.selectionVersion) {
        setLoading(false);
        renderBatchResults(state.batchResults);
      }
    }
  }

  async function runConvert() {
    if (state.isLoading || state.unknownUpload || state.reviewSaving) return;
    if (!state.initialized) {
      if (state.rechecking) return;
      const version = state.selectionVersion;
      state.rechecking = true;
      await sessionReady;
      if (!state.initialized && version === state.selectionVersion) await (sessionReady = initializePage());
      state.rechecking = false;
      if (version !== state.selectionVersion || !state.initialized || state.isLoading) return;
    }
    if (state.heldResult) return resumeLegacyResult();
    if (state.pendingBatch) return runAsyncBatchConvert([]);
    if (state.analysisSnapshot) {
      const version = state.selectionVersion;
      try { await confirmOwner(); } catch (error) {
        if (version === state.selectionVersion) setStatus(sessionMessage(error), "error");
        return;
      }
      if (version !== state.selectionVersion || state.reviewSaving || state.isLoading) return;
    }
    if (isQuotaLocked()) {
      globalThis.OfxAnalytics?.capture('quota_notice_viewed');
      setStatus("Limite semanal atingido. Crie sua conta para continuar.", "error");
      return;
    }
    if (getCapacityRetrySeconds() > 0) {
      syncConvertButton();
      return;
    }
    const files = input.files ? Array.from(input.files) : [];
    if (!files.length) {
      setStatus("Selecione pelo menos um arquivo antes de converter.", "error");
      return;
    }
    if (files.some((file) => !isPdfFile(file))) {
      setStatus("Este conversor aceita somente arquivos PDF.", "error");
      return;
    }
    if (files.length > state.conversionRuntime.batchMaxFiles) {
      setStatus(selectionLimitMessage(), "error");
      return;
    }
    const reuse = state.createKey;
    const uploaded = state.sentUploads;
    resetConversionSession({ silent: true, keepSelection: true });
    state.createKey = reuse;
    state.sentUploads = reuse ? uploaded : null;
    if (!reuse) trace = newTrace();
    globalThis.OfxAnalytics?.capture('upload_started');
    if (state.conversionRuntime.directBatchEnabled) {
      return runAsyncBatchConvert(files);
    }
    return runLegacyConvert(files[0]);
  }

  function resolveDownloadConfig(fileFormat) {
    if (fileFormat === "csv") {
      const processingId = state.processingId || state.analysisId;
      return {
        format: "csv", reportFormat: "csv", targetId: processingId,
        endpoint: processingId ? `${apiBase}/convert-report/${processingId}` : "",
        fileName: buildFallbackDownloadFilename("csv"),
        errorMessage: "Falha ao baixar CSV.", networkErrorMessage: "Falha de rede ao baixar CSV.",
      };
    }
    if (fileFormat === "excel") {
      const processingId = state.processingId || state.analysisId;
      return {
        format: "excel",
        reportFormat: "xlsx",
        targetId: processingId,
        endpoint: processingId ? `${apiBase}/convert-report/${processingId}` : "",
        fileName: buildFallbackDownloadFilename("xlsx"),
        errorMessage: "Falha ao baixar Excel.",
        networkErrorMessage: "Falha de rede ao baixar Excel.",
      };
    }
    const processingId = state.processingId || state.analysisId;
    return {
      format: "ofx",
      reportFormat: "ofx",
      targetId: processingId,
      endpoint: processingId ? `${apiBase}/convert-report/${processingId}` : "",
      fileName: buildFallbackDownloadFilename("ofx"),
      errorMessage: "Falha ao baixar OFX.",
      networkErrorMessage: "Falha de rede ao baixar OFX.",
    };
  }

  async function runDownloadReport(formatOverride) {
    const snapshot = state.analysisSnapshot;
    if (!snapshot || state.reviewSaving) return;
    let version = state.reviewVersion;
    const isCurrent = () => snapshot === state.analysisSnapshot && version === state.reviewVersion;
    const notify = (message, kind) => {
      if (isCurrent()) setStatus(message, kind, "download");
    };
    const selectedFormat = String(formatOverride || outputFormat).trim().toLowerCase();
    const requestedFormat = ["excel", "csv"].includes(selectedFormat) ? selectedFormat : "ofx";
    const downloadConfig = resolveDownloadConfig(requestedFormat);
    const report = financialDocument(state.analysisSnapshot);
    if (report && !report.export.available_formats.includes(downloadConfig.reportFormat)) {
      notify(report.export.reason, "error");
      return;
    }
    if (!downloadConfig.targetId) {
      notify("Converta um arquivo antes de baixar.", "error");
      return;
    }
    const notices = new Map();
    for (const row of state.previewRows) {
      const scope = row.statement_account;
      const review = scope?.ofx_review || scope?.account_review;
      if (review?.difference || review?.net_change || review?.outside_start || review?.outside_end) {
        notices.set(scope.block_id, `${accountLabel(scope)} — ${ofxReviewNotice(scope)}`);
      }
    }
    if (notices.size && !window.confirm([...notices.values(), "Deseja baixar o arquivo mesmo assim?"].join("\n"))) return;
    try {
      await ensureReviewSession();
      if (!isCurrent() || downloadConfig.targetId !== (state.processingId || state.analysisId)) return;
      const receipt = pendingWrite(downloadConfig.targetId);
      const savingSettings = requestedFormat === "ofx" && !report && !isPayablesReport(state.analysisSnapshot) &&
        !hasStatementAccounts(state.analysisSnapshot) && Object.keys(state.pendingSettings).length;
      if (receipt && !(receipt.settings && savingSettings)) {
        setReviewSaving(true);
        version = state.reviewVersion;
        await resolvePendingWrite(downloadConfig.targetId);
        return;
      }
      const query = buildIdentityQueryParams();
      notify("Preparando download...", null);
      if (downloadConfig.reportFormat) {
        query.set("format", downloadConfig.reportFormat);
      }
      if (requestedFormat === "ofx" && report) {
        const bankCode = normalizeDigits(state.bankCodeOverride || "").slice(0, 3);
        const branch = normalizeDigits(state.bankBranchOverride || "");
        const account = normalizeDigits(state.accountNumberOverride || "");
        if (!bankCode || !branch || !account) {
          notify("Informe banco, agência e conta de destino para exportar os recebimentos em OFX.", "error");
          return;
        }
        query.set("bank_code", bankCode);
        query.set("bank_branch", branch);
        query.set("account_number", account);
      } else if (savingSettings) {
        setReviewSaving(true);
        version = state.reviewVersion;
        const settings = { ...state.pendingSettings };
        const settingsPayload = await saveReview(downloadConfig.targetId, { edits: [], ...settings });
        if (!isCurrent() || downloadConfig.targetId !== state.processingId) return;
        for (const [field, value] of Object.entries(settings)) {
          if (state.pendingSettings[field] === value) delete state.pendingSettings[field];
        }
        if (Array.isArray(settingsPayload.preview_transactions)) {
          applySavedReview(settingsPayload);
          renderRows();
        } else if (settingsPayload.updated_at) {
          state.analysisSnapshot.updated_at = settingsPayload.updated_at;
        }
        persistCurrentViewState();
        setReviewSaving(false);
      }
      const url = `${downloadConfig.endpoint}?${query.toString()}`;
      const response = await session.request(url, {
        method: "GET", headers: journeyHeaders(), cache: "no-store",
      });
      if (!response.ok) {
        const payload = await response.json().catch(() => ({}));
        const detail = payload && typeof payload === "object" ? payload.detail : null;
        const message = reviewError(response.status, detail, downloadConfig.errorMessage);
        notify(message, "error");
        return;
      }

      const blob = await response.blob();
      if (!isCurrent()) return;
      await ensureReviewSession();
      if (!isCurrent()) return;
      const objectUrl = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = objectUrl;
      const contentDisposition = response.headers.get("content-disposition");
      const serverFileName = parseDownloadFilenameFromContentDisposition(contentDisposition);
      anchor.download = serverFileName || downloadConfig.fileName;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(objectUrl);
      notify("Download iniciado.", "success");
    } catch (error) {
      notify(error?.status ? error.message : "Não foi possível baixar o arquivo. Confira a conexão e tente novamente." + supportCode("export"), "error");
    } finally {
      if (isCurrent() && state.reviewSaving) setReviewSaving(false);
    }
  }

  function bindDropzone() {
    chooseFileBtn.addEventListener("click", () => input.click());
    dropzone.addEventListener("click", (event) => {
      if (!state.isLoading && !event.target.closest("button, input")) input.click();
    });
    dropzone.addEventListener("dragover", (event) => {
      event.preventDefault();
      dropzone.classList.add("is-dragover");
    });

    dropzone.addEventListener("dragleave", () => {
      dropzone.classList.remove("is-dragover");
    });

    dropzone.addEventListener("drop", (event) => {
      event.preventDefault();
      dropzone.classList.remove("is-dragover");
      if (state.isLoading || !event.dataTransfer || !event.dataTransfer.files || event.dataTransfer.files.length === 0) {
        return;
      }
      const droppedFiles = Array.from(event.dataTransfer.files);
      if (droppedFiles.some((file) => !isPdfFile(file))) {
        resetConversionSession({ silent: true });
        setStatus("Este conversor aceita somente arquivos PDF.", "error");
        return;
      }
      if (droppedFiles.length > state.conversionRuntime.batchMaxFiles) {
        resetConversionSession({ silent: true });
        setStatus(selectionLimitMessage(), "error");
        return;
      }
      input.files = event.dataTransfer.files;
      input.dispatchEvent(new Event("change", { bubbles: true }));
    });
  }

  function selectionLimitMessage() {
    const limit = state.conversionRuntime.batchMaxFiles;
    return limit === 1 ? "Escolha apenas um PDF por vez." : `Selecione no máximo ${limit} arquivos por lote.`;
  }

  input.addEventListener("change", () => {
    resetConversionSession({ silent: true, keepSelection: true });
    const files = input.files ? Array.from(input.files) : [];
    if (files.some((file) => !isPdfFile(file))) {
      input.value = "";
      setSelectedFileLabel();
      setStatus("Este conversor aceita somente arquivos PDF.", "error");
      return;
    }
    if (files.length > state.conversionRuntime.batchMaxFiles) {
      input.value = "";
      setSelectedFileLabel();
      setStatus(selectionLimitMessage(), "error");
      return;
    }
    setSelectedFileLabel();
    setStatus("", null);
    if (files.length) convertBtn.focus();
  });

  reviewRows.addEventListener("click", (event) => {
    const target = event.target;
    if (!(target instanceof HTMLElement)) {
      return;
    }
    const actionTarget = target.closest("[data-action]");
    if (!(actionTarget instanceof HTMLElement)) {
      return;
    }
    const action = actionTarget.dataset.action;
    if (!action) {
      return;
    }
    if (action === "explain") {
      const detail = document.getElementById(actionTarget.getAttribute("aria-controls"));
      detail.open = !detail.open;
      detail.querySelector("summary").focus();
      return;
    }
    if (action === "previous-signal" || action === "next-signal") {
      const rows = [...reviewRows.querySelectorAll(".row-has-warning:not(.row-deleted)")];
      const current = rows.indexOf(actionTarget.closest("tr"));
      const step = action === "next-signal" ? 1 : -1;
      const row = rows[(current + step + rows.length) % rows.length];
      focusSection(row, row);
      return;
    }
    if (action === "edit-row") {
      const rowId = actionTarget.dataset.rowId || "";
      const row = state.previewRows.find((item) => item.rowId === rowId);
      if (row && row.is_deleted) {
        return;
      }
      startEditingRow(rowId);
      return;
    }
    if (action === "cancel-row") {
      cancelEditingRow();
      return;
    }
    if (action === "save-row") {
      void saveEditingRow(actionTarget.dataset.rowId || "");
      return;
    }
    if (action === "delete-row") {
      void deleteRow(actionTarget.dataset.rowId || "");
      return;
    }
    if (action === "revert-row") {
      void revertRowToOriginal(actionTarget.dataset.rowId || "");
    }
  });

  rowEditor.querySelector("form").addEventListener("submit", (event) => {
    event.preventDefault();
    void saveEditingRow(state.editingRowId);
  });
  rowEditor.addEventListener("cancel", (event) => {
    event.preventDefault();
    cancelEditingRow();
  });
  rowEditor.addEventListener("click", (event) => {
    if (event.target.closest('[data-action="cancel-row"]')) cancelEditingRow();
    if (event.target === rowEditor) {
      const bounds = rowEditor.getBoundingClientRect();
      if (event.clientX < bounds.left || event.clientX > bounds.right || event.clientY < bounds.top || event.clientY > bounds.bottom) {
        cancelEditingRow();
      }
    }
  });
  rowEditor.addEventListener("input", (event) => {
    const target = event.target;
    if (!(target instanceof HTMLInputElement || target instanceof HTMLTextAreaElement)) {
      return;
    }
    const field = target.dataset.editField;
    if (!field || !state.editDraft) {
      return;
    }
    if (field === "date") {
      if (target.type === "date") {
        updateEditDraft(field, target.value);
        return;
      }
      const masked = applyDateInputMask(target.value);
      if (masked !== target.value) {
        target.value = masked;
      }
      updateEditDraft(field, masked);
      return;
    }
    updateEditDraft(field, target.value);
  });
  document.addEventListener("click", (event) => {
    reviewRows.querySelectorAll(".row-actions-menu[open]").forEach((menu) => {
      if (!menu.contains(event.target)) menu.open = false;
    });
  });
  reviewRows.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      const menu = event.target.closest(".row-actions-menu[open]");
      if (menu) { menu.open = false; menu.querySelector("summary").focus(); }
      const detail = event.target.closest(".row-warning-detail[open]");
      if (detail) { detail.open = false; detail.querySelector("summary").focus(); }
    }
  });
  kpis.addEventListener("input", function (event) {
    const target = event.target;
    if (!(target instanceof HTMLInputElement || target instanceof HTMLSelectElement)) {
      return;
    }
    if (target.id === "bank-branch-input") {
      target.value = normalizeBankBranchDisplay(target.value);
      return;
    }
    if (target.id === "account-number-input") {
      target.value = normalizeAccountDisplay(target.value);
    }
  });
  kpis.addEventListener("change", function (event) {
    const target = event.target;
    if (!(target instanceof HTMLInputElement || target instanceof HTMLSelectElement)) {
      return;
    }
    if (target.id === "bank-branch-input") {
      state.bankBranchOverride = normalizeBankBranchDisplay(target.value);
      target.value = state.bankBranchOverride;
      const branch = bankIdentifierForEdit(state.bankBranchOverride);
      if (branch) state.pendingSettings.bank_branch = branch;
      else delete state.pendingSettings.bank_branch;
      persistCurrentViewState();
      setStatus("Agência atualizada para o próximo download OFX.", "success");
      return;
    }
    if (target.id === "account-number-input") {
      state.accountNumberOverride = normalizeAccountDisplay(target.value);
      target.value = state.accountNumberOverride;
      const account = bankIdentifierForEdit(state.accountNumberOverride);
      if (account) state.pendingSettings.account_number = account;
      else delete state.pendingSettings.account_number;
      persistCurrentViewState();
      setStatus("Conta atualizada para o próximo download OFX.", "success");
      return;
    }
    if (target.id === "bank-code-select") {
      state.bankCodeOverride = normalizeDigits(target.value).slice(0, 3);
      const digits = normalizeDigits(state.bankCodeOverride);
      if (digits) state.pendingSettings.bank_code = digits;
      else delete state.pendingSettings.bank_code;
      persistCurrentViewState();
      setStatus(
        state.bankCodeOverride
          ? "Banco atualizado para o próximo download OFX."
          : "Banco automático ativado para o próximo download OFX.",
        "success",
      );
      return;
    }
    if (target.id === "opening-balance-input") {
      const parsed = parsePtBrMoney(target.value);
      if (parsed === null) {
        setStatus("Saldo anterior inválido. Use formato como 56.276,06", "error");
        target.value = toMoneyInputValue(state.openingBalanceOverride);
        return;
      }
      state.openingBalanceOverride = parsed;
      state.openingBalanceManuallyEdited = true;
      state.pendingSettings.opening_balance = parsed;
      target.value = toMoneyInputValue(parsed);
      persistCurrentViewState();
      renderRows();
      setStatus("Saldo anterior atualizado para a revisão e o próximo download OFX.", "success");
      return;
    }
    if (target.id !== "closing-balance-input") {
      return;
    }
    const parsed = parsePtBrMoney(target.value);
    if (parsed === null) {
      setStatus("Saldo final inválido. Use formato como 56.276,06", "error");
      target.value = toMoneyInputValue(state.closingBalanceOverride);
      return;
    }
    state.closingBalanceOverride = parsed;
    state.closingBalanceManuallyEdited = true;
    state.pendingSettings.closing_balance = parsed;
    updateOfxNotices();
    target.value = toMoneyInputValue(parsed);
    persistCurrentViewState();
    setStatus("Saldo final atualizado para o próximo download OFX.", "success");
  });
  convertBtn.addEventListener("click", runConvert);
  if (addRowBtn) addRowBtn.addEventListener("click", startInsertRow);
  if (hasDualDownloadButtons) {
    downloadOfxBtn.addEventListener("click", function () {
      void runDownloadReport("ofx");
    });
    downloadExcelBtn.addEventListener("click", function () {
      void runDownloadReport("excel");
    });
  } else if (defaultDownloadBtn) {
    defaultDownloadBtn.addEventListener("click", function () {
      void runDownloadReport(outputFormat);
    });
    if (downloadOfxBtn && downloadOfxBtn !== defaultDownloadBtn) {
      downloadOfxBtn.addEventListener("click", function () { void runDownloadReport("ofx"); });
    }
    if (downloadExcelBtn && downloadExcelBtn !== defaultDownloadBtn) {
      downloadExcelBtn.addEventListener("click", function () { void runDownloadReport("excel"); });
    }
  }
  if (downloadCsvBtn) {
    downloadCsvBtn.addEventListener("click", function () {
      void runDownloadReport("csv");
    });
  }
  if (clearFileBtn) {
    clearFileBtn.addEventListener("click", (event) => {
      event.preventDefault();
      event.stopPropagation();
      clearSelectedFile();
    });
  }

  bindDropzone();
  window.addEventListener("focus", () => {
    void syncUploadLimitsBySession(true);
    void syncQuotaLockState();
  });
  window.addEventListener("storage", () => {
    void syncQuotaLockState();
  });
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") {
      void syncQuotaLockState();
    }
  });
  if (menuToggle && topLinks) {
    menuToggle.closest("header").addEventListener("keydown", (event) => {
      if (event.key === "Escape" && topLinks.classList.contains("is-open")) {
        menuToggle.click();
        menuToggle.focus();
      }
    });
    menuToggle.addEventListener("click", function () {
      const open = topLinks.classList.toggle("is-open");
      menuToggle.setAttribute("aria-expanded", open ? "true" : "false");
    });
  }
  async function initializePage() {
    const version = state.selectionVersion;
    updateQuotaRemainingLabel();
    forceUnlockUi();
    setSelectedFileLabel();
    try {
      const didForceLogout = await consumeLogoutQueryFlag();
      const pending = readTab(pendingKey);
      const previous = loadViewState();
      const initial = await probeOwner();
      if (!initial && requireAuthAccess) {
        redirectToInternalLogin();
        return;
      }
      owner = initial || await ensureAnonymousSession();
      if (owner.identity_type === "anonymous") writeTab(visitorKey, true);
      if (owner.identity_type === "user") await getSessionValidationState();
      if (!(await enforceAuthenticatedAccess())) return;
      await syncConversionRuntime();
      state.initialized = true;
      syncHeroAuthLinks();
      if (hasUserSession()) {
        void hydrateTopAccountEmail();
        void syncUploadLimitsBySession();
      }
      void loadBankOptions();
      syncQuotaAuthLinks();
      if (version !== state.selectionVersion || input.files.length) return;
      const reload = getNavigationType() === "reload";
      if (pending && pending.binding === owner.binding && pending.id && Array.isArray(pending.jobs)) {
        trace = pending.trace;
        state.pendingBatch = pending;
        syncConvertButton();
        setStatus(pending.awaitingSubmit
          ? "O envio terminou. Escolha “Iniciar processamento” para continuar."
          : "Há uma conversão sem confirmação. Escolha “Consultar andamento” para ver o resultado.", null);
      } else if (pending || previous?.owner_binding && previous.owner_binding !== owner.binding) {
        setStatus("Para retomar a conversão, volte à sessão original e atualize a página.", "error");
        return;
      }
      if (previous && reload && (!previous.owner_binding || previous.owner_binding === owner.binding) &&
          (!pending || pending.retry && pending.binding === owner.binding)) {
        const id = previous.processing_id || previous.analysis_id;
        if (id && await session.confirmPreview(id, journeyHeaders()) && version === state.selectionVersion) {
          await confirmRestoredOwner();
          if (version !== state.selectionVersion) return;
          if (previous.trace && !pending) trace = previous.trace;
          restoreViewFromState(previous);
        } else if (version === state.selectionVersion) {
          setStatus("Não foi possível confirmar o acesso ao resultado. Volte à sessão usada para converter e atualize a página.", "error");
        }
      } else if (previous && !pending) {
        clearViewState();
      }
      if (didForceLogout && !requireAuthAccess) setStatus("Sessão encerrada. Você está no modo gratuito.", "success");
    } catch (error) {
      if (version === state.selectionVersion) {
        setStatus(sessionMessage(error) + supportCode(), "error");
        statusMsg.focus();
      }
    }
  }

  async function confirmRestoredOwner() {
    const version = state.selectionVersion;
    const current = await probeOwner();
    if (version !== state.selectionVersion) throw buildApiError(409, null);
    if (!current) throw buildApiError(401, { code: "identity_missing" });
    if (current.binding !== owner?.binding) {
      shieldResults(true);
      throw buildApiError(403, { code: "identity_changed" });
    }
  }

  function shieldResults(hidden, resume = true) {
    for (const element of [reviewSection, downloadSection, batchResultsPanel, rowEditor, feedbackPanel, dropzoneLoaded]) {
      if (!element) continue;
      element.style.visibility = hidden ? "hidden" : "";
      element.inert = hidden;
    }
    if (hidden && rowEditor.open) {
      rowEditor.close();
      document.body.classList.remove("has-transaction-editor");
    } else if (!hidden && resume && state.editingRowId) {
      syncRowEditor();
    }
  }

  async function checkVisibleOwner() {
    if (!owner || !(state.analysisSnapshot || state.batchResults.length || state.pendingBatch || state.isLoading)) return;
    const version = state.selectionVersion;
    const check = ++ownerCheck;
    shieldResults(true);
    try {
      await confirmRestoredOwner();
      if (check === ownerCheck && version === state.selectionVersion) shieldResults(false);
    } catch (error) {
      if (check !== ownerCheck || version !== state.selectionVersion) return;
      if (![401, 403].includes(error?.status)) {
        setStatus("Não foi possível confirmar a sessão. Atualize a página para retomar a revisão.", "error");
        return;
      }
      const previous = loadViewState();
      const pending = state.pendingBatch;
      resetConversionSession({ silent: true });
      if (previous) saveViewState(previous);
      if (pending) writeTab(pendingKey, pending);
      clearUserSession();
      syncHeroAuthLinks();
      setStatus(sessionMessage(error) + " Volte à sessão original antes de atualizar a página.", "error");
    }
  }

  let ownerCheck = 0;
  window.addEventListener("pagehide", () => {
    if (state.analysisSnapshot || state.batchResults.length) shieldResults(true);
  });
  window.addEventListener("pageshow", event => { if (event.persisted) void checkVisibleOwner(); });
  window.addEventListener("focus", () => void checkVisibleOwner());
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") void checkVisibleOwner();
  });
  sessionReady = initializePage();
})();




