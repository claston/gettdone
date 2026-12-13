import { expect, it } from "vitest";
import { reviewReturnTo } from "./review-return";

it("preserves only converter filters", () => {
  expect(
    reviewReturnTo(
      "/conversions?view=files&client=c1&period=p1&cursor=next&token=secret",
    ),
  ).toBe("/conversions?view=files&client=c1&period=p1&cursor=next");
});
it.each([
  undefined,
  "/documents?client=client_a",
  "/financial/client_abc",
  "/demo/financial/multiple",
  "/works/work_abc123",
  "/client-review/client_abc",
  "/dashboard",
  "/account",
  "https://evil.test/conversions",
  "//evil.test/conversions",
  "javascript:alert(1)",
])(
  "does not restore retired workflows or external destinations: %s",
  (target) => {
    expect(reviewReturnTo(target)).toBe("/conversions?view=batches");
  },
);
