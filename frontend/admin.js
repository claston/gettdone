(function () {
  const ORDER_PAGE_SIZE = 10;
  const USER_PAGE_SIZE = 20;
  const MARKETING_PAGE_SIZE = 50;
  const ACTIVE_USERS_PAGE_SIZE = 50;

  const loginCard = document.getElementById("admin-login-card");
  const navigationNode = document.getElementById("admin-navigation");
  const loginForm = document.getElementById("admin-login-form");
  const loginBtn = document.getElementById("admin-login-btn");
  const loginStatusNode = document.getElementById("admin-login-status");
  const logoutBtn = document.getElementById("admin-logout-btn");

  const dashboardPeriodNode = document.getElementById("dashboard-period");
  const dashboardIdentityTypeNode = document.getElementById("dashboard-identity-type");
  const dashboardRefreshBtn = document.getElementById("dashboard-refresh-btn");
  const dashboardStatusNode = document.getElementById("dashboard-status");
  const dashboardDetailsBtn = document.getElementById("dashboard-details-btn");
  const dashboardDetailsNode = document.getElementById("dashboard-details-content");
  const dashboardDetailsStatusNode = document.getElementById("dashboard-details-status");
  let dashboardGeneration = 0;
  let dashboardDetailsGeneration = 0;
  let dashboardOverviewReady = false;
  let dashboardDetailsLoaded = false;
  const dashboardSummaryNode = document.getElementById("dashboard-summary");
  const dashboardCourseNode = document.getElementById("dashboard-course-funnel");
  const dashboardCourseSource = document.getElementById("dashboard-course-source");
  const dashboardCourseId = document.getElementById("dashboard-course-id");
  const dashboardCourseVisitorsBtn = document.getElementById("dashboard-course-visitors-btn");
  let courseFunnel = [];
  const dashboardFeedbackNode = document.getElementById("dashboard-conversion-feedback");
  const dashboardDailyChartNode = document.getElementById("dashboard-daily-chart");
  const dashboardIdentitiesNode = document.getElementById("dashboard-identities");
  const dashboardTopErrorsNode = document.getElementById("dashboard-top-errors");
  const dashboardTopQualityIssuesNode = document.getElementById("dashboard-top-quality-issues");
  const dashboardCanonicalCaptureNode = document.getElementById("dashboard-canonical-capture");
  const dashboardCheckoutFunnelNode = document.getElementById("dashboard-checkout-funnel");
  const dashboardCommercialInterestNode = document.getElementById("dashboard-commercial-interest");
  const dashboardProductsNode = document.getElementById("dashboard-products-summary");
  const dashboardProductsBreakdownNode = document.getElementById("dashboard-products-breakdown");
  const dashboardHeavyUsersNode = document.getElementById("dashboard-heavy-users");
  const dashboardReturningHeavyUsersNode = document.getElementById("dashboard-returning-heavy-users");
  const dashboardOcrHeavyUsersNode = document.getElementById("dashboard-ocr-heavy-users");
  const dashboardDocumentTypesNode = document.getElementById("dashboard-document-types");
  const dashboardStatementPeriodsNode = document.getElementById("dashboard-statement-periods");
  const dashboardPdfDocumentsNode = document.getElementById("dashboard-pdf-documents");
  const dashboardLayoutsNode = document.getElementById("dashboard-layouts");
  const dashboardRecentAttentionNode = document.getElementById("dashboard-recent-attention");
  const dashboardAttentionExportBtn = document.getElementById("dashboard-attention-export-btn");
  const adminSectionButtons = document.querySelectorAll("[data-admin-section]");
  const adminPanelNodes = document.querySelectorAll("[data-admin-panel]");

  const refreshBtn = document.getElementById("orders-refresh-btn");
  const filterNode = document.getElementById("orders-filter");
  const queryNode = document.getElementById("orders-query");
  const prevBtn = document.getElementById("orders-prev-btn");
  const nextBtn = document.getElementById("orders-next-btn");
  const pageLabelNode = document.getElementById("orders-page-label");
  const statusNode = document.getElementById("admin-status");
  const ordersListNode = document.getElementById("orders-list");
  const emptyNode = document.getElementById("orders-empty");

  const usersRefreshBtn = document.getElementById("users-refresh-btn");
  const usersQueryNode = document.getElementById("users-query");
  const usersFilterNode = document.getElementById("users-filter");
  const usersStatusNode = document.getElementById("users-status");
  const usersListNode = document.getElementById("users-list");

  const marketingRefreshBtn = document.getElementById("marketing-refresh-btn");
  const marketingQueryNode = document.getElementById("marketing-query");
  const marketingStatusNode = document.getElementById("marketing-status");
  const marketingTotalNode = document.getElementById("marketing-total");
  const marketingEmptyNode = document.getElementById("marketing-empty");
  const marketingContactsListNode = document.getElementById("marketing-contacts-list");
  const marketingPrevBtn = document.getElementById("marketing-prev-btn");
  const marketingNextBtn = document.getElementById("marketing-next-btn");
  const marketingPageLabelNode = document.getElementById("marketing-page-label");
  const marketingSendTestBtn = document.getElementById("marketing-send-test-btn");
  const marketingTestTemplateNode = document.getElementById("marketing-test-template");
  const marketingSendStatusNode = document.getElementById("marketing-send-status");
  const campaignRefreshBtn = document.getElementById("marketing-campaign-refresh");
  const campaignPrepareBtn = document.getElementById("marketing-campaign-prepare");
  const campaignSendBtn = document.getElementById("marketing-campaign-send");
  const campaignPauseBtn = document.getElementById("marketing-campaign-pause");
  const campaignStatusNode = document.getElementById("marketing-campaign-status");
  const campaignSelectNode = document.getElementById("marketing-campaign-select");
  let campaignSummary = null;
  let campaignLoading = false;
  let campaignSending = false;
  let campaignPaused = false;
  const activeUsersPeriodNode = document.getElementById("active-users-period");
  const activeUsersIdentityTypeNode = document.getElementById("active-users-identity-type");
  const activeUsersProspectOnlyNode = document.getElementById("active-users-prospect-only");
  const activeUsersCourseInterestNode = document.getElementById("active-users-course-interest");
  const activeUsersCourseIdNode = document.getElementById("active-users-course-id");
  let activeUsersGeneration = 0;
  const activeUsersRefreshBtn = document.getElementById("active-users-refresh-btn");
  const activeUsersSummaryNode = document.getElementById("active-users-summary");
  const activeUsersStatusNode = document.getElementById("active-users-status");
  const activeUsersEmptyNode = document.getElementById("active-users-empty");
  const activeUsersListNode = document.getElementById("active-users-list");
  const activeUsersPrevBtn = document.getElementById("active-users-prev-btn");
  const activeUsersNextBtn = document.getElementById("active-users-next-btn");
  const activeUsersPageLabelNode = document.getElementById("active-users-page-label");

  let ordersOffset = 0;
  let ordersTotal = 0;
  let usersOffset = 0;
  let marketingOffset = 0;
  let marketingTotal = 0;
  let marketingTestRequestId = null;
  let marketingTestTemplateId = null;
  let activeUsersOffset = 0;
  let activeUsersTotal = 0;
  let activeAdminSection = "dashboard";
  let isAdminAuthenticated = false;
  let adminRefreshPromise = null;

  function resolveApiBase() {
    const host = window.location.hostname;
    const port = window.location.port;
    const isLocalHost = host === "localhost" || host === "127.0.0.1";
    const isDevFrontend = isLocalHost && port !== "8000";
    if (isDevFrontend) return `http://${host}:8000`;
    if (window.location.origin && window.location.origin !== "null") return window.location.origin;
    return "http://127.0.0.1:8000";
  }

  function setStatus(message, kind) {
    const text = String(message || "");
    const nodes = [statusNode, loginStatusNode];
    nodes.forEach(function (node) {
      if (!node) return;
      node.textContent = text;
      node.className = "status";
      if (kind) node.classList.add(kind);
    });
  }

  function setUsersStatus(message, kind) {
    if (!usersStatusNode) return;
    usersStatusNode.textContent = String(message || "");
    usersStatusNode.className = "status";
    if (kind) usersStatusNode.classList.add(kind);
  }

  function setMarketingStatus(message, kind) {
    if (!marketingStatusNode) return;
    marketingStatusNode.textContent = String(message || "");
    marketingStatusNode.className = "status";
    if (kind) marketingStatusNode.classList.add(kind);
  }

  function setActiveUsersStatus(message, kind) {
    if (!activeUsersStatusNode) return;
    activeUsersStatusNode.textContent = String(message || "");
    activeUsersStatusNode.className = "status";
    if (kind) activeUsersStatusNode.classList.add(kind);
  }

  function setDashboardStatus(message, kind) {
    if (!dashboardStatusNode) return;
    dashboardStatusNode.textContent = String(message || "");
    dashboardStatusNode.className = "status";
    if (kind) dashboardStatusNode.classList.add(kind);
  }

  function setActiveAdminSection(section) {
    const normalizedSection = ["dashboard", "orders", "users", "active-users", "marketing"].includes(section) ? section : "dashboard";
    activeAdminSection = normalizedSection;
    adminSectionButtons.forEach(function (button) {
      const isActive = String(button.dataset.adminSection || "") === normalizedSection;
      button.classList.toggle("active", isActive);
      button.setAttribute("aria-selected", isActive ? "true" : "false");
    });
    adminPanelNodes.forEach(function (panel) {
      const isActive = String(panel.dataset.adminPanel || "") === normalizedSection;
      panel.classList.toggle("hidden", !isAdminAuthenticated || !isActive);
    });
  }

  function setAuthenticatedView(isAuthenticated) {
    window.OfxIndividualAdmin?.session(isAuthenticated ? apiRequest : null);
    isAdminAuthenticated = isAuthenticated;
    if (!isAuthenticated) {
      activeUsersGeneration++;
      dashboardGeneration++;
      document.getElementById("dashboard-acquisition")?.replaceChildren();
      dashboardOverviewReady = false;
      resetDashboardDetails();
    }
    if (loginCard) loginCard.classList.toggle("hidden", isAuthenticated);
    if (navigationNode) navigationNode.classList.toggle("hidden", !isAuthenticated);
    setActiveAdminSection(activeAdminSection);
  }

  function mapStatusLabel(status) {
    const normalized = String(status || "").trim().toUpperCase();
    if (normalized === "REQUESTED" || normalized === "PENDING") return "Solicitado";
    if (normalized === "AWAITING_PAYMENT") return "Aguardando pagamento";
    if (normalized === "RELEASED_FOR_USE") return "Liberado para uso";
    if (normalized === "LOST") return "Venda perdida";
    return normalized || "-";
  }

  function mapNextStepLabel(nextStep) {
    const normalized = String(nextStep || "").trim().toUpperCase();
    if (normalized === "SEND_PAYMENT_LINK") return "Enviar link de pagamento";
    if (normalized === "WAIT_FOR_PAYMENT") return "Aguardar pagamento";
    if (normalized === "READY_TO_USE") return "Plano liberado";
    if (normalized === "ORDER_CLOSED") return "Pedido encerrado";
    return "Revisar pedido";
  }

  function formatDateTime(value) {
    const raw = String(value || "").trim();
    if (!raw) return "-";
    const parsed = new Date(raw);
    if (Number.isNaN(parsed.getTime())) return raw;
    return parsed.toLocaleString("pt-BR", { timeZone: "America/Sao_Paulo" });
  }

  function formatPriceBRL(priceCents) {
    const amount = Number(priceCents || 0) / 100;
    return amount.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
  }

  function formatInteger(value) {
    return Math.max(0, Number(value || 0)).toLocaleString("pt-BR", { maximumFractionDigits: 0 });
  }

  function formatPercent(value) {
    return `${Number(value || 0).toLocaleString("pt-BR", { maximumFractionDigits: 1 })}%`;
  }

  function formatCountLabel(value, singular, plural) {
    const count = Math.max(0, Number(value || 0));
    return `${formatInteger(count)} ${count === 1 ? singular : plural}`;
  }

  function formatDuration(durationMs) {
    const value = Math.max(0, Number(durationMs || 0));
    if (!value) return "-";
    if (value < 1000) return `${formatInteger(value)} ms`;
    return `${(value / 1000).toLocaleString("pt-BR", { maximumFractionDigits: 1 })} s`;
  }

  function formatShortDate(value) {
    const parsed = new Date(`${String(value || "")}T12:00:00`);
    if (Number.isNaN(parsed.getTime())) return String(value || "-");
    return parsed.toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit" });
  }

  function badgeClass(status) {
    const normalized = String(status || "").trim().toUpperCase();
    if (normalized === "AWAITING_PAYMENT") return "badge awaiting";
    if (normalized === "RELEASED_FOR_USE") return "badge released";
    return "badge";
  }

  function createTextElement(tagName, className, text) {
    const node = document.createElement(tagName);
    if (className) node.className = className;
    node.textContent = String(text ?? "");
    return node;
  }

  function appendLabeledParagraph(parent, label, value) {
    const paragraph = document.createElement("p");
    paragraph.appendChild(createTextElement("strong", "", `${label}:`));
    paragraph.appendChild(document.createTextNode(` ${String(value ?? "-")}`));
    parent.appendChild(paragraph);
  }

  function createActionButton(action, idKey, idValue, label, options) {
    const settings = options || {};
    const button = createTextElement("button", settings.className || "", label);
    button.dataset.action = action;
    button.dataset[idKey] = String(idValue || "");
    button.disabled = !!settings.disabled;
    return button;
  }

  function setHistoryMessage(historyNode, message) {
    historyNode.replaceChildren(createTextElement("p", "", message));
  }

  function appendHistoryLine(historyNode, emphasizedText, detailText) {
    const paragraph = document.createElement("p");
    paragraph.appendChild(createTextElement("strong", "", emphasizedText));
    paragraph.appendChild(document.createTextNode(` ${String(detailText || "")}`));
    historyNode.appendChild(paragraph);
  }

  function appendMetricCard(parent, label, value, detail, tone) {
    const card = document.createElement("article");
    card.className = `metric-card${tone ? ` ${tone}` : ""}`;
    card.appendChild(createTextElement("p", "metric-label", label));
    card.appendChild(createTextElement("strong", "metric-value", value));
    card.appendChild(createTextElement("p", "metric-detail", detail));
    parent.appendChild(card);
  }

  function renderDashboardSummary(summary) {
    if (!dashboardSummaryNode) return;
    dashboardSummaryNode.replaceChildren();
    const total = Number(summary.conversions_total || 0);
    const successCount = Number(summary.technical_success_count || 0);
    const cleanCount = Number(summary.clean_high_confidence_count || summary.clean_conversion_count || 0);
    const reviewCount = Number(summary.review_count ?? Math.max(0, successCount - cleanCount));
    appendMetricCard(dashboardSummaryNode, "Conversões", formatInteger(total), "tentativas no período", "");
    appendMetricCard(
      dashboardSummaryNode,
      "Pessoas na área de clientes",
      formatInteger(summary.client_area_people_count || 0),
      "cadastrados únicos que entraram no período; coleta a partir da implantação",
      "",
    );
    appendMetricCard(
      dashboardSummaryNode,
      "Páginas processadas",
      formatInteger(summary.pages_total),
      "em todas as tentativas",
      "",
    );
    appendMetricCard(
      dashboardSummaryNode,
      "PDF (texto)",
      formatCountLabel(summary.pdf_conversions_count, "conversão", "conversões"),
      formatCountLabel(summary.pdf_pages_count, "página sem OCR", "páginas sem OCR"),
      "",
    );
    appendMetricCard(
      dashboardSummaryNode,
      "OCR",
      formatCountLabel(summary.ocr_conversions_count, "conversão", "conversões"),
      formatCountLabel(summary.ocr_pages_count, "página com OCR", "páginas com OCR"),
      "",
    );
    appendMetricCard(
      dashboardSummaryNode,
      "Sucesso técnico",
      formatPercent(summary.technical_success_rate),
      formatCountLabel(successCount, "concluída", "concluídas"),
      "clean",
    );
    appendMetricCard(
      dashboardSummaryNode,
      "Limpa com score ≥ 95%",
      formatPercent(summary.clean_high_confidence_rate),
      formatCountLabel(cleanCount, "conversão", "conversões"),
      "clean",
    );
    appendMetricCard(
      dashboardSummaryNode,
      "Revisar",
      formatInteger(reviewCount),
      "concluídas com sinal de atenção",
      "review",
    );
    appendMetricCard(
      dashboardSummaryNode,
      "Falhas ou recusas",
      formatInteger(summary.failure_count),
      "tentativas não concluídas",
      Number(summary.failure_count || 0) > 0 ? "failure" : "",
    );
    appendMetricCard(
      dashboardSummaryNode,
      "Não conversões",
      formatInteger(summary.non_conversion_count),
      "bloqueadas por quota ou limite do arquivo",
      "",
    );
    appendMetricCard(
      dashboardSummaryNode,
      "Pessoas ativas",
      formatInteger(summary.active_people_count),
      "pessoas que converteram",
      "",
    );
    appendMetricCard(
      dashboardSummaryNode,
      "Voltaram a converter",
      formatInteger(summary.returning_people_count),
      "atividade em um dia posterior",
      "",
    );
    appendMetricCard(
      dashboardSummaryNode,
      "Tempo mediano",
      formatDuration(summary.median_duration_ms),
      "metade concluiu até esse tempo",
      "",
    );
  }

  function renderDashboardChart(items) {
    if (!dashboardDailyChartNode) return;
    dashboardDailyChartNode.replaceChildren();
    const dailyItems = Array.isArray(items) ? items : [];
    const total = dailyItems.reduce(function (sum, item) {
      return sum + Number(item.conversions || 0);
    }, 0);
    if (!dailyItems.length || total === 0) {
      dashboardDailyChartNode.appendChild(
        createTextElement("p", "empty dashboard-empty", "Ainda não há conversões neste período."),
      );
      return;
    }

    const maxDaily = Math.max(
      1,
      ...dailyItems.map(function (item) {
        return Number(item.conversions || 0);
      }),
    );
    const bars = document.createElement("div");
    bars.className = "chart-bars";
    dailyItems.forEach(function (item) {
      const conversions = Number(item.conversions || 0);
      const clean = Number(item.clean || 0);
      const review = Number(item.review || 0);
      const failures = Number(item.failures || 0);
      const day = document.createElement("div");
      day.className = "chart-day";
      day.setAttribute(
        "aria-label",
        `${formatShortDate(item.date)}: ${formatInteger(conversions)} conversões, ${formatInteger(clean)} limpas com score mínimo, ${formatInteger(review)} para revisar e ${formatInteger(failures)} falhas ou recusas.`,
      );
      day.appendChild(createTextElement("span", "chart-total", formatInteger(conversions)));

      const stack = document.createElement("div");
      stack.className = "chart-stack";
      [
        ["clean", clean],
        ["review", review],
        ["failure", failures],
      ].forEach(function (entry) {
        const segment = document.createElement("span");
        segment.className = `chart-segment ${entry[0]}`;
        segment.style.height = `${(Number(entry[1]) / maxDaily) * 140}px`;
        stack.appendChild(segment);
      });
      day.appendChild(stack);
      day.appendChild(createTextElement("span", "chart-day-label", formatShortDate(item.date)));
      bars.appendChild(day);
    });
    dashboardDailyChartNode.appendChild(bars);
    dashboardDailyChartNode.scrollLeft = dashboardDailyChartNode.scrollWidth;
  }

  function appendIdentityRow(parent, label, conversions, people) {
    const row = document.createElement("div");
    row.className = "identity-row";
    const text = document.createElement("div");
    text.appendChild(createTextElement("p", "", label));
    text.appendChild(createTextElement("p", "muted compact", formatCountLabel(people, "pessoa", "pessoas")));
    row.appendChild(text);
    row.appendChild(createTextElement("strong", "", formatCountLabel(conversions, "conversão", "conversões")));
    parent.appendChild(row);
  }

  function renderDashboardIdentities(identities) {
    if (!dashboardIdentitiesNode) return;
    dashboardIdentitiesNode.replaceChildren();
    appendIdentityRow(
      dashboardIdentitiesNode,
      "Pessoas cadastradas",
      identities.registered_conversions,
      identities.registered_people,
    );
    appendIdentityRow(
      dashboardIdentitiesNode,
      "Pessoas anônimas",
      identities.anonymous_conversions,
      identities.anonymous_people,
    );
  }

  function renderDashboardErrors(items) {
    if (!dashboardTopErrorsNode) return;
    dashboardTopErrorsNode.replaceChildren();
    const errors = Array.isArray(items) ? items : [];
    if (!errors.length) {
      dashboardTopErrorsNode.appendChild(
        createTextElement("p", "empty dashboard-empty", "Nenhuma recusa ou falha registrada neste período."),
      );
      return;
    }
    errors.forEach(function (item) {
      const row = document.createElement("div");
      row.className = "compact-list-item";
      const text = document.createElement("div");
      const errorCode = item.error_code === "unsupported_document_type" ? "Recusa por tipo de documento"
        : String(item.error_code || "unknown") === "unknown" ? "Código não informado" : item.error_code;
      const errorStage = String(item.error_stage || "unknown") === "unknown" ? "etapa não informada" : item.error_stage;
      text.appendChild(createTextElement("p", "", errorCode));
      text.appendChild(createTextElement("p", "muted compact", errorStage));
      row.appendChild(text);
      row.appendChild(createTextElement("strong", "", formatInteger(item.count)));
      dashboardTopErrorsNode.appendChild(row);
    });
  }

  function renderDashboardQualityIssues(items) {
    if (!dashboardTopQualityIssuesNode) return;
    dashboardTopQualityIssuesNode.replaceChildren();
    const issues = Array.isArray(items) ? items : [];
    if (!issues.length) {
      dashboardTopQualityIssuesNode.appendChild(
        createTextElement("p", "empty dashboard-empty", "Nenhuma inconsistência registrada neste período."),
      );
      return;
    }
    issues.forEach(function (item) {
      const row = document.createElement("div");
      row.className = "compact-list-item";
      const text = document.createElement("div");
      text.appendChild(createTextElement("p", "", item.issue_code || "não informada"));
      text.appendChild(createTextElement("p", "muted compact", item.severity === "error" ? "Erro" : "Alerta"));
      row.appendChild(text);
      row.appendChild(createTextElement("strong", "", formatInteger(item.count)));
      dashboardTopQualityIssuesNode.appendChild(row);
    });
  }

  function canonicalCaptureLabel(status) {
    const labels = {
      stored: "Gravados no S3",
      upload_failed: "Falha de escrita no S3",
      generation_failed: "Falha na geração canônica",
      boundary_failed: "Falha inesperada da captura",
      skipped_privacy: "Recusados pela validação de privacidade",
      skipped_unsupported: "PDF sem suporte para captura",
      not_eligible: "Não elegíveis",
      not_attempted: "Captura não tentada",
      disabled: "Recurso desativado",
      not_recorded: "Sem telemetria de captura",
    };
    return labels[String(status || "")] || String(status || "Status desconhecido");
  }

  function canonicalCaptureDescription(status, reason) {
    const label = canonicalCaptureLabel(status);
    const safeReason = String(reason || "").trim();
    return safeReason ? `${label} (${safeReason})` : label;
  }

  function renderDashboardCanonicalCapture(summary) {
    if (!dashboardCanonicalCaptureNode) return;
    dashboardCanonicalCaptureNode.replaceChildren();
    const items = Array.isArray(summary.by_status) ? summary.by_status : [];
    if (!items.length) {
      dashboardCanonicalCaptureNode.appendChild(
        createTextElement("p", "empty dashboard-empty", "Nenhuma captura registrada neste período."),
      );
      return;
    }

    const overview = createTextElement(
      "p",
      "muted compact",
      `${formatInteger(summary.stored_count)} de ${formatInteger(summary.candidate_count)} candidatos gravados.`,
    );
    dashboardCanonicalCaptureNode.appendChild(overview);
    items.forEach(function (item) {
      const row = document.createElement("div");
      row.className = "compact-list-item";
      row.appendChild(createTextElement("p", "", canonicalCaptureLabel(item.status)));
      row.appendChild(createTextElement("strong", "", formatInteger(item.count)));
      dashboardCanonicalCaptureNode.appendChild(row);
    });
    const reasons = Array.isArray(summary.by_reason) ? summary.by_reason : [];
    if (reasons.length) {
      dashboardCanonicalCaptureNode.appendChild(createTextElement("p", "muted compact", "Motivos observados"));
      reasons.forEach(function (item) {
        const row = document.createElement("div");
        row.className = "compact-list-item";
        row.appendChild(createTextElement("p", "", canonicalCaptureDescription(item.status, item.reason)));
        row.appendChild(createTextElement("strong", "", formatInteger(item.count)));
        dashboardCanonicalCaptureNode.appendChild(row);
      });
    }
  }

  function documentTypeLabel(documentType) {
    const labels = {
      bank_statement: "Extrato bancário",
      bank_collection_return: "Retorno de cobrança CNAB",
      fiscal_invoice: "Nota fiscal",
      billing_report: "Relatório de faturamento",
      bank_receipt: "Comprovante bancário",
      credit_card_statement: "Fatura de cartão",
      prepaid_card_statement: "Extrato de cartão pré-pago",
      notary_receipt: "Recibo de cartório",
      investment_summary: "Resumo de investimentos",
      investment_statement: "Extrato de investimentos",
      fiscal_summary: "Resumo fiscal",
      receivables_report: "Relatório de recebíveis",
      multiple_bank_statements: "Múltiplos extratos bancários",
      financial_spreadsheet: "Planilha financeira",
      other: "Outro documento",
      unknown: "Desconhecido",
      unclassified: "Não classificado",
    };
    return labels[String(documentType || "")] || String(documentType || "Não classificado");
  }

  function documentProcessingDecisionLabel(decision) {
    const labels = {
      accepted: "Aceito",
      rejected: "Recusado",
      failed: "Falha",
      processing: "Em processamento",
    };
    return labels[String(decision || "")] || String(decision || "-");
  }

  function formatStatementPeriod(period) {
    if (!period || !period.start_date || !period.end_date) return "Não identificado";
    const dateLabel = function (value) { return String(value).split("-").reverse().join("/"); };
    const basis = period.basis === "movement_dates" ? "datas dos lançamentos" : "período do documento";
    return `${dateLabel(period.start_date)} a ${dateLabel(period.end_date)} (${basis})`;
  }

  function renderDashboardPdfDocuments(summary) {
    if (!dashboardPdfDocumentsNode) return;
    const container = dashboardPdfDocumentsNode;
    container.replaceChildren();
    if (!Number(summary.attempts || 0)) {
      container.appendChild(createTextElement("p", "empty dashboard-empty", "Nenhuma tentativa de PDF concluída no período."));
      return;
    }
    const cards = createTextElement("div", "dashboard-summary", "");
    appendMetricCard(cards, "PDFs únicos", formatInteger(summary.unique_documents), `${formatInteger(summary.attempts)} tentativas de PDF`, "");
    appendMetricCard(cards, "PDFs únicos com falha", formatInteger(summary.unique_failed_documents), `${formatInteger(summary.failure_attempts)} tentativas com falha ou recusa`, "failure");
    appendMetricCard(cards, "PDFs únicos em revisão", formatInteger(summary.unique_review_documents), `${formatInteger(summary.review_attempts)} concluídas com atenção`, "review");
    appendMetricCard(cards, "Tentativas sem hash", formatInteger(summary.unidentified_attempts), "fora da contagem de PDFs únicos", "");
    container.appendChild(cards);
    container.appendChild(createTextElement("p", "muted compact",
      "Um PDF pode ter falhado e ido para revisão em tentativas diferentes. Os grupos podem se sobrepor. Datas de envio no horário de São Paulo.",
    ));
    function table(labels, rows) {
      const wrap = createTextElement("div", "dashboard-table-wrap", "");
      const element = document.createElement("table");
      element.className = "dashboard-table";
      const head = document.createElement("thead");
      const header = document.createElement("tr");
      labels.forEach(function (label) { appendTableCell(header, label, "th"); });
      head.appendChild(header);
      element.appendChild(head);
      const body = document.createElement("tbody");
      rows.forEach(function (values) {
        const row = document.createElement("tr");
        values.forEach(function (value) { appendTableCell(row, String(value)); });
        body.appendChild(row);
      });
      element.appendChild(body);
      wrap.appendChild(element);
      return wrap;
    }
    container.appendChild(createTextElement("h4", "", "Mês do documento"));
    container.appendChild(createTextElement("p", "muted compact",
      "O mês vem do período identificado no PDF ou, como estimativa, das datas dos lançamentos. Intervalos com vários meses ficam juntos, sem multiplicar as conversões. Dados ausentes ficam como Não identificado.",
    ));
    const countLabels = ["Tentativas", "Concluídas", "PDFs únicos", "Falhas", "PDFs únicos com falha", "Revisões", "PDFs únicos em revisão", "Sem hash"];
    const counts = function (item) { return [item.attempts, item.success_attempts, item.unique_documents, item.failure_attempts,
      item.unique_failed_documents, item.review_attempts, item.unique_review_documents, item.unidentified_attempts].map(formatInteger); };
    container.appendChild(table(["Mês/intervalo"].concat(countLabels), (summary.by_period || []).map(function (item) {
      return [item.label].concat(counts(item));
    })));
    const daily = document.createElement("details");
    daily.appendChild(createTextElement("summary", "", "Ver PDFs únicos por dia do envio"));
    daily.appendChild(table(["Dia do envio"].concat(countLabels), (summary.by_day || []).map(function (item) {
      return [String(item.date).split("-").reverse().join("/")].concat(counts(item));
    })));
    container.appendChild(daily);
    container.appendChild(createTextElement("h4", "", "Quais PDFs falharam ou foram para revisão"));
    const documents = Array.isArray(summary.attention) ? summary.attention : [];
    if (!documents.length) {
      container.appendChild(createTextElement("p", "muted compact", "Nenhum PDF com hash disponível teve falha ou revisão neste recorte. Tentativas sem hash continuam na lista Precisa de atenção."));
      return;
    }
    container.appendChild(createTextElement("p", "muted compact",
      `Exibindo ${formatInteger(documents.length)} de ${formatInteger(summary.attention_total)} PDFs únicos com atenção, do mais recente para o mais antigo. O CSV abaixo lista as tentativas dos últimos 7 dias.`,
    ));
    container.appendChild(table(["Referência do PDF", "Modelo", "Período do documento", "Tentativas", "Falhas", "Primeira falha", "Última falha", "Revisões", "Primeira revisão", "Última revisão", "Último erro"], documents.map(function (item) {
      return [item.document_reference, item.model,
        item.period_conflict ? "Períodos conflitantes entre tentativas" : formatStatementPeriod(item.statement_period),
        formatInteger(item.attempts), formatInteger(item.failure_attempts), formatDateTime(item.first_failure_at),
        formatDateTime(item.last_failure_at), formatInteger(item.review_attempts), formatDateTime(item.first_review_at),
        formatDateTime(item.last_review_at), item.last_error_code || "—"];
    })));
  }

  function renderDashboardStatementPeriods(summary) {
    if (!dashboardStatementPeriodsNode) return;
    dashboardStatementPeriodsNode.replaceChildren();
    const total = Number(summary.total_count || 0);
    if (!total) {
      dashboardStatementPeriodsNode.appendChild(createTextElement(
        "p", "empty dashboard-empty", "Nenhum documento classificado como extrato bancário no período.",
      ));
      return;
    }
    dashboardStatementPeriodsNode.appendChild(createTextElement("p", "muted compact",
      `${formatInteger(summary.identified_count)} de ${formatInteger(total)} tentativas com período disponível (${formatPercent(summary.coverage_rate)}). ` +
      `${formatInteger(summary.document_metadata_count)} com período do documento; ${formatInteger(summary.movement_dates_count)} pelas datas dos lançamentos.`,
    ));
    dashboardStatementPeriodsNode.appendChild(createTextElement("p", "muted compact",
      "As datas dos lançamentos são uma estimativa e podem não cobrir o extrato completo. Informações indisponíveis ficam como Não identificado.",
    ));
    if (Number(summary.excluded_count || 0)) {
      dashboardStatementPeriodsNode.appendChild(createTextElement("p", "muted compact",
        `${formatInteger(summary.excluded_count)} conversões de outros tipos ou sem classificação de extrato ficam fora desta tabela.`,
      ));
    }
    function periodTable(items, exact) {
      const table = document.createElement("table");
      table.className = "dashboard-table";
      const head = document.createElement("thead");
      const header = document.createElement("tr");
      const labels = exact
        ? ["Mês/intervalo encontrado", "Tentativas", "% do total", "Período do documento", "Datas dos lançamentos"]
        : ["Em relação ao mês do envio", "Tentativas", "% do total"];
      labels.forEach(function (label) { appendTableCell(header, label, "th"); });
      head.appendChild(header);
      table.appendChild(head);
      const body = document.createElement("tbody");
      (Array.isArray(items) ? items : []).forEach(function (item) {
        const row = document.createElement("tr");
        appendTableCell(row, String(item.label || "Não identificado"));
        appendTableCell(row, formatInteger(item.attempts));
        appendTableCell(row, formatPercent(item.percentage));
        if (exact) {
          appendTableCell(row, formatInteger(item.document_metadata_count));
          appendTableCell(row, formatInteger(item.movement_dates_count));
        }
        body.appendChild(row);
      });
      table.appendChild(body);
      return table;
    }
    dashboardStatementPeriodsNode.appendChild(periodTable(summary.age_buckets, false));
    const details = document.createElement("details");
    details.appendChild(createTextElement("summary", "", "Ver mês/ano e intervalos encontrados"));
    details.appendChild(periodTable(summary.by_period, true));
    dashboardStatementPeriodsNode.appendChild(details);
  }

  function renderDashboardDocumentTypes(summary) {
    if (!dashboardDocumentTypesNode) return;
    dashboardDocumentTypesNode.replaceChildren();
    const overview = createTextElement(
      "p",
      "muted compact",
      `${formatInteger(summary.classified_count)} classificados · ${formatInteger(summary.unknown_count)} desconhecidos (${formatPercent(summary.unknown_rate)}) · ${formatInteger(summary.unclassified_count)} legados sem classificação`,
    );
    dashboardDocumentTypesNode.appendChild(overview);

    const items = Array.isArray(summary.by_type) ? summary.by_type : [];
    if (!items.length) {
      dashboardDocumentTypesNode.appendChild(
        createTextElement("p", "empty dashboard-empty", "Nenhum documento no período."),
      );
      return;
    }
    const table = document.createElement("table");
    table.className = "dashboard-table";
    const head = document.createElement("thead");
    const headRow = document.createElement("tr");
    ["Tipo", "Tentativas", "Aceitos", "Recusados", "Falhas", "Em processamento", "Confiança média"].forEach(function (label) {
      appendTableCell(headRow, label, "th");
    });
    head.appendChild(headRow);
    table.appendChild(head);
    const body = document.createElement("tbody");
    items.forEach(function (item) {
      const row = document.createElement("tr");
      appendTableCell(row, documentTypeLabel(item.document_type));
      appendTableCell(row, formatInteger(item.attempts));
      appendTableCell(row, formatInteger(item.accepted));
      appendTableCell(row, formatInteger(item.rejected));
      appendTableCell(row, formatInteger(item.failed));
      appendTableCell(row, formatInteger(item.processing));
      appendTableCell(row, item.average_confidence == null ? "-" : formatPercent(Number(item.average_confidence) * 100));
      body.appendChild(row);
    });
    table.appendChild(body);
    dashboardDocumentTypesNode.appendChild(table);

    const attentionItems = Array.isArray(summary.recent_attention) ? summary.recent_attention : [];
    if (attentionItems.length) {
      dashboardDocumentTypesNode.appendChild(
        createTextElement("p", "muted compact", "Classificações desconhecidas, ausentes ou com baixa confiança"),
      );
      const attentionTable = document.createElement("table");
      attentionTable.className = "dashboard-table";
      const attentionHead = document.createElement("thead");
      const attentionHeadRow = document.createElement("tr");
      ["Data", "Tipo", "Confiança", "Decisão", "Identificador"].forEach(function (label) {
        appendTableCell(attentionHeadRow, label, "th");
      });
      attentionHead.appendChild(attentionHeadRow);
      attentionTable.appendChild(attentionHead);
      const attentionBody = document.createElement("tbody");
      attentionItems.forEach(function (item) {
        const row = document.createElement("tr");
        appendTableCell(row, formatDateTime(item.created_at));
        appendTableCell(row, documentTypeLabel(item.document_type));
        appendTableCell(row, item.confidence == null ? "-" : formatPercent(Number(item.confidence) * 100));
        appendTableCell(row, documentProcessingDecisionLabel(item.decision));
        appendTableCell(row, item.processing_id || "-");
        attentionBody.appendChild(row);
      });
      attentionTable.appendChild(attentionBody);
      dashboardDocumentTypesNode.appendChild(attentionTable);
    }
  }

  function renderDashboardLayouts(items) {
    if (!dashboardLayoutsNode) return;
    dashboardLayoutsNode.replaceChildren();
    const layouts = Array.isArray(items) ? items : [];
    if (!layouts.length) {
      dashboardLayoutsNode.appendChild(createTextElement("p", "empty dashboard-empty", "Nenhum layout no período."));
      return;
    }
    const table = document.createElement("table");
    table.className = "dashboard-table";
    const head = document.createElement("thead");
    const headRow = document.createElement("tr");
    ["Layout", "Conversões", "Limpas ≥ 95%", "Revisar", "Falhas", "Score médio"].forEach(function (label) {
      appendTableCell(headRow, label, "th");
    });
    head.appendChild(headRow);
    table.appendChild(head);
    const body = document.createElement("tbody");
    layouts.forEach(function (item) {
      const row = document.createElement("tr");
      appendTableCell(row, item.layout_name || "Não identificado");
      appendTableCell(row, formatInteger(item.conversions));
      appendTableCell(row, `${formatInteger(item.clean_high_confidence)} (${formatPercent(item.clean_high_confidence_rate)})`);
      appendTableCell(row, formatInteger(item.review));
      appendTableCell(row, formatInteger(item.failures));
      appendTableCell(row, item.average_confidence == null ? "-" : formatPercent(Number(item.average_confidence) * 100));
      body.appendChild(row);
    });
    table.appendChild(body);
    dashboardLayoutsNode.appendChild(table);
  }

  function renderProductsInterest(data) {
    if (!dashboardProductsNode || !dashboardProductsBreakdownNode) return;
    dashboardProductsNode.replaceChildren();
    dashboardProductsBreakdownNode.replaceChildren();
    if (!data) {
      dashboardProductsNode.appendChild(createTextElement("p", "muted", "Indicadores de Produtos indisponíveis nesta versão."));
      return;
    }
    appendMetricCard(dashboardProductsNode, "Visitas à página", formatInteger(data.views_count), "Inclui novas visitas do mesmo visitante", "");
    appendMetricCard(dashboardProductsNode, "Visitantes", formatInteger(data.visitors_count), "Contas ou navegadores distintos", "");
    appendMetricCard(dashboardProductsNode, "Cliques no WhatsApp", formatInteger(data.whatsapp_clicks_count), "Cliques nos contatos da página", "");
    appendMetricCard(dashboardProductsNode, "Visitantes que clicaram", formatInteger(data.interested_visitors_count),
      data.interest_rate == null ? "Sem visitantes medidos no período" : `${formatPercent(data.interest_rate)} dos visitantes medidos`, "");
    const table = document.createElement("table");
    table.className = "dashboard-table";
    const head = document.createElement("thead"), header = document.createElement("tr");
    ["Solução de interesse", "Visitantes que clicaram", "Cliques"].forEach(function (label) { appendTableCell(header, label, "th"); });
    head.appendChild(header); table.appendChild(head);
    const body = document.createElement("tbody");
    (data.products || []).forEach(function (item) {
      const row = document.createElement("tr");
      [item.label, formatInteger(item.visitors_count), formatInteger(item.clicks_count)].forEach(function (value) { appendTableCell(row, value); });
      body.appendChild(row);
    });
    table.appendChild(body); dashboardProductsBreakdownNode.appendChild(table);
  }

  function renderCourseFunnel() {
    if (!dashboardCourseNode) return;
    dashboardCourseNode.replaceChildren();
    const source = dashboardCourseSource?.value || "conversao";
    const row = courseFunnel.find(function (item) { return item.source === source; });
    if (!row) {
      dashboardCourseNode.appendChild(createTextElement("p", "muted", "Indicadores da oferta indisponíveis."));
      return;
    }
    if (source === "conversao") {
      appendMetricCard(dashboardCourseNode, "Viram a chamada", formatInteger(row.cta_view_people), "ao menos metade visível na tela", "");
      appendMetricCard(dashboardCourseNode, "Clicaram na chamada", formatInteger(row.cta_click_people), "entre as pessoas expostas", "");
      appendMetricCard(dashboardCourseNode, "CTR da chamada", row.cta_ctr == null ? "—" : formatPercent(row.cta_ctr),
        `${formatInteger(row.cta_click_people)} / ${formatInteger(row.cta_view_people)} pessoas`, "clean");
    }
    appendMetricCard(dashboardCourseNode, "Visitaram a página da oferta", formatInteger(row.page_view_people), "visita à nossa página", "");
    appendMetricCard(dashboardCourseNode, "Clicaram para ver a oferta", formatInteger(row.outbound_click_people), "entre os visitantes da página", "");
    appendMetricCard(dashboardCourseNode, "CTR da página", row.page_ctr == null ? "—" : formatPercent(row.page_ctr),
      `${formatInteger(row.outbound_click_people)} / ${formatInteger(row.page_view_people)} visitantes`, "clean");
  }

  function renderDashboardCheckoutFunnel(funnel) {
    if (!dashboardCheckoutFunnelNode) return;
    dashboardCheckoutFunnelNode.replaceChildren();
    appendMetricCard(
      dashboardCheckoutFunnelNode,
      "Visitaram planos",
      formatInteger(funnel.plans_page_people_count),
      formatCountLabel(funnel.plans_page_views_count, "visita", "visitas"),
      "",
    );
    appendMetricCard(
      dashboardCheckoutFunnelNode,
      "Clicaram em um plano",
      formatInteger(funnel.plan_cta_people_count),
      formatCountLabel(funnel.plan_cta_clicks_count, "clique", "cliques"),
      "review",
    );
    appendMetricCard(
      dashboardCheckoutFunnelNode,
      "Entraram no checkout",
      formatInteger(funnel.checkout_entry_people_count),
      formatCountLabel(funnel.checkout_entries_count, "entrada", "entradas"),
      "review",
    );
    appendMetricCard(
      dashboardCheckoutFunnelNode,
      "Baixaram arquivo",
      formatInteger(funnel.download_people_count),
      `${formatInteger(funnel.downloads_count)} downloads — ${formatDownloadFormats(funnel.download_formats)}`,
      "clean",
    );
    appendMetricCard(
      dashboardCheckoutFunnelNode,
      "Pedidos enviados",
      formatInteger(funnel.checkout_people_count),
      formatCountLabel(funnel.checkout_intents_count, "pedido", "pedidos"),
      "",
    );
    appendMetricCard(
      dashboardCheckoutFunnelNode,
      "Aguardando link",
      formatInteger(funnel.requested_intents_count),
      "pedidos recebidos",
      "review",
    );
    appendMetricCard(
      dashboardCheckoutFunnelNode,
      "Aguardando pagamento",
      formatInteger(funnel.awaiting_payment_intents_count),
      "links de pagamento enviados",
      "review",
    );
    appendMetricCard(
      dashboardCheckoutFunnelNode,
      "Planos liberados",
      formatInteger(funnel.released_people_count),
      `${formatPercent(funnel.checkout_to_release_rate)} dos clientes com pedido`,
      "clean",
    );
  }

  function renderDashboardCommercialInterest(items) {
    if (!dashboardCommercialInterestNode) return;
    dashboardCommercialInterestNode.replaceChildren();
    const people = Array.isArray(items) ? items : [];
    if (!people.length) {
      dashboardCommercialInterestNode.appendChild(
        createTextElement("p", "empty dashboard-empty", "Nenhum interesse registrado no período."),
      );
      return;
    }
    const table = document.createElement("table");
    table.className = "dashboard-table";
    const head = document.createElement("thead");
    const headRow = document.createElement("tr");
    ["Pessoa", "Tipo", "Planos", "Cliques", "Checkout", "Plano", "Último interesse", "Contato"].forEach(function (label) {
      appendTableCell(headRow, label, "th");
    });
    head.appendChild(headRow);
    table.appendChild(head);
    const body = document.createElement("tbody");
    people.forEach(function (item) {
      const row = document.createElement("tr");
      appendTableCell(row, item.email || item.display_name || item.identity_reference || "-");
      appendTableCell(row, String(item.identity_type || "") === "registered" ? "Cadastrada" : "Anônima");
      appendTableCell(row, formatInteger(item.plans_page_views));
      appendTableCell(row, formatInteger(item.plan_cta_clicks));
      appendTableCell(row, formatInteger(item.checkout_entries));
      appendTableCell(row, Array.isArray(item.plan_codes) && item.plan_codes.length ? item.plan_codes.join(", ") : "-");
      appendTableCell(row, formatDateTime(item.last_interest_at));
      appendTableCell(
        row,
        String(item.identity_type || "") !== "registered"
          ? "Sem identificação"
          : item.marketing_contact_allowed
            ? "Autorizado"
            : "Sem consentimento",
      );
      body.appendChild(row);
    });
    table.appendChild(body);
    dashboardCommercialInterestNode.appendChild(table);
  }

  function renderDashboardHeavyUsers(items, targetNode, emptyMessage) {
    const container = targetNode || dashboardHeavyUsersNode;
    if (!container) return;
    container.replaceChildren();
    const heavyUsers = Array.isArray(items) ? items : [];
    if (!heavyUsers.length) {
      container.appendChild(
        createTextElement(
          "p",
          "empty dashboard-empty",
          emptyMessage || "Nenhum usuário ativo neste período.",
        ),
      );
      return;
    }

    const table = document.createElement("table");
    table.className = "dashboard-table";
    const head = document.createElement("thead");
    const headRow = document.createElement("tr");
    ["#", "Pessoa", "Tipo", "Conversões", "Dias ativos", "Páginas", "PDF", "OCR", "% OCR", "Recorrente", "Revisar", "Falhas", "Última atividade"].forEach(
      function (label) {
        appendTableCell(headRow, label, "th");
      },
    );
    head.appendChild(headRow);
    table.appendChild(head);

    const body = document.createElement("tbody");
    heavyUsers.forEach(function (item) {
      const row = document.createElement("tr");
      const person = item.email ? `${item.display_name || "Pessoa cadastrada"} (${item.email})` : item.display_name;
      appendTableCell(row, formatInteger(item.rank));
      appendTableCell(row, person || item.identity_reference || "Não identificada");
      appendTableCell(row, String(item.identity_type || "") === "registered" ? "Cadastrada" : "Anônima");
      appendTableCell(row, formatInteger(item.conversions));
      appendTableCell(row, formatInteger(item.active_days));
      appendTableCell(row, formatInteger(item.pages));
      appendTableCell(row, `${formatInteger(item.pdf_conversions)} / ${formatInteger(item.pdf_pages)} pág.`);
      appendTableCell(row, `${formatInteger(item.ocr_conversions)} / ${formatInteger(item.ocr_pages)} pág.`);
      appendTableCell(row, formatPercent(item.ocr_share_rate));
      appendTableCell(row, item.is_returning ? "Sim" : "Não");
      appendTableCell(row, formatInteger(item.review));
      appendTableCell(row, formatInteger(item.failures));
      appendTableCell(row, formatDateTime(item.last_activity_at));
      body.appendChild(row);
    });
    table.appendChild(body);
    container.appendChild(table);
  }

  function appendTableCell(row, text, tagName) {
    const cell = createTextElement(tagName || "td", "", text);
    row.appendChild(cell);
    return cell;
  }

  function formatDocumentOrigin(item) {
    const representation = String(item.pdf_representation || "").toLowerCase();
    const creationMethod = String(item.pdf_creation_method || "").toLowerCase();
    const usedOcr = Boolean(item.ocr_used);

    if (creationMethod === "scanner") {
      return usedOcr ? "Escaneado · OCR" : "Escaneado";
    }
    if (representation === "raster_images") {
      return usedOcr ? "PDF em imagem · OCR" : "PDF em imagem";
    }
    if (usedOcr) {
      return "OCR utilizado";
    }
    if (representation === "native_text") {
      return "PDF com texto";
    }
    if (creationMethod === "virtual_print") {
      return "Impresso virtualmente";
    }
    if (representation === "vector_outlines") {
      return "PDF vetorial";
    }
    if (representation === "mixed") {
      return "PDF misto";
    }
    return "Não identificado";
  }

  function renderDashboardAttention(items) {
    if (!dashboardRecentAttentionNode) return;
    dashboardRecentAttentionNode.replaceChildren();
    const attentionItems = Array.isArray(items) ? items : [];
    if (!attentionItems.length) {
      dashboardRecentAttentionNode.appendChild(
        createTextElement("p", "empty dashboard-empty", "Nenhuma conversão precisa de atenção neste período."),
      );
      return;
    }

    const table = document.createElement("table");
    table.className = "dashboard-table";
    const head = document.createElement("thead");
    const headRow = document.createElement("tr");
    ["Data", "Pessoa", "Banco/modelo", "Documento/OCR", "Tipo de documento", "Resultado", "Motivo", "Coleta canônica", "Identificador", "PDF único", "Período do documento"].forEach(function (label) {
      appendTableCell(headRow, label, "th");
    });
    head.appendChild(headRow);
    table.appendChild(head);

    const body = document.createElement("tbody");
    attentionItems.forEach(function (item) {
      const row = document.createElement("tr");
      appendTableCell(row, formatDateTime(item.created_at));
      appendTableCell(row, String(item.identity_type || "") === "registered" ? "Cadastrada" : "Anônima");
      appendTableCell(row, item.model || "Não identificado");
      appendTableCell(row, formatDocumentOrigin(item));
      appendTableCell(row, documentTypeLabel(item.document_type));
      const rejected = item.document_processing_decision === "rejected" || item.error_code === "unsupported_document_type";
      appendTableCell(row, rejected ? "Recusado" : item.status || "Não informado");
      appendTableCell(row, item.issue_reason || "Motivo detalhado não registrado no histórico");
      appendTableCell(
        row,
        canonicalCaptureDescription(item.canonical_capture_status, item.canonical_capture_reason),
      );
      appendTableCell(row, item.processing_id || "-");
      appendTableCell(row, item.file_sha256 ? `pdf_${String(item.file_sha256).slice(0, 12)}` : "Sem hash no histórico");
      appendTableCell(row, formatStatementPeriod(item.statement_period));
      body.appendChild(row);
    });
    table.appendChild(body);
    dashboardRecentAttentionNode.appendChild(table);
  }

  function renderDashboardDetails(payload) {
    if (dashboardFeedbackNode) {
      dashboardFeedbackNode.replaceChildren();
      const feedback = payload.conversion_feedback || {};
      [["Sim", "yes"], ["Não", "no"], ["Sem resposta", "unanswered"]].forEach(function (entry) {
        const [label, key] = entry;
        appendMetricCard(dashboardFeedbackNode, label, formatInteger(feedback[`${key}_people`] || 0),
          `${formatInteger(feedback[`${key}_count`] || 0)} conversões`, "");
      });
    }
    renderDashboardChart(payload.daily || []);
    renderDashboardIdentities(payload.identities || {});
    renderDashboardErrors(payload.top_errors || []);
    renderDashboardQualityIssues(payload.top_quality_issues || []);
    renderDashboardCanonicalCapture(payload.canonical_capture || {});
    renderDashboardHeavyUsers(payload.heavy_users || []);
    renderDashboardHeavyUsers(
      payload.returning_heavy_users || [],
      dashboardReturningHeavyUsersNode,
      "Nenhum heavy user recorrente neste período.",
    );
    renderDashboardHeavyUsers(
      payload.ocr_heavy_users || [],
      dashboardOcrHeavyUsersNode,
      "Nenhum uso de OCR neste período.",
    );
    renderDashboardDocumentTypes(payload.document_types || {});
    renderDashboardStatementPeriods(payload.statement_periods || {});
    renderDashboardPdfDocuments(payload.pdf_documents || {});
    renderDashboardLayouts(payload.layouts || []);
    renderDashboardAttention(payload.recent_attention || []);
  }

  function tryRefreshAdminSession() {
    if (!adminRefreshPromise) {
      adminRefreshPromise = fetch(`${resolveApiBase()}/auth/session/refresh`, {
        method: "POST",
        credentials: "include",
      })
        .then(function (response) {
          return response.ok;
        })
        .catch(function () {
          return false;
        })
        .finally(function () {
          adminRefreshPromise = null;
        });
    }
    return adminRefreshPromise;
  }

  async function apiRequest(path, init, allowRetry) {
    const response = await fetch(`${resolveApiBase()}${path}`, Object.assign({}, init || {}, { credentials: "include" }));
    if (response.status === 401 && allowRetry !== false) {
      const refreshed = await tryRefreshAdminSession();
      if (refreshed) {
        return apiRequest(path, init, false);
      }
    }
    const payload = await response.json().catch(function () {
      return {};
    });
    return { response, payload };
  }

  async function loadAcquisitionSurvey(days, identityType, generation) {
    const container = document.getElementById("dashboard-acquisition");
    if (!container) return;
    container.textContent = "Carregando pesquisa...";
    function node(tag, text) {
      const result = document.createElement(tag);
      result.textContent = text;
      return result;
    }
    try {
      const { response, payload } = await apiRequest(`/admin/acquisition-survey?days=${encodeURIComponent(days)}&identity_type=${encodeURIComponent(identityType)}`);
      if (generation !== dashboardGeneration) return;
      if (!response.ok || payload.survey_id !== "acquisition_v1") {
        if (response.status === 401 || response.status === 403) setAuthenticatedView(false);
        throw new Error("survey_unavailable");
      }
      container.replaceChildren();
      const totals = node("p", `Convites vistos: ${payload.exposed} · Iniciadas: ${payload.started} · Concluídas: ${payload.completed} · Dispensadas: ${payload.dismissed}`);
      container.appendChild(totals);
      container.appendChild(node("p", "Iniciadas incluem quem preferiu não responder a uma pergunta. Concluídas percorreram as 5 perguntas; dispensadas podem ter respostas parciais. Os grupos se sobrepõem."));
      if (!payload.exposed) {
        container.appendChild(node("p", "Ainda não há convites registrados neste período e filtro."));
        return;
      }
      const labels = {};
      for (const question of payload.questions) {
        labels[question.id] = { skip: "Preferiu não responder" };
        const details = document.createElement("details");
        details.appendChild(node("summary", `${question.title} (${question.answered} ${question.answered === 1 ? "resposta" : "respostas"})`));
        const list = document.createElement("ul");
        for (const option of question.options) {
          labels[question.id][option.value] = option.label;
          if (option.count) list.appendChild(node("li", `${option.label}: ${option.count}`));
        }
        if (!question.answered) details.appendChild(node("p", "Sem respostas nesta pergunta."));
        details.appendChild(list);
        container.appendChild(details);
      }
      container.appendChild(node("p", "As contagens de cada pergunta incluem respostas parciais e excluem ‘Prefiro não responder’."));
      if (payload.segments.length) {
        const wrap = document.createElement("div");
        wrap.className = "dashboard-table-wrap";
        const table = document.createElement("table");
        table.className = "dashboard-table";
        table.appendChild(node("caption", `Até ${payload.segment_limit} combinações mais frequentes entre pesquisas concluídas`));
        const head = document.createElement("thead");
        const heading = document.createElement("tr");
        ["Perfil", "Tarefa", "Frequência", "Solução anterior", "Origem declarada", "Respostas"].forEach(function (label) {
          const th = node("th", label);
          th.scope = "col";
          heading.appendChild(th);
        });
        head.appendChild(heading);
        const body = document.createElement("tbody");
        for (const segment of payload.segments) {
          const row = document.createElement("tr");
          ["role", "task", "frequency", "alternative", "source"].forEach(function (field) {
            row.appendChild(node("td", labels[field][segment[field]] || "Sem resposta"));
          });
          row.appendChild(node("td", String(segment.count)));
          body.appendChild(row);
        }
        table.append(head, body);
        wrap.appendChild(table);
        container.appendChild(wrap);
      }
    } catch (_error) {
      if (generation === dashboardGeneration) container.textContent = "Não foi possível carregar a pesquisa. Use Atualizar para tentar novamente.";
    }
  }

  async function loadDashboard() {
    if (!dashboardPeriodNode || !dashboardIdentityTypeNode) return;
    const generation = ++dashboardGeneration;
    dashboardOverviewReady = false;
    courseFunnel = [];
    if (dashboardCourseNode) dashboardCourseNode.replaceChildren();
    resetDashboardDetails();
    [dashboardSummaryNode, dashboardCheckoutFunnelNode, dashboardCommercialInterestNode,
      dashboardProductsNode, dashboardProductsBreakdownNode].forEach(function (node) {
      if (node) node.replaceChildren();
    });
    const days = String(dashboardPeriodNode.value || "30");
    const identityType = String(dashboardIdentityTypeNode.value || "all");
    void loadAcquisitionSurvey(days, identityType, generation);
    const courseId = dashboardCourseId?.value || "reforma";
    setDashboardStatus("Carregando indicadores...", null);
    if (dashboardRefreshBtn) dashboardRefreshBtn.disabled = true;
    try {
      const { response, payload } = await apiRequest(
        `/admin/dashboard/overview?days=${encodeURIComponent(days)}&identity_type=${encodeURIComponent(identityType)}&course_id=${encodeURIComponent(courseId)}`,
      );
      if (generation !== dashboardGeneration) return;
      if (!response.ok) {
        if (response.status === 401 || response.status === 403) {
          setAuthenticatedView(false);
        }
        setDashboardStatus(String(payload.detail || "Não foi possível carregar os indicadores."), "error");
        return;
      }
      renderDashboardSummary(payload.summary || {});
      renderDashboardCheckoutFunnel(payload.checkout_funnel || {});
      renderDashboardCommercialInterest(payload.commercial_interest || []);
      renderProductsInterest(payload.products_interest);
      courseFunnel = (payload.course_id || "dcne") === courseId && Array.isArray(payload.course_funnel) ? payload.course_funnel : [];
      renderCourseFunnel();
      dashboardOverviewReady = true;
      if (dashboardDetailsBtn) dashboardDetailsBtn.disabled = false;
      setDashboardStatus(`Indicadores atualizados em ${formatDateTime(payload.end_at)}.`, "ok");
    } catch (_error) {
      if (generation === dashboardGeneration) setDashboardStatus("Falha de rede ao carregar os indicadores.", "error");
    } finally {
      if (generation === dashboardGeneration && dashboardRefreshBtn) dashboardRefreshBtn.disabled = false;
    }
  }

  function resetDashboardDetails() {
    dashboardDetailsGeneration++;
    dashboardDetailsLoaded = false;
    if (dashboardDetailsNode) dashboardDetailsNode.classList.add("hidden");
    if (dashboardDetailsStatusNode) dashboardDetailsStatusNode.textContent = "";
    if (dashboardDetailsBtn) {
      dashboardDetailsBtn.textContent = "Ver detalhes das conversões";
      dashboardDetailsBtn.setAttribute("aria-expanded", "false");
      dashboardDetailsBtn.disabled = !dashboardOverviewReady;
    }
  }

  async function loadDashboardDetails() {
    if (!dashboardOverviewReady || !dashboardDetailsBtn || !dashboardDetailsNode) return;
    if (!dashboardDetailsNode.classList.contains("hidden")) {
      dashboardDetailsNode.classList.add("hidden");
      dashboardDetailsBtn.textContent = "Ver detalhes das conversões";
      dashboardDetailsBtn.setAttribute("aria-expanded", "false");
      return;
    }
    const generation = ++dashboardDetailsGeneration;
    dashboardDetailsBtn.disabled = true;
    try {
      if (!dashboardDetailsLoaded) {
        if (dashboardDetailsStatusNode) dashboardDetailsStatusNode.textContent = "Carregando detalhes...";
        const days = String(dashboardPeriodNode.value || "30");
        const identityType = String(dashboardIdentityTypeNode.value || "all");
        const { response, payload } = await apiRequest(
          `/admin/dashboard?days=${encodeURIComponent(days)}&identity_type=${encodeURIComponent(identityType)}`,
        );
        if (generation !== dashboardDetailsGeneration) return;
        if (!response.ok) {
          if (response.status === 401 || response.status === 403) setAuthenticatedView(false);
          throw new Error(String(payload.detail || "Não foi possível carregar os detalhes."));
        }
        renderDashboardDetails(payload);
        dashboardDetailsLoaded = true;
        if (dashboardDetailsStatusNode) dashboardDetailsStatusNode.textContent = `Detalhes atualizados em ${formatDateTime(payload.end_at)}.`;
      }
      dashboardDetailsNode.classList.remove("hidden");
      dashboardDetailsBtn.textContent = "Ocultar detalhes";
      dashboardDetailsBtn.setAttribute("aria-expanded", "true");
    } catch (error) {
      if (generation === dashboardDetailsGeneration && dashboardDetailsStatusNode)
        dashboardDetailsStatusNode.textContent = error.name === "TypeError"
          ? "Falha de rede ao carregar os detalhes. Tente novamente."
          : error.message || "Falha de rede ao carregar os detalhes.";
    } finally {
      if (generation === dashboardDetailsGeneration) dashboardDetailsBtn.disabled = false;
    }
  }

  async function downloadAttentionExport(allowRetry) {
    if (!dashboardIdentityTypeNode || !dashboardAttentionExportBtn) return;
    const identityType = String(dashboardIdentityTypeNode.value || "all");
    dashboardAttentionExportBtn.disabled = true;
    setDashboardStatus("Preparando a lista dos últimos 7 dias...", null);
    try {
      const response = await fetch(
        `${resolveApiBase()}/admin/dashboard/attention.csv?identity_type=${encodeURIComponent(identityType)}`,
        { credentials: "include" },
      );
      if (response.status === 401 && allowRetry !== false && (await tryRefreshAdminSession())) {
        await downloadAttentionExport(false);
        return;
      }
      if (!response.ok) {
        const payload = await response.json().catch(function () {
          return {};
        });
        if (response.status === 401 || response.status === 403) setAuthenticatedView(false);
        setDashboardStatus(String(payload.detail || "Não foi possível baixar a lista."), "error");
        return;
      }
      const blobUrl = URL.createObjectURL(await response.blob());
      const link = document.createElement("a");
      link.href = blobUrl;
      link.download = "conversoes-atencao-ultimos-7-dias.csv";
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(blobUrl);
      setDashboardStatus("Lista dos últimos 7 dias baixada.", "ok");
    } catch (_error) {
      setDashboardStatus("Falha de rede ao baixar a lista.", "error");
    } finally {
      dashboardAttentionExportBtn.disabled = false;
    }
  }

  async function verifyAdminSession() {
    try {
      const { response } = await apiRequest("/admin/me");
      if (!response.ok) {
        setAuthenticatedView(false);
        return;
      }
      setAuthenticatedView(true);
      await loadDashboard();
    } catch (_error) {
      setStatus("Falha de rede ao validar sessão admin.", "error");
      setAuthenticatedView(false);
    }
  }

  function updatePager() {
    if (pageLabelNode) {
      const currentPage = Math.floor(ordersOffset / ORDER_PAGE_SIZE) + 1;
      const totalPages = Math.max(1, Math.ceil(ordersTotal / ORDER_PAGE_SIZE));
      pageLabelNode.textContent = `Página ${currentPage} de ${totalPages}`;
    }
    if (prevBtn) prevBtn.disabled = ordersOffset <= 0;
    if (nextBtn) nextBtn.disabled = ordersOffset + ORDER_PAGE_SIZE >= ordersTotal;
  }

  async function loadOrders() {
    if (!ordersListNode || !emptyNode || !filterNode) return;
    const filter = String(filterNode.value || "open");
    const query = String(queryNode?.value || "").trim();
    setStatus("Carregando pedidos...", null);
    try {
      const { response, payload } = await apiRequest(
        `/admin/checkout/intents?status=${encodeURIComponent(filter)}&query=${encodeURIComponent(query)}&limit=${ORDER_PAGE_SIZE}&offset=${ordersOffset}`,
      );
      if (!response.ok) {
        if (response.status === 401 || response.status === 403) {
          setAuthenticatedView(false);
        }
        setStatus(String(payload.detail || "Não foi possível carregar os pedidos."), "error");
        return;
      }
      const items = Array.isArray(payload.items) ? payload.items : [];
      ordersTotal = Number(payload.total || 0);
      renderOrders(items);
      updatePager();
      setStatus(`Pedidos carregados: ${items.length} de ${ordersTotal}.`, "ok");
    } catch (_error) {
      setStatus("Falha de rede ao carregar pedidos.", "error");
    }
  }

  async function loadUsers() {
    if (!usersListNode) return;
    const query = String(usersQueryNode?.value || "").trim();
    const rawFilter = String(usersFilterNode?.value || "all");
    const filterParam =
      rawFilter === "admin"
        ? "&only_admin=true"
        : rawFilter === "non_admin"
          ? "&only_admin=false"
          : rawFilter === "active"
            ? "&only_active=true"
            : rawFilter === "inactive"
              ? "&only_active=false"
              : "";
    setUsersStatus("Carregando usuários...", null);
    try {
      const { response, payload } = await apiRequest(
        `/admin/users?query=${encodeURIComponent(query)}${filterParam}&limit=${USER_PAGE_SIZE}&offset=${usersOffset}`,
      );
      if (!response.ok) {
        setUsersStatus(String(payload.detail || "Não foi possível carregar usuários."), "error");
        return;
      }
      const items = Array.isArray(payload.items) ? payload.items : [];
      renderUsers(items);
      setUsersStatus(`Usuários carregados: ${items.length} de ${Number(payload.total || 0)}.`, "ok");
    } catch (_error) {
      setUsersStatus("Falha de rede ao carregar usuários.", "error");
    }
  }

  function updateMarketingPager() {
    const currentPage = Math.floor(marketingOffset / MARKETING_PAGE_SIZE) + 1;
    const totalPages = Math.max(1, Math.ceil(marketingTotal / MARKETING_PAGE_SIZE));
    if (marketingPageLabelNode) {
      marketingPageLabelNode.textContent = `Página ${currentPage} de ${totalPages}`;
    }
    if (marketingPrevBtn) marketingPrevBtn.disabled = marketingOffset <= 0;
    if (marketingNextBtn) {
      marketingNextBtn.disabled = marketingOffset + MARKETING_PAGE_SIZE >= marketingTotal;
    }
  }

  async function sendMarketingTestEmail() {
    if (!marketingSendTestBtn || marketingSendTestBtn.disabled) return;
    marketingSendTestBtn.disabled = true;
    if (marketingTestTemplateNode) marketingTestTemplateNode.disabled = true;
    marketingSendTestBtn.textContent = "Enviando...";
    if (marketingSendStatusNode) {
      marketingSendStatusNode.textContent = "Aguardando confirmação do envio...";
      marketingSendStatusNode.className = "status";
    }
    try {
      const templateId = marketingTestTemplateNode?.value || "marketing-test-v1";
      if (marketingTestTemplateId !== templateId) {
        marketingTestRequestId = null;
        marketingTestTemplateId = templateId;
      }
      if (!marketingTestRequestId) marketingTestRequestId = window.crypto.randomUUID();
      const { response, payload } = await apiRequest("/admin/marketing/test-email", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ request_id: marketingTestRequestId, template_id: templateId }),
      });
      if (!response.ok) {
        if (response.status === 401 || response.status === 403) setAuthenticatedView(false);
        throw new Error(String(payload.detail || "Não foi possível confirmar o envio."));
      }
      if (marketingSendStatusNode) {
        marketingSendStatusNode.textContent = payload.delivery_mode === "dry_run"
          ? "Simulação concluída. Nenhum e-mail foi enviado."
          : `Envio aceito pelo Resend para ${payload.recipient}. Referência: ${payload.provider_message_id || "indisponível"}.`;
        marketingSendStatusNode.className = "status ok";
      }
      marketingTestRequestId = null;
    } catch (error) {
      if (marketingSendStatusNode) {
        marketingSendStatusNode.textContent = error instanceof TypeError
          ? "Falha de rede. O envio pode ter ocorrido. Tente novamente para verificar o mesmo disparo."
          : String(error.message || "Não foi possível confirmar o envio.");
        marketingSendStatusNode.className = "status error";
      }
    } finally {
      marketingSendTestBtn.disabled = false;
      if (marketingTestTemplateNode) marketingTestTemplateNode.disabled = false;
      marketingSendTestBtn.textContent = "Enviar e-mail de teste";
    }
  }

  if (marketingSendTestBtn) {
    marketingSendTestBtn.addEventListener("click", function () { void sendMarketingTestEmail(); });
  }

  function renderCampaign(summary) {
    campaignSummary = summary;
    const subject = document.getElementById("marketing-campaign-subject");
    const counts = document.getElementById("marketing-campaign-summary");
    const availability = document.getElementById("marketing-campaign-availability");
    const unavailable = summary.send_allowed === false;
    const busy = campaignSending || campaignLoading;
    if (campaignSelectNode) campaignSelectNode.disabled = busy;
    if (availability) availability.textContent = summary.unavailable_reason || (
      campaignSelectNode?.value === "black-friday-last-day"
        ? "Envio disponível somente em 30/11/2026, horário de Brasília. As ofertas terminam em 30/11, às 23h59."
        : "Guia educativo, sem botão nem chamada comercial."
    );
    if (subject) subject.textContent = `Assunto: ${summary.subject}`;
    if (counts) counts.textContent = summary.prepared
      ? `Lista preparada: ${summary.total}. Aceitos pelo provedor: ${summary.sent}. Pendentes: ${summary.pending}.` +
        (summary.skipped ? ` Não enviados por alteração no cadastro: ${summary.skipped}.` : "") +
        (summary.review ? ` Para conferência: ${summary.review}.` : "")
      : `${summary.eligible} ${summary.eligible === 1 ? "contato elegível" : "contatos elegíveis"} para receber esta campanha. A campanha inclui a lista completa, independentemente do filtro de busca abaixo.`;
    if (campaignPrepareBtn) {
      campaignPrepareBtn.disabled = busy || unavailable || summary.prepared || !summary.eligible;
      campaignPrepareBtn.textContent = summary.prepared ? "Lista preparada" : "Preparar lista de destinatários";
    }
    if (campaignSendBtn) {
      campaignSendBtn.disabled = busy || unavailable || !summary.prepared || !summary.pending || summary.busy;
      campaignSendBtn.textContent = summary.prepared && !summary.pending
        ? (summary.review ? "Envio encerrado com mensagens para conferência" : "Envio concluído")
        : `Confirmar envio para ${summary.pending} ${summary.pending === 1 ? "contato pendente" : "contatos pendentes"}`;
    }
    if (campaignRefreshBtn) campaignRefreshBtn.disabled = busy;
    if (campaignPauseBtn) campaignPauseBtn.classList.toggle("hidden", !campaignSending);
    const review = document.getElementById("marketing-campaign-review");
    const reviewList = document.getElementById("marketing-campaign-review-list");
    if (review) review.classList.toggle("hidden", !summary.review);
    if (reviewList) {
      reviewList.replaceChildren();
      (summary.review_items || []).forEach((item) => {
        const row = document.createElement("li");
        row.textContent = item.email;
        reviewList.appendChild(row);
      });
    }
  }

  function campaignStatus(message, error = false) {
    if (campaignStatusNode) {
      campaignStatusNode.textContent = message;
      campaignStatusNode.className = error ? "status error" : "status";
    }
  }

  async function campaignRequest(suffix = "", body) {
    const init = body === undefined ? undefined : {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    };
    const key = campaignSelectNode?.value || "statement-guide";
    const path = key === "statement-guide" ? "/admin/marketing/statement-guide" : `/admin/marketing/campaigns/${key}`;
    const { response, payload } = await apiRequest(`${path}${suffix}`, init);
    if (!response.ok) {
      if (response.status === 401 || response.status === 403) setAuthenticatedView(false);
      throw new Error(String(payload.detail || "Não foi possível consultar a campanha."));
    }
    return payload;
  }

  async function loadMarketingCampaign() {
    if (campaignSending || campaignLoading || !campaignRefreshBtn) return;
    campaignLoading = true;
    if (campaignSelectNode) campaignSelectNode.disabled = true;
    campaignRefreshBtn.disabled = true;
    if (campaignPrepareBtn) campaignPrepareBtn.disabled = true;
    if (campaignSendBtn) campaignSendBtn.disabled = true;
    try {
      renderCampaign(await campaignRequest());
      campaignStatus(campaignSummary.busy ? "Há um envio em andamento. Aguarde e atualize o resumo." : "Resumo atualizado.");
    } catch (error) {
      campaignSummary = null;
      campaignStatus(error.message || "Falha de rede ao consultar a campanha.", true);
    } finally {
      campaignLoading = false;
      if (campaignSelectNode) campaignSelectNode.disabled = false;
      campaignRefreshBtn.disabled = false;
      if (campaignSummary) renderCampaign(campaignSummary);
    }
  }

  if (campaignSelectNode) campaignSelectNode.addEventListener("change", () => {
    campaignSummary = null;
    document.getElementById("marketing-campaign-subject").textContent = "";
    document.getElementById("marketing-campaign-summary").textContent = "Consultando campanha...";
    document.getElementById("marketing-campaign-availability").textContent = "";
    document.getElementById("marketing-campaign-review").classList.add("hidden");
    void loadMarketingCampaign();
  });
  if (campaignRefreshBtn) campaignRefreshBtn.addEventListener("click", () => { void loadMarketingCampaign(); });
  if (campaignPrepareBtn) campaignPrepareBtn.addEventListener("click", async () => {
    if (!campaignSummary || campaignSending || campaignLoading || campaignSummary.send_allowed === false) return;
    campaignLoading = true;
    renderCampaign(campaignSummary);
    try {
      renderCampaign(await campaignRequest("/prepare", { expected_eligible: campaignSummary.eligible }));
      campaignStatus("Lista preparada. Confira o assunto e a quantidade; confirme o envio quando quiser começar.");
    } catch (error) {
      campaignStatus(error.message || "Falha de rede. Atualize o resumo antes de tentar novamente.", true);
    } finally {
      campaignLoading = false;
      renderCampaign(campaignSummary);
    }
  });
  if (campaignPauseBtn) campaignPauseBtn.addEventListener("click", () => {
    campaignPaused = true;
    campaignStatus("Pausando após a confirmação do envio atual...");
  });
  if (campaignSendBtn) campaignSendBtn.addEventListener("click", async () => {
    if (campaignSending || campaignLoading || !campaignSummary?.prepared || !campaignSummary.pending ||
        campaignSummary.send_allowed === false) return;
    campaignSending = true;
    campaignPaused = false;
    renderCampaign(campaignSummary);
    campaignStatus("Enviando a campanha. Mantenha esta página aberta.");
    try {
      while (!campaignPaused && campaignSummary.pending > 0) {
        renderCampaign(await campaignRequest("/send-next", { confirmed: true }));
        if (campaignSummary.pending > 0 && !campaignPaused) {
          await new Promise((resolve) => window.setTimeout(resolve, 1100));
        }
      }
      campaignStatus(campaignSummary.pending > 0
        ? "Envio pausado. Você pode retomar pelos contatos pendentes."
        : campaignSummary.review > 0
          ? "Envio encerrado com mensagens para conferência no provedor. Elas não serão reenviadas automaticamente."
          : "Envio concluído. Os e-mails aceitos pelo provedor não serão reenviados nesta campanha.");
    } catch (error) {
      campaignStatus(error instanceof TypeError
        ? "Conexão interrompida. Atualize o resumo e retome; o registro do envio será conferido antes de repetir."
        : error.message, true);
    } finally {
      campaignSending = false;
      renderCampaign(campaignSummary);
    }
  });

  async function loadMarketingContacts() {
    void loadMarketingCampaign();
    if (!marketingContactsListNode || !marketingEmptyNode) return;
    const query = String(marketingQueryNode?.value || "").trim();
    setMarketingStatus("Carregando contatos...", null);
    try {
      const { response, payload } = await apiRequest(
        `/admin/marketing-contacts?query=${encodeURIComponent(query)}&limit=${MARKETING_PAGE_SIZE}&offset=${marketingOffset}`,
      );
      if (!response.ok) {
        if (response.status === 401 || response.status === 403) setAuthenticatedView(false);
        setMarketingStatus(String(payload.detail || "Não foi possível carregar os contatos."), "error");
        return;
      }
      const items = Array.isArray(payload.items) ? payload.items : [];
      marketingTotal = Number(payload.total || 0);
      if (marketingTotalNode) marketingTotalNode.textContent = formatInteger(marketingTotal);
      renderMarketingContacts(items);
      updateMarketingPager();
      setMarketingStatus(
        `Contatos carregados: ${items.length} de ${marketingTotal}.`,
        "ok",
      );
    } catch (_error) {
      setMarketingStatus("Falha de rede ao carregar os contatos.", "error");
    }
  }

  function updateActiveUsersPager() {
    const currentPage = Math.floor(activeUsersOffset / ACTIVE_USERS_PAGE_SIZE) + 1;
    const totalPages = Math.max(1, Math.ceil(activeUsersTotal / ACTIVE_USERS_PAGE_SIZE));
    if (activeUsersPageLabelNode) {
      activeUsersPageLabelNode.textContent = `Página ${currentPage} de ${totalPages}`;
    }
    if (activeUsersPrevBtn) activeUsersPrevBtn.disabled = activeUsersOffset <= 0;
    if (activeUsersNextBtn) {
      activeUsersNextBtn.disabled = activeUsersOffset + ACTIVE_USERS_PAGE_SIZE >= activeUsersTotal;
    }
  }

  async function loadActiveUsers() {
    if (!activeUsersListNode || !activeUsersEmptyNode) return;
    const generation = ++activeUsersGeneration;
    const days = String(activeUsersPeriodNode?.value || "30");
    const identityType = String(activeUsersIdentityTypeNode?.value || "all");
    const prospectOnly = activeUsersProspectOnlyNode?.checked ? "true" : "false";
    const courseInterest = activeUsersCourseInterestNode?.value || "all";
    const courseId = activeUsersCourseIdNode?.value || "reforma";
    activeUsersListNode.replaceChildren();
    activeUsersSummaryNode?.replaceChildren();
    activeUsersEmptyNode.classList.add("hidden");
    setActiveUsersStatus("Carregando usuários ativos...", null);
    if (activeUsersRefreshBtn) activeUsersRefreshBtn.disabled = true;
    try {
      const { response, payload } = await apiRequest(
        `/admin/active-users?days=${encodeURIComponent(days)}&identity_type=${encodeURIComponent(identityType)}&prospect_only=${prospectOnly}&course_interest=${encodeURIComponent(courseInterest)}&course_id=${encodeURIComponent(courseId)}&limit=${ACTIVE_USERS_PAGE_SIZE}&offset=${activeUsersOffset}`,
      );
      if (generation !== activeUsersGeneration) return;
      if (!response.ok) {
        if (response.status === 401 || response.status === 403) setAuthenticatedView(false);
        setActiveUsersStatus(String(payload.detail || "Não foi possível carregar os usuários ativos."), "error");
        return;
      }
      if ((payload.course_id || "dcne") !== courseId) {
        setActiveUsersStatus("Os indicadores desta oferta ainda não estão disponíveis. Tente novamente mais tarde.", "error");
        return;
      }
      const items = Array.isArray(payload.items) ? payload.items : [];
      activeUsersTotal = Number(payload.total || 0);
      renderActiveUsersSummary(payload.summary || {});
      renderActiveUsers(items);
      updateActiveUsersPager();
      setActiveUsersStatus(`Usuários carregados: ${items.length} de ${activeUsersTotal}.`, "ok");
    } catch (_error) {
      if (generation === activeUsersGeneration) setActiveUsersStatus("Falha de rede ao carregar os usuários ativos.", "error");
    } finally {
      if (generation === activeUsersGeneration && activeUsersRefreshBtn) activeUsersRefreshBtn.disabled = false;
    }
  }

  function buildOrderCard(order) {
    const container = document.createElement("article");
    container.className = "order-card";
    container.dataset.customerEmail = String(order.customer_email || "");
    container.dataset.customerName = String(order.customer_name || "");
    container.dataset.planName = String(order.plan_name || "");
    const status = String(order.status || "");
    const isReleased = status.toUpperCase() === "RELEASED_FOR_USE";
    const isOpen = ["REQUESTED", "AWAITING_PAYMENT", "PENDING"].includes(status.toUpperCase());
    const hasUserReference =
      String(order.user_id || "").trim().length > 0 || String(order.customer_email || "").trim().length > 0;
    const canRelease = isOpen && hasUserReference;

    const head = document.createElement("div");
    head.className = "order-head";
    const titleBlock = document.createElement("div");
    titleBlock.appendChild(createTextElement("h3", "order-title", `Protocolo ${String(order.intent_id || "-")}`));
    titleBlock.appendChild(createTextElement("p", "order-meta", `Criado em ${formatDateTime(order.created_at)}`));
    head.appendChild(titleBlock);
    head.appendChild(createTextElement("span", badgeClass(status), mapStatusLabel(status)));
    container.appendChild(head);

    const grid = document.createElement("div");
    grid.className = "grid";
    appendLabeledParagraph(grid, "Plano", order.plan_name || "-");
    appendLabeledParagraph(grid, "Valor", formatPriceBRL(order.price_cents) + window.OfxPlanCommercial.suffix(order));
    const commercialTerms = window.OfxPlanCommercial.terms(order);
    if (commercialTerms) appendLabeledParagraph(grid, "Condições", commercialTerms);
    appendLabeledParagraph(grid, "Cliente", order.customer_name || "-");
    appendLabeledParagraph(grid, "E-mail", order.customer_email || "-");
    appendLabeledParagraph(grid, "WhatsApp", order.customer_whatsapp || "-");
    appendLabeledParagraph(grid, "CPF/CNPJ", order.customer_document || "Não informado");
    appendLabeledParagraph(grid, "Observações", order.customer_notes || "Não informadas");
    const notificationLabels = { sent: "Enviado", failed: "Falha — reenvio necessário", pending: "Envio pendente", sending: "Enviando" };
    appendLabeledParagraph(grid, "E-mails do pedido", status.toUpperCase() === "LOST"
      ? "Pedido encerrado — avisos desativados"
      : notificationLabels[order.receipt_status] || "Sem registro");
    if (isReleased) appendLabeledParagraph(grid, "E-mail de acesso", notificationLabels[order.notification_status] || "Sem registro");
    appendLabeledParagraph(grid, "User ID", order.user_id || "-");
    appendLabeledParagraph(grid, "Próximo passo", mapNextStepLabel(order.next_step));
    appendLabeledParagraph(grid, "Link atual", order.payment_link || "-");
    container.appendChild(grid);

    const actions = document.createElement("div");
    actions.className = "admin-actions";
    const inline = document.createElement("div");
    inline.className = "inline";
    const paymentInput = document.createElement("input");
    paymentInput.dataset.action = "payment-link-input";
    paymentInput.type = "url";
    paymentInput.placeholder = "https://pagamento.exemplo/link";
    paymentInput.value = String(order.payment_link || "");
    paymentInput.disabled = !isOpen;
    inline.appendChild(paymentInput);
    inline.appendChild(
      createActionButton("send-link", "intentId", order.intent_id, "Enviar link", { disabled: !isOpen }),
    );
    actions.appendChild(inline);

    const buttonRow = document.createElement("div");
    buttonRow.className = "pill-row";
    buttonRow.appendChild(
      createActionButton("release", "intentId", order.intent_id, "Liberar plano", {
        className: "ghost",
        disabled: !canRelease,
      }),
    );
    buttonRow.appendChild(
      createActionButton("history", "intentId", order.intent_id, "Ver histórico", { className: "ghost" }),
    );
    if (isOpen) {
      buttonRow.appendChild(createActionButton("lose", "intentId", order.intent_id, "Marcar como venda perdida", { className: "ghost" }));
    }
    if (isReleased) {
      buttonRow.appendChild(createActionButton("resend-access", "intentId", order.intent_id, "Reenviar e-mail de acesso", { className: "ghost" }));
    }
    if ((isOpen || isReleased) && order.receipt_status !== "sent") {
      buttonRow.appendChild(createActionButton("resend-receipts", "intentId", order.intent_id, "Reenviar avisos do pedido", { className: "ghost" }));
    }
    actions.appendChild(buttonRow);
    const history = document.createElement("div");
    history.className = "history hidden";
    history.dataset.role = "history";
    actions.appendChild(history);
    container.appendChild(actions);
    return container;
  }

  function renderOrders(items) {
    if (!ordersListNode || !emptyNode) return;
    ordersListNode.replaceChildren();
    if (!items.length) {
      emptyNode.classList.remove("hidden");
      return;
    }
    emptyNode.classList.add("hidden");
    items.forEach(function (order) {
      ordersListNode.appendChild(buildOrderCard(order));
    });
  }

  function renderUsers(items) {
    if (!usersListNode) return;
    usersListNode.replaceChildren();
    items.forEach(function (user) {
      const isAdmin = !!user.is_admin;
      const isActive = user.is_active !== false;
      const initialAccessPending = !!user.initial_access_pending;
      const isEmailVerified = String(user.email_verification_status || "verified") === "verified";
      const card = document.createElement("article");
      card.className = "order-card";
      const head = document.createElement("div");
      head.className = "order-head";
      const identity = document.createElement("div");
      identity.appendChild(createTextElement("h3", "order-title", user.name || "-"));
      identity.appendChild(createTextElement("p", "order-meta", user.email || "-"));
      head.appendChild(identity);
      const badges = document.createElement("div");
      badges.className = "pill-row";
      badges.appendChild(createTextElement("span", `badge ${isActive ? "released" : "awaiting"}`, isActive ? "Ativo" : "Inativo"));
      if (initialAccessPending) {
        badges.appendChild(createTextElement("span", "badge awaiting", "Primeiro acesso pendente"));
      }
      badges.appendChild(createTextElement("span", `badge ${isAdmin ? "released" : ""}`, isAdmin ? "Admin" : "Usuário"));
      badges.appendChild(
        createTextElement(
          "span",
          `badge ${isEmailVerified ? "released" : "awaiting"}`,
          isEmailVerified ? "E-mail confirmado" : "E-mail pendente",
        ),
      );
      head.appendChild(badges);
      card.appendChild(head);

      const grid = document.createElement("div");
      grid.className = "grid";
      appendLabeledParagraph(grid, "User ID", user.user_id || "-");
      appendLabeledParagraph(grid, "Criado", formatDateTime(user.created_at));
      appendLabeledParagraph(grid, "Atualizado", formatDateTime(user.updated_at));
      appendLabeledParagraph(grid, "Retornos registrados", Number(user.login_count || 0));
      appendLabeledParagraph(grid, "Login com senha", Number(user.local_login_count || 0));
      appendLabeledParagraph(grid, "Login com Google", Number(user.google_login_count || 0));
      appendLabeledParagraph(grid, "Último login", formatDateTime(user.last_login_at));
      card.appendChild(grid);

      const buttonRow = document.createElement("div");
      buttonRow.className = "pill-row";
      const roleButton = createActionButton(
        "toggle-role",
        "userId",
        user.user_id,
        isAdmin ? "Revogar admin" : "Promover a admin",
        { className: "ghost" },
      );
      roleButton.dataset.isAdmin = isAdmin ? "1" : "0";
      buttonRow.appendChild(roleButton);
      const statusButton = createActionButton(
        "toggle-status",
        "userId",
        user.user_id,
        initialAccessPending ? "Revogar primeiro acesso" : (isActive ? "Inativar usuário" : "Reativar usuário"),
        { className: "ghost" },
      );
      statusButton.dataset.isActive = isActive ? "1" : "0";
      statusButton.dataset.initialAccessPending = initialAccessPending ? "1" : "0";
      buttonRow.appendChild(statusButton);
      buttonRow.appendChild(
        createActionButton("user-login-history", "userId", user.user_id, "Ver histórico de logins", {
          className: "ghost",
        }),
      );
      buttonRow.appendChild(
        createActionButton("user-role-history", "userId", user.user_id, "Ver histórico de permissões", {
          className: "ghost",
        }),
      );
      card.appendChild(buttonRow);
      const loginHistory = document.createElement("div");
      loginHistory.className = "history hidden";
      loginHistory.dataset.role = "user-login-history";
      card.appendChild(loginHistory);
      const roleHistory = document.createElement("div");
      roleHistory.className = "history hidden";
      roleHistory.dataset.role = "user-role-history";
      card.appendChild(roleHistory);
      usersListNode.appendChild(card);
    });
  }

  function renderMarketingContacts(items) {
    if (!marketingContactsListNode || !marketingEmptyNode) return;
    marketingContactsListNode.replaceChildren();
    marketingEmptyNode.classList.toggle("hidden", items.length > 0);
    items.forEach(function (contact) {
      const isActive = contact.is_active !== false;
      const isEmailVerified = String(contact.email_verification_status || "verified") === "verified";
      const card = document.createElement("article");
      card.className = "order-card";

      const head = document.createElement("div");
      head.className = "order-head";
      const identity = document.createElement("div");
      identity.appendChild(createTextElement("h3", "order-title", contact.name || "-"));
      identity.appendChild(createTextElement("p", "order-meta", contact.email || "-"));
      head.appendChild(identity);
      const badges = document.createElement("div");
      badges.className = "pill-row";
      badges.appendChild(createTextElement("span", "badge released", "Consentimento ativo"));
      badges.appendChild(
        createTextElement(
          "span",
          `badge ${isActive ? "released" : "awaiting"}`,
          isActive ? "Usuário ativo" : "Usuário inativo",
        ),
      );
      badges.appendChild(
        createTextElement(
          "span",
          `badge ${isEmailVerified ? "released" : "awaiting"}`,
          isEmailVerified ? "E-mail confirmado" : "E-mail pendente",
        ),
      );
      head.appendChild(badges);
      card.appendChild(head);

      const grid = document.createElement("div");
      grid.className = "grid";
      appendLabeledParagraph(
        grid,
        "Consentimento registrado em",
        formatDateTime(contact.product_updates_opted_in_at),
      );
      appendLabeledParagraph(grid, "Cadastro criado em", formatDateTime(contact.created_at));
      card.appendChild(grid);
      marketingContactsListNode.appendChild(card);
    });
  }

  function formatActiveUserModels(items) {
    const models = Array.isArray(items) ? items : [];
    return models.length
      ? models.map(function (item) {
          return `${String(item.model || "Não identificado")} (${formatInteger(item.count)})`;
        }).join(", ")
      : "-";
  }

  function formatDownloadFormats(items) {
    const formats = Array.isArray(items) ? items : [];
    return formats.length
      ? formats.map(function (item) {
          return `${String(item.format || "-").toUpperCase()} (${formatInteger(item.count)})`;
        }).join(", ")
      : "Nenhum";
  }

  function renderActiveUsersSummary(summary) {
    if (!activeUsersSummaryNode) return;
    activeUsersSummaryNode.replaceChildren();
    appendMetricCard(activeUsersSummaryNode, "Pessoas listadas", formatInteger(summary.active_people), "conforme os filtros do período", "");
    appendMetricCard(activeUsersSummaryNode, "Cadastradas", formatInteger(summary.registered_people), "identificadas por conta", "clean");
    appendMetricCard(activeUsersSummaryNode, "Anônimas", formatInteger(summary.anonymous_people), "identificadas de forma protegida", "");
    appendMetricCard(activeUsersSummaryNode, "Páginas", formatInteger(summary.pages_total), "processadas no período", "");
    appendMetricCard(activeUsersSummaryNode, "Sucessos", formatInteger(summary.successes), "conversões concluídas", "clean");
    appendMetricCard(activeUsersSummaryNode, "Falhas", formatInteger(summary.failures), "conversões com falha", "failure");
    appendMetricCard(activeUsersSummaryNode, "Perfis quentes", formatInteger(summary.hot_prospects), "sem plano pago", "review");
    appendMetricCard(activeUsersSummaryNode, "Entraram no checkout", formatInteger(summary.checkout_people), "pessoas distintas", "");
    appendMetricCard(activeUsersSummaryNode, "Baixaram arquivo", formatInteger(summary.download_people), "pessoas distintas", "");
  }

  function renderActiveUsers(items) {
    if (!activeUsersListNode || !activeUsersEmptyNode) return;
    activeUsersListNode.replaceChildren();
    activeUsersEmptyNode.classList.toggle("hidden", items.length > 0);
    items.forEach(function (user) {
      const isRegistered = String(user.identity_type || "") === "registered";
      const canContact = !!user.marketing_contact_allowed;
      const card = document.createElement("article");
      card.className = "order-card";

      const head = document.createElement("div");
      head.className = "order-head";
      const identity = document.createElement("div");
      identity.appendChild(createTextElement("h3", "order-title", user.display_name || "-"));
      identity.appendChild(
        createTextElement(
          "p",
          "order-meta",
          user.email || user.identity_reference || "-",
        ),
      );
      head.appendChild(identity);
      const badges = document.createElement("div");
      badges.className = "pill-row";
      badges.appendChild(createTextElement("span", "badge", isRegistered ? "Cadastrada" : "Anônima"));
      if (Number(user.course_page_views) > 0) badges.appendChild(createTextElement("span", "badge", "Visitou a página da oferta"));
      if (Number(user.course_outbound_clicks) > 0) badges.appendChild(createTextElement("span", "badge released", "Clicou para ver a oferta"));
      badges.appendChild(
        createTextElement(
          "span",
          `badge ${String(user.purchase_profile || "") === "quente" ? "awaiting" : ""}`,
          `Perfil ${String(user.purchase_profile || "acompanhar")}`,
        ),
      );
      if (isRegistered) {
        badges.appendChild(
          createTextElement(
            "span",
            `badge ${canContact ? "released" : ""}`,
            canContact ? "Contato autorizado" : "Sem consentimento de marketing",
          ),
        );
      }
      head.appendChild(badges);
      card.appendChild(head);

      const grid = document.createElement("div");
      grid.className = "grid";
      appendLabeledParagraph(grid, "Plano", user.plan_code || "free");
      appendLabeledParagraph(grid, "Pontuação de compra", `${formatInteger(user.purchase_score)}/100`);
      appendLabeledParagraph(grid, "Conversões", formatInteger(user.conversions));
      appendLabeledParagraph(grid, "Páginas", formatInteger(user.pages));
      appendLabeledParagraph(grid, "Sucessos", formatInteger(user.successes));
      appendLabeledParagraph(grid, "Falhas", formatInteger(user.failures));
      appendLabeledParagraph(grid, "Dias com conversões", formatInteger(user.active_days));
      appendLabeledParagraph(grid, "Última conversão", formatDateTime(user.last_activity_at));
      appendLabeledParagraph(grid, "Modelos mais usados", formatActiveUserModels(user.top_models));
      appendLabeledParagraph(grid, "Downloads", `${formatInteger(user.downloads_total)} — ${formatDownloadFormats(user.download_formats)}`);
      appendLabeledParagraph(grid, "Visitas a planos", formatInteger(user.plans_page_views));
      appendLabeledParagraph(grid, "Cliques em plano", formatInteger(user.plan_cta_clicks));
      appendLabeledParagraph(grid, "Entradas no checkout", formatInteger(user.checkout_entries));
      appendLabeledParagraph(grid, "Visitas à página da oferta", formatInteger(user.course_page_views));
      appendLabeledParagraph(grid, "Última visita à página da oferta", formatDateTime(user.last_course_page_view_at));
      appendLabeledParagraph(grid, "Cliques para ver a oferta", formatInteger(user.course_outbound_clicks));
      appendLabeledParagraph(grid, "Último clique na oferta", formatDateTime(user.last_course_outbound_click_at));
      appendLabeledParagraph(grid, "Recorrente no conversor", user.is_returning ? "Sim" : "Não");
      card.appendChild(grid);
      appendLabeledParagraph(
        card,
        "Sinais",
        Array.isArray(user.purchase_reasons) ? user.purchase_reasons.join("; ") : "-",
      );
      activeUsersListNode.appendChild(card);
    });
  }

  const pendingOrderActions = new Set();

  function orderRecipient(button) {
    const card = button.closest(".order-card");
    return `${card?.dataset.customerName || "Cliente"} — ${card?.dataset.customerEmail || "E-mail não informado"}\nPlano: ${card?.dataset.planName || "-"}`;
  }

  async function sendPaymentLink(intentId, paymentLink, button) {
    if (pendingOrderActions.has(intentId)) return;
    const link = String(paymentLink || "").trim();
    if (!link) {
      setStatus("Informe o link de pagamento.", "error");
      return;
    }
    if (!window.confirm(`Enviar o link de pagamento para ${orderRecipient(button)}?`)) return;
    pendingOrderActions.add(intentId);
    button.disabled = true;
    setStatus("Enviando link de pagamento...", null);
    try {
      const { response, payload } = await apiRequest(`/admin/checkout/intents/${encodeURIComponent(intentId)}/payment-link`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ payment_link: link }),
      });
      if (!response.ok) {
        setStatus(String(payload.detail || "Não foi possível salvar o link de pagamento."), "error");
        return;
      }
      setStatus("Link enviado e pedido atualizado.", "ok");
      await loadOrders();
    } catch (_error) {
      setStatus("Falha de rede ao enviar link.", "error");
    } finally {
      pendingOrderActions.delete(intentId);
      button.disabled = false;
    }
  }

  async function loseOrder(intentId, button) {
    if (pendingOrderActions.has(intentId)) return;
    if (!window.confirm(`Marcar como venda perdida o pedido de ${orderRecipient(button)}?\nO pedido será encerrado e não permitirá novos envios de link nem liberação do plano.\nUma cobrança externa já enviada precisa ser cancelada no provedor de pagamento.`)) return;
    pendingOrderActions.add(intentId);
    button.disabled = true;
    setStatus("Encerrando pedido...", null);
    try {
      const { response, payload } = await apiRequest(`/admin/checkout/intents/${encodeURIComponent(intentId)}/lose`, { method: "POST" });
      if (!response.ok) {
        setStatus(String(payload.detail || "Não foi possível encerrar o pedido."), "error");
        return;
      }
      await loadOrders();
      setStatus("Pedido encerrado como venda perdida.", "ok");
    } catch (_error) {
      setStatus("Falha de rede ao encerrar pedido.", "error");
    } finally {
      pendingOrderActions.delete(intentId);
      button.disabled = false;
    }
  }

  async function releaseOrder(intentId) {
    try {
      const preview = await apiRequest(`/admin/checkout/intents/${encodeURIComponent(intentId)}/release-preview`);
      if (!preview.response.ok) throw new Error("preview-failed");
      if (preview.payload.account_suspended || preview.payload.account_mismatch) {
        setStatus("Revise a conta vinculada: há suspensão ou divergência de e-mail.", "error");
        return;
      }
      const createAccount = !preview.payload.account_exists;
      const action = createAccount
        ? "Será criada uma conta de cliente e enviado um link para definir a primeira senha."
        : "O plano será vinculado à conta existente e o cliente receberá as orientações de acesso.";
      if (!window.confirm(`Confirmar o pagamento e liberar o plano para ${preview.payload.customer_email}? ${action}`)) return;
      setStatus("Liberando plano...", null);
      const { response, payload } = await apiRequest(`/admin/checkout/intents/${encodeURIComponent(intentId)}/release`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ create_account: createAccount }),
      });
      if (!response.ok) {
        setStatus(String(payload.detail || "Não foi possível liberar o plano."), "error");
        return;
      }
      if (payload.notification_status !== "sent") {
        if (filterNode) filterNode.value = "released";
        if (queryNode) queryNode.value = intentId;
        ordersOffset = 0;
      }
      await loadOrders();
      setStatus(payload.notification_status === "sent"
        ? "Plano liberado e e-mail de acesso enviado."
        : "Plano liberado. O e-mail de acesso precisa de reenvio; use o botão no pedido.",
        payload.notification_status === "sent" ? "ok" : "error");
    } catch (_error) {
      setStatus("Falha de rede ao liberar plano.", "error");
    }
  }

  async function loadOrderHistory(intentId, historyNode) {
    if (!historyNode) return;
    historyNode.classList.remove("hidden");
    setHistoryMessage(historyNode, "Carregando histórico...");
    try {
      const { response, payload } = await apiRequest(
        `/admin/checkout/intents/${encodeURIComponent(intentId)}/history?limit=20`,
      );
      if (!response.ok) {
        setHistoryMessage(historyNode, String(payload.detail || "Falha ao carregar histórico."));
        return;
      }
      const items = Array.isArray(payload.items) ? payload.items : [];
      if (!items.length) {
        setHistoryMessage(historyNode, "Nenhum evento registrado.");
        return;
      }
      historyNode.replaceChildren();
      items.forEach(function (item) {
        const when = formatDateTime(item.created_at);
        const who = String(item.actor_kind || "system");
        const message = String(item.event_message || item.event_type || "-");
        appendHistoryLine(historyNode, when, `[${who}] ${message}`);
      });
    } catch (_error) {
      setHistoryMessage(historyNode, "Falha de rede ao carregar histórico.");
    }
  }

  async function toggleUserRole(userId, currentIsAdmin) {
    const targetState = !currentIsAdmin;
    setUsersStatus(targetState ? "Promovendo usuário..." : "Revogando acesso admin...", null);
    try {
      const { response, payload } = await apiRequest("/admin/users/role", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ user_id: userId, is_admin: targetState }),
      });
      if (!response.ok) {
        setUsersStatus(String(payload.detail || "Não foi possível atualizar o acesso."), "error");
        return;
      }
      setUsersStatus("Acesso atualizado.", "ok");
      await loadUsers();
    } catch (_error) {
      setUsersStatus("Falha de rede ao atualizar acesso.", "error");
    }
  }

  async function toggleUserStatus(userId, currentIsActive, initialAccessPending) {
    const targetState = initialAccessPending ? false : !currentIsActive;
    const confirmation = initialAccessPending
      ? "Revogar o primeiro acesso deste usuário? Os links já enviados serão invalidados. Para autorizar novamente, reenvie o primeiro acesso pelo pedido."
      : "Inativar este usuário? As sessões atuais serão encerradas e novos acessos serão bloqueados.";
    if (
      !targetState &&
      !window.confirm(confirmation)
    ) {
      return;
    }
    setUsersStatus(targetState ? "Reativando usuário..." : "Inativando usuário...", null);
    try {
      const { response, payload } = await apiRequest("/admin/users/status", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ user_id: userId, is_active: targetState }),
      });
      if (!response.ok) {
        setUsersStatus(String(payload.detail || "Não foi possível atualizar o status do usuário."), "error");
        return;
      }
      setUsersStatus(targetState ? "Usuário reativado." : "Usuário inativado.", "ok");
      await loadUsers();
    } catch (_error) {
      setUsersStatus("Falha de rede ao atualizar o status do usuário.", "error");
    }
  }

  async function loadUserRoleHistory(userId, historyNode) {
    if (!historyNode) return;
    historyNode.classList.remove("hidden");
    setHistoryMessage(historyNode, "Carregando histórico de permissões...");
    try {
      const { response, payload } = await apiRequest(
        `/admin/users/${encodeURIComponent(userId)}/history?limit=20`,
      );
      if (!response.ok) {
        setHistoryMessage(historyNode, String(payload.detail || "Falha ao carregar histórico de permissões."));
        return;
      }
      const items = Array.isArray(payload.items) ? payload.items : [];
      if (!items.length) {
        setHistoryMessage(historyNode, "Nenhuma alteração de permissão registrada.");
        return;
      }
      historyNode.replaceChildren();
      items.forEach(function (item) {
        const when = formatDateTime(item.created_at);
        const actor = String(item.actor_email || item.actor_user_id || "sistema");
        const label = String(item.new_is_admin ? "Promovido para admin" : "Revogado admin");
        appendHistoryLine(historyNode, when, `${label} por ${actor}`);
      });
    } catch (_error) {
      setHistoryMessage(historyNode, "Falha de rede ao carregar histórico de permissões.");
    }
  }

  async function loadUserLoginHistory(userId, historyNode) {
    if (!historyNode) return;
    historyNode.classList.remove("hidden");
    setHistoryMessage(historyNode, "Carregando histórico de logins...");
    try {
      const { response, payload } = await apiRequest(
        `/admin/users/${encodeURIComponent(userId)}/login-history?limit=20`,
      );
      if (!response.ok) {
        setHistoryMessage(historyNode, String(payload.detail || "Falha ao carregar histórico de logins."));
        return;
      }
      const items = Array.isArray(payload.items) ? payload.items : [];
      if (!items.length) {
        setHistoryMessage(historyNode, "Nenhum retorno registrado desde o início do monitoramento.");
        return;
      }
      historyNode.replaceChildren();
      items.forEach(function (item) {
        const when = formatDateTime(item.created_at);
        const method = String(item.auth_method || "") === "google_oauth" ? "Google" : "Senha";
        appendHistoryLine(historyNode, when, `via ${method}`);
      });
    } catch (_error) {
      setHistoryMessage(historyNode, "Falha de rede ao carregar histórico de logins.");
    }
  }

  if (loginForm) {
    loginForm.addEventListener("submit", async function (event) {
      event.preventDefault();
      if (!loginBtn) return;
      loginBtn.disabled = true;
      setStatus("Entrando...", null);
      try {
        const formData = new FormData(loginForm);
        const email = String(formData.get("email") || "").trim();
        const password = String(formData.get("password") || "").trim();
        const response = await fetch(`${resolveApiBase()}/admin/auth/login`, {
          method: "POST",
          headers: { "content-type": "application/json" },
          credentials: "include",
          body: JSON.stringify({ email: email, password: password }),
        });
        const payload = await response.json().catch(function () {
          return {};
        });
        if (!response.ok) {
          setStatus(String(payload.detail || "Login admin inválido."), "error");
          return;
        }
        setAuthenticatedView(true);
        setStatus("Login admin realizado.", "ok");
        await loadDashboard();
      } catch (_error) {
        setStatus("Falha de rede no login admin.", "error");
      } finally {
        loginBtn.disabled = false;
      }
    });
  }

  adminSectionButtons.forEach(function (button) {
    button.addEventListener("click", function () {
      const section = String(button.dataset.adminSection || "dashboard");
      setActiveAdminSection(section);
      if (section === "dashboard") {
        void loadDashboard();
      } else if (section === "orders") {
        void loadOrders();
      } else if (section === "users") {
        void loadUsers();
      } else if (section === "active-users") {
        void loadActiveUsers();
      } else if (section === "marketing") {
        void loadMarketingContacts();
      }
    });
  });

  if (dashboardRefreshBtn) {
    dashboardRefreshBtn.addEventListener("click", function () {
      void loadDashboard();
    });
  }

  if (dashboardDetailsBtn) {
    dashboardDetailsBtn.addEventListener("click", function () { void loadDashboardDetails(); });
  }

  if (dashboardCourseSource) dashboardCourseSource.addEventListener("change", renderCourseFunnel);
  if (dashboardCourseId) dashboardCourseId.addEventListener("change", function () { void loadDashboard(); });
  if (dashboardCourseVisitorsBtn) dashboardCourseVisitorsBtn.addEventListener("click", function () {
    if (activeUsersPeriodNode) activeUsersPeriodNode.value = dashboardPeriodNode?.value || "30";
    if (activeUsersIdentityTypeNode) activeUsersIdentityTypeNode.value = dashboardIdentityTypeNode?.value || "all";
    if (activeUsersProspectOnlyNode) activeUsersProspectOnlyNode.checked = false;
    if (activeUsersCourseInterestNode) activeUsersCourseInterestNode.value = "visited";
    if (activeUsersCourseIdNode) activeUsersCourseIdNode.value = dashboardCourseId?.value || "reforma";
    activeUsersOffset = 0;
    setActiveAdminSection("active-users");
    void loadActiveUsers();
  });

  if (dashboardAttentionExportBtn) {
    dashboardAttentionExportBtn.addEventListener("click", function () {
      void downloadAttentionExport(true);
    });
  }

  if (dashboardPeriodNode) {
    dashboardPeriodNode.addEventListener("change", function () {
      void loadDashboard();
    });
  }

  if (dashboardIdentityTypeNode) {
    dashboardIdentityTypeNode.addEventListener("change", function () {
      void loadDashboard();
    });
  }

  if (refreshBtn) {
    refreshBtn.addEventListener("click", function () {
      void loadOrders();
    });
  }

  if (usersRefreshBtn) {
    usersRefreshBtn.addEventListener("click", function () {
      usersOffset = 0;
      void loadUsers();
    });
  }

  if (marketingRefreshBtn) {
    marketingRefreshBtn.addEventListener("click", function () {
      marketingOffset = 0;
      void loadMarketingContacts();
    });
  }

  if (activeUsersRefreshBtn) {
    activeUsersRefreshBtn.addEventListener("click", function () {
      activeUsersOffset = 0;
      void loadActiveUsers();
    });
  }

  [activeUsersPeriodNode, activeUsersIdentityTypeNode, activeUsersProspectOnlyNode, activeUsersCourseInterestNode, activeUsersCourseIdNode].forEach(function (node) {
    if (!node) return;
    node.addEventListener("change", function () {
      activeUsersOffset = 0;
      void loadActiveUsers();
    });
  });

  if (filterNode) {
    filterNode.addEventListener("change", function () {
      ordersOffset = 0;
      void loadOrders();
    });
  }

  if (queryNode) {
    queryNode.addEventListener("change", function () {
      ordersOffset = 0;
      void loadOrders();
    });
  }

  if (usersQueryNode) {
    usersQueryNode.addEventListener("change", function () {
      usersOffset = 0;
      void loadUsers();
    });
  }

  if (usersFilterNode) {
    usersFilterNode.addEventListener("change", function () {
      usersOffset = 0;
      void loadUsers();
    });
  }


  if (marketingQueryNode) {
    marketingQueryNode.addEventListener("change", function () {
      marketingOffset = 0;
      void loadMarketingContacts();
    });
  }

  if (prevBtn) {
    prevBtn.addEventListener("click", function () {
      if (ordersOffset <= 0) return;
      ordersOffset = Math.max(0, ordersOffset - ORDER_PAGE_SIZE);
      void loadOrders();
    });
  }

  if (nextBtn) {
    nextBtn.addEventListener("click", function () {
      if (ordersOffset + ORDER_PAGE_SIZE >= ordersTotal) return;
      ordersOffset += ORDER_PAGE_SIZE;
      void loadOrders();
    });
  }


  if (marketingPrevBtn) {
    marketingPrevBtn.addEventListener("click", function () {
      if (marketingOffset <= 0) return;
      marketingOffset = Math.max(0, marketingOffset - MARKETING_PAGE_SIZE);
      void loadMarketingContacts();
    });
  }

  if (marketingNextBtn) {
    marketingNextBtn.addEventListener("click", function () {
      if (marketingOffset + MARKETING_PAGE_SIZE >= marketingTotal) return;
      marketingOffset += MARKETING_PAGE_SIZE;
      void loadMarketingContacts();
    });
  }

  if (activeUsersPrevBtn) {
    activeUsersPrevBtn.addEventListener("click", function () {
      if (activeUsersOffset <= 0) return;
      activeUsersOffset = Math.max(0, activeUsersOffset - ACTIVE_USERS_PAGE_SIZE);
      void loadActiveUsers();
    });
  }

  if (activeUsersNextBtn) {
    activeUsersNextBtn.addEventListener("click", function () {
      if (activeUsersOffset + ACTIVE_USERS_PAGE_SIZE >= activeUsersTotal) return;
      activeUsersOffset += ACTIVE_USERS_PAGE_SIZE;
      void loadActiveUsers();
    });
  }

  if (logoutBtn) {
    logoutBtn.addEventListener("click", async function () {
      try {
        await fetch(`${resolveApiBase()}/auth/session/logout`, {
          method: "POST",
          credentials: "include",
        });
      } catch (_error) {
      }
      setAuthenticatedView(false);
      setStatus("Sessão encerrada.", "ok");
      setDashboardStatus("", null);
      setUsersStatus("", null);
      setMarketingStatus("", null);
      setActiveUsersStatus("", null);
      if (dashboardSummaryNode) dashboardSummaryNode.replaceChildren();
      courseFunnel = [];
      if (dashboardCourseNode) dashboardCourseNode.replaceChildren();
      if (dashboardFeedbackNode) dashboardFeedbackNode.replaceChildren();
      if (dashboardDailyChartNode) dashboardDailyChartNode.replaceChildren();
      if (dashboardIdentitiesNode) dashboardIdentitiesNode.replaceChildren();
      if (dashboardTopErrorsNode) dashboardTopErrorsNode.replaceChildren();
      if (dashboardRecentAttentionNode) dashboardRecentAttentionNode.replaceChildren();
      if (dashboardHeavyUsersNode) dashboardHeavyUsersNode.replaceChildren();
      if (dashboardReturningHeavyUsersNode) dashboardReturningHeavyUsersNode.replaceChildren();
      if (dashboardOcrHeavyUsersNode) dashboardOcrHeavyUsersNode.replaceChildren();
      if (dashboardDocumentTypesNode) dashboardDocumentTypesNode.replaceChildren();
      if (dashboardStatementPeriodsNode) dashboardStatementPeriodsNode.replaceChildren();
      if (dashboardPdfDocumentsNode) dashboardPdfDocumentsNode.replaceChildren();
      if (dashboardCheckoutFunnelNode) dashboardCheckoutFunnelNode.replaceChildren();
      if (dashboardCommercialInterestNode) dashboardCommercialInterestNode.replaceChildren();
      if (dashboardProductsNode) dashboardProductsNode.replaceChildren();
      if (dashboardProductsBreakdownNode) dashboardProductsBreakdownNode.replaceChildren();
      if (activeUsersSummaryNode) activeUsersSummaryNode.replaceChildren();
      if (activeUsersListNode) activeUsersListNode.replaceChildren();
      if (ordersListNode) ordersListNode.replaceChildren();
      if (usersListNode) usersListNode.replaceChildren();
      if (marketingContactsListNode) marketingContactsListNode.replaceChildren();
      if (marketingTotalNode) marketingTotalNode.textContent = "0";
    });
  }

  if (ordersListNode) {
    ordersListNode.addEventListener("click", function (event) {
      const target = event.target;
      if (!(target instanceof HTMLButtonElement)) return;
      const action = String(target.dataset.action || "");
      const intentId = String(target.dataset.intentId || "").trim();
      if (!action || !intentId) return;
      if (target.disabled || pendingOrderActions.has(intentId)) return;
      if (action === "lose") {
        void loseOrder(intentId, target);
        return;
      }
      if (action === "release") {
        void releaseOrder(intentId);
        return;
      }
      if (action === "send-link") {
        const wrapper = target.closest(".admin-actions");
        const input = wrapper ? wrapper.querySelector("input[data-action='payment-link-input']") : null;
        const paymentLink = input instanceof HTMLInputElement ? input.value : "";
        void sendPaymentLink(intentId, paymentLink, target);
        return;
      }
      if (action === "history") {
        const wrapper = target.closest(".admin-actions");
        const historyNode = wrapper ? wrapper.querySelector("[data-role='history']") : null;
        if (historyNode instanceof HTMLElement) {
          void loadOrderHistory(intentId, historyNode);
        }
      }
    });
  }

  if (usersListNode) {
    usersListNode.addEventListener("click", function (event) {
      const target = event.target;
      if (!(target instanceof HTMLButtonElement)) return;
      const action = String(target.dataset.action || "");
      const userId = String(target.dataset.userId || "").trim();
      if (!userId) return;
      if (action === "toggle-role") {
        const currentIsAdmin = String(target.dataset.isAdmin || "") === "1";
        void toggleUserRole(userId, currentIsAdmin);
        return;
      }
      if (action === "toggle-status") {
        const currentIsActive = String(target.dataset.isActive || "") === "1";
        void toggleUserStatus(userId, currentIsActive, target.dataset.initialAccessPending === "1");
        return;
      }
      if (action === "user-role-history") {
        const wrapper = target.closest(".order-card");
        const historyNode = wrapper ? wrapper.querySelector("[data-role='user-role-history']") : null;
        if (historyNode instanceof HTMLElement) {
          void loadUserRoleHistory(userId, historyNode);
        }
        return;
      }
      if (action === "user-login-history") {
        const wrapper = target.closest(".order-card");
        const historyNode = wrapper ? wrapper.querySelector("[data-role='user-login-history']") : null;
        if (historyNode instanceof HTMLElement) {
          void loadUserLoginHistory(userId, historyNode);
        }
      }
    });
  }

  setAuthenticatedView(false);
  updatePager();
  void verifyAdminSession();
  document.addEventListener("click", async function (event) {
    const button = event.target.closest?.("button[data-action]");
    if (!button || !["resend-access", "resend-receipts"].includes(button.dataset.action)) return;
    const access = button.dataset.action === "resend-access";
    if (access && !window.confirm("Reenviar o acesso? Para contas com primeiro acesso pendente, o link anterior será invalidado.")) return;
    button.disabled = true;
    try {
      for (const kind of (access ? ["release"] : ["admin_receipt", "customer_receipt"])) {
        const { response } = await apiRequest(`/admin/checkout/intents/${encodeURIComponent(button.dataset.intentId)}/resend-notification?kind=${kind}`, { method: "POST" });
        if (!response.ok) throw new Error("resend-failed");
      }
      await loadOrders();
      setStatus("Tentativa de envio concluída. Confira o resultado no pedido.", "ok");
    } catch (_error) {
      setStatus("Não foi possível reenviar. Confira o pedido e tente novamente.", "error");
    } finally {
      button.disabled = false;
    }
  });
})();
