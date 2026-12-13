import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import StandardLayout from "./layout";

vi.mock("next/navigation", () => ({ usePathname: () => "/conversions" }));

vi.mock("@/components/e3/central-shell", () => ({
  CentralShell: ({ children }: { children: React.ReactNode }) => (
    <div data-testid="central-shell">{children}</div>
  ),
}));

describe("StandardLayout", () => {
  it("mantém o shell dentro da sessão compartilhada com a revisão", () => {
    render(
      <StandardLayout>
        <span>Conteúdo real</span>
      </StandardLayout>,
    );

    expect(screen.getByTestId("central-shell")).toContainElement(
      screen.getByText("Conteúdo real"),
    );
    expect(screen.getByText("Conteúdo real")).toBeInTheDocument();
  });
});
