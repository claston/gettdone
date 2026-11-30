import { afterEach, expect, it, vi } from "vitest";

afterEach(() => {
  vi.unstubAllEnvs();
  vi.resetModules();
});
it("mantém V2 desligado por padrão e exige consulta real habilitada", async () => {
  vi.stubEnv("PRO_V2_PREVIEW_ENABLED", "");
  vi.stubEnv("PRO_FINANCIAL_CENTER_ENABLED", "true");
  vi.stubEnv("NEXT_PUBLIC_API_URL", "/");
  vi.resetModules();
  expect((await import("./product-visibility")).proV2PreviewEnabled).toBe(
    false,
  );
  vi.stubEnv("PRO_V2_PREVIEW_ENABLED", "true");
  vi.stubEnv("PRO_FINANCIAL_CENTER_ENABLED", "false");
  vi.resetModules();
  expect((await import("./product-visibility")).proV2PreviewEnabled).toBe(
    false,
  );
  vi.stubEnv("PRO_FINANCIAL_CENTER_ENABLED", "true");
  vi.resetModules();
  expect((await import("./product-visibility")).proV2PreviewEnabled).toBe(true);
});
