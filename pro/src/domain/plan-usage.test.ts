import { expect, it } from "vitest";
import { planUsage } from "./plan-usage";

it.each([
  ["pages", 150, 127, "23 de 150 páginas"],
  ["conversion", 5, 0, "5 de 5 conversões"],
  ["document_conversion", 1, 1, "0 de 1 conversão"],
  ["pages", 1, 0, "1 de 1 página"],
  ["pages", 0, 0, "0 de 0 páginas"],
])("formats the actual quota for %s", (mode, limit, remaining, label) => {
  expect(
    planUsage({
      quota_mode: mode as string,
      quota_limit: limit as number,
      quota_remaining: remaining as number,
    })?.label,
  ).toBe(label);
});

it.each([
  {},
  { quota_mode: "unknown", quota_limit: 5, quota_remaining: 1 },
  { quota_mode: "pages", quota_limit: 5, quota_remaining: -1 },
  { quota_mode: "pages", quota_limit: 5, quota_remaining: 6 },
  { quota_mode: "pages", quota_limit: Infinity, quota_remaining: 1 },
])(
  "does not invent consumption from incomplete or invalid quota data",
  (user) => {
    expect(planUsage(user)).toBeNull();
  },
);
