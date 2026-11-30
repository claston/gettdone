// Internal acceptance builds can still exercise the preserved legacy screens.
// Public PRO builds hide these screens; this flag never grants API permissions.
export const legacyOrganizationVisible =
  process.env.PRO_INTERNAL_LEGACY_ORGANIZATION_UI === "true";

// Server-only opt-in. This exposes synthetic demos, never financial permissions.
export const financialCenterDemoVisible =
  process.env.PRO_FINANCIAL_CENTER_DEMO === "true";

// Visibility only; backend and persisted canonical controls authorize every read.
export const financialCenterVisible =
  process.env.PRO_FINANCIAL_CENTER_ENABLED === "true" &&
  Boolean(process.env.NEXT_PUBLIC_API_URL?.trim());

// Isolated preview only. Presentation opt-in; never changes ingestion or access.
export const proV2PreviewEnabled =
  process.env.PRO_V2_PREVIEW_ENABLED === "true" && financialCenterVisible;
