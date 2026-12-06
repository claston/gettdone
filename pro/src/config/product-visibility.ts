// Internal acceptance builds can still exercise the preserved legacy screens.
// Public PRO builds hide these screens; this flag never grants API permissions.
export const legacyOrganizationVisible =
  process.env.PRO_INTERNAL_LEGACY_ORGANIZATION_UI === "true";

// Retired experiment. Keep its code as reference, but do not expose it through
// old deployment flags now that /central is the E3 document/finance experience.
export const financialCenterDemoVisible = false;

// Visibility only; backend and persisted canonical controls authorize every read.
export const financialCenterVisible =
  process.env.PRO_FINANCIAL_CENTER_ENABLED === "true" &&
  Boolean(process.env.NEXT_PUBLIC_API_URL?.trim());
