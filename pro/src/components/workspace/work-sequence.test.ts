import { act, renderHook, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { createMockWorkspaceRepository } from "@/data/mock-workspace-repository";
import { useWorkspaceController } from "./use-workspace-controller";

async function setup() {
  const repository = createMockWorkspaceRepository({ latencyMs: 0 });
  const batch = await repository.getBatch("batch-setembro-2026");
  const ids = batch.conversions
    .slice(0, 2)
    .map((item) => item.id)
    .reverse();
  for (const item of batch.conversions) item.status = "READY";
  repository.getBatch = vi.fn().mockResolvedValue(batch);
  const hook = renderHook(() =>
    useWorkspaceController(
      batch.id,
      repository,
      ids[0],
      "/review",
      0,
      () => "/work-review",
      ids,
    ),
  );
  await waitFor(() => expect(hook.result.current.loadState).toBe("READY"));
  return { ...hook, repository, ids };
}

describe("sequência entre documentos", () => {
  it("aguarda a gravação antes da confirmação e respeita a ordem selecionada", async () => {
    const { result, repository, ids } = await setup();
    let finish!: () => void;
    const save = vi.spyOn(repository, "saveTransactions").mockImplementation(
      () =>
        new Promise<void>((resolve) => {
          finish = resolve;
        }),
    );
    const review = vi
      .spyOn(repository, "markReviewed")
      .mockResolvedValue(undefined);
    act(() =>
      result.current.updateField(
        result.current.activeConversion!.transactions[0].id,
        "description",
        "Revisão pendente",
      ),
    );
    let confirmation!: Promise<void>;
    act(() => {
      confirmation = result.current.markReviewed();
    });
    await waitFor(() => expect(save).toHaveBeenCalledOnce());
    expect(review).not.toHaveBeenCalled();
    expect(result.current.activeConversion!.id).toBe(ids[0]);
    await act(async () => {
      finish();
      await confirmation;
    });
    expect(review).toHaveBeenCalledWith(ids[0], undefined);
    expect(result.current.activeConversion!.id).toBe(ids[1]);
  });

  it("não confirma nem avança quando o salvamento falha; retry conserva a edição", async () => {
    const { result, repository, ids } = await setup();
    const save = vi
      .spyOn(repository, "saveTransactions")
      .mockRejectedValueOnce(new Error("Conflito de versão"))
      .mockResolvedValue(undefined);
    const review = vi
      .spyOn(repository, "markReviewed")
      .mockResolvedValue(undefined);
    act(() =>
      result.current.updateField(
        result.current.activeConversion!.transactions[0].id,
        "description",
        "Correção preservada",
      ),
    );
    await act(async () => result.current.markReviewed());
    expect(result.current.activeConversion!.id).toBe(ids[0]);
    expect(review).not.toHaveBeenCalled();
    expect(result.current.activeConversion!.transactions[0].description).toBe(
      "Correção preservada",
    );
    await act(async () => result.current.markReviewed());
    expect(save).toHaveBeenCalledTimes(2);
    expect(result.current.activeConversion!.id).toBe(ids[1]);
  });

  it("conserva o documento ativo quando a confirmação da versão é recusada", async () => {
    const { result, repository, ids } = await setup();
    vi.spyOn(repository, "markReviewed").mockRejectedValue(
      new Error("Versão alterada em outra sessão"),
    );
    await act(async () => result.current.markReviewed());
    expect(result.current.activeConversion!.id).toBe(ids[0]);
    expect(result.current.actionError).toContain("outra sessão");
  });

  it("também aguarda a gravação ao navegar sem confirmar", async () => {
    const { result, repository, ids } = await setup();
    let finish!: () => void;
    vi.spyOn(repository, "saveTransactions").mockImplementation(
      () =>
        new Promise<void>((resolve) => {
          finish = resolve;
        }),
    );
    act(() =>
      result.current.updateField(
        result.current.activeConversion!.transactions[0].id,
        "description",
        "Antes de navegar",
      ),
    );
    let navigation: void | Promise<void>;
    act(() => {
      navigation = result.current.selectConversion(ids[1]);
    });
    expect(result.current.activeConversion!.id).toBe(ids[0]);
    await act(async () => {
      finish();
      await navigation;
    });
    expect(result.current.activeConversion!.id).toBe(ids[1]);
  });
});
