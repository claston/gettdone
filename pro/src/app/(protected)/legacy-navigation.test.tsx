import { beforeEach, expect, it, vi } from "vitest";
import Dashboard from "./(app)/dashboard/page";
import Documents from "./(app)/documents/page";
import Clients from "./(app)/clients/page";
import { redirect } from "next/navigation";
import ClientReview from "./client-review/[clientId]/page";
import Periods from "./(app)/periods/page";
import Works from "./(app)/works/page";

vi.mock("next/navigation", () => ({ redirect: vi.fn() }));
beforeEach(() => vi.clearAllMocks());

it("retires the old client review and internal organization screens", async () => {
  await ClientReview({ params: Promise.resolve({ clientId: "client_a" }) });
  expect(redirect).toHaveBeenLastCalledWith("/central?client=client_a&tab=all");
  Periods();
  expect(redirect).toHaveBeenLastCalledWith("/central");
  Works();
  expect(redirect).toHaveBeenLastCalledWith("/central");
});

it("routes the old client menu to the current financial area", async () => {
  Clients();
  expect(redirect).toHaveBeenLastCalledWith("/central?area=finance");
  await Dashboard({ searchParams: Promise.resolve({ month: "2026-11" }) });
  expect(redirect).toHaveBeenLastCalledWith(
    "/central?area=finance&from=2026-11&until=2026-11",
  );
});

it("keeps the client context when opening an old documents bookmark", async () => {
  await Documents({
    searchParams: Promise.resolve({ client: "client-a", view: "files" }),
  });
  expect(redirect).toHaveBeenCalledWith("/central?tab=all&client=client-a");
});
