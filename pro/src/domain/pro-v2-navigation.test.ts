import { describe, expect, it } from "vitest";
import {
  financialQuery,
  financialRequest,
  companyFromLocation,
  companyFinancialUrl,
} from "./pro-v2-navigation";

describe("contexto financeiro V2", () => {
  it("preserva o recorte autorizado e remove parâmetros estranhos", () => {
    const query = financialQuery(
      "month=2026-04&accounts=acc_a,acc_b&day=2026-04-02&pending=true&source=move_a&next=https://outside.test",
    );
    expect(query.toString()).toBe(
      "month=2026-04&accounts=acc_a%2Cacc_b&day=2026-04-02&pending=true&source=move_a",
    );
    expect(financialRequest(query)).toBe(
      "limit=50&month=2026-04&account=acc_a&account=acc_b&day=2&pending=true",
    );
  });
  it("não reaproveita dia inválido, contas repetidas ou identificações de outro módulo", () => {
    expect(
      financialRequest(
        financialQuery("month=2026-04&day=2026-05-01&accounts=acc_a,acc_a"),
      ),
    ).toBe("limit=50&month=2026-04&account=acc_a");
    expect(
      companyFromLocation("/financial/client_abc", new URLSearchParams()),
    ).toBe("client_abc");
    expect(
      companyFromLocation(
        "/documents",
        new URLSearchParams("client=unassigned"),
      ),
    ).toBeNull();
    expect(
      companyFromLocation(
        "/conversions",
        new URLSearchParams("client=client_abc"),
      ),
    ).toBeNull();
  });
  it("troca de empresa recupera somente o recorte dela, sem origem aberta", () => {
    expect(
      companyFinancialUrl(
        "client_b",
        "month=2026-03&accounts=acc_b&source=move_b",
      ),
    ).toBe("/financial/client_b?month=2026-03&accounts=acc_b");
    expect(companyFinancialUrl("client_c")).toBe("/financial/client_c");
  });
});
