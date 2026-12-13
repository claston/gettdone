import { beforeEach, expect, it, vi } from "vitest";
import Dashboard from "./(app)/dashboard/page";
import Documents from "./(app)/documents/page";
import Clients from "./(app)/clients/page";
import { redirect } from "next/navigation";

vi.mock("next/navigation", () => ({ redirect: vi.fn() }));
beforeEach(() => vi.clearAllMocks());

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
