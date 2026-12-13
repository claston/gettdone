import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { expireProSession, forgetProSession } from "@/data/pro-session-cache";

import { ProSessionGate, useProSession } from "./pro-session-gate";
import type { ProUser } from "@/data/pro-auth-service";

afterEach(() => forgetProSession());

describe("ProSessionGate", () => {
  it("does not redraw the review when a usage refresh returns unchanged data", async () => {
    const user = {
      user_id: "usage",
      name: "Teste",
      email: "test@example.test",
      quota_remaining: 100,
    };
    const authService = {
      currentUser: vi.fn().mockImplementation(async () => ({ ...user })),
      login: vi.fn(),
      logout: vi.fn(),
    };
    const redraw = vi.fn();
    let refresh!: () => Promise<void>;
    function Review() {
      refresh = useProSession().refreshUser;
      redraw();
      return <span>Revisão aberta</span>;
    }
    render(
      <ProSessionGate authService={authService}>
        <Review />
      </ProSessionGate>,
    );
    await screen.findByText("Revisão aberta");
    const initial = redraw.mock.calls.length;
    await act(() => refresh());
    expect(authService.currentUser).toHaveBeenCalledTimes(2);
    expect(redraw).toHaveBeenCalledTimes(initial);
  });

  it("refreshes account usage without unmounting the workspace", async () => {
    const user = {
      user_id: "usage",
      name: "Teste",
      email: "test@example.test",
      quota_remaining: 100,
    };
    const authService = {
      currentUser: vi
        .fn()
        .mockResolvedValueOnce(user)
        .mockResolvedValue({ ...user, quota_remaining: 97 }),
      login: vi.fn(),
      logout: vi.fn(),
    };
    function Usage() {
      const { user, refreshUser } = useProSession();
      return (
        <>
          <input aria-label="Rascunho" defaultValue="Revisão em andamento" />
          <span>Disponível: {user.quota_remaining}</span>
          <button onClick={() => void refreshUser()}>Atualizar</button>
        </>
      );
    }
    render(
      <ProSessionGate authService={authService}>
        <Usage />
      </ProSessionGate>,
    );
    await screen.findByText("Disponível: 100");
    const draft = screen.getByLabelText("Rascunho");
    fireEvent.change(draft, { target: { value: "Alteração local" } });
    fireEvent.click(screen.getByRole("button", { name: "Atualizar" }));
    await screen.findByText("Disponível: 97");
    expect(screen.getByLabelText("Rascunho")).toBe(draft);
    expect(draft).toHaveValue("Alteração local");
  });

  it("does not restore a signed-out session when a usage request finishes late", async () => {
    const user = {
      user_id: "usage",
      name: "Teste",
      email: "test@example.test",
    };
    let finish!: (user: ProUser) => void;
    const authService = {
      currentUser: vi
        .fn()
        .mockResolvedValueOnce(user)
        .mockReturnValue(
          new Promise<ProUser>((resolve) => {
            finish = resolve;
          }),
        ),
      login: vi.fn(),
      logout: vi.fn().mockResolvedValue(undefined),
    };
    function Usage() {
      const { refreshUser, logout } = useProSession();
      return (
        <>
          <button onClick={() => void refreshUser()}>Atualizar</button>
          <button onClick={() => void logout()}>Sair</button>
        </>
      );
    }
    render(
      <ProSessionGate authService={authService}>
        <Usage />
      </ProSessionGate>,
    );
    fireEvent.click(await screen.findByRole("button", { name: "Atualizar" }));
    fireEvent.click(screen.getByRole("button", { name: "Sair" }));
    await screen.findByRole("heading", { name: "Entre no OFX Simples PRO" });
    await act(async () => finish(user));
    expect(
      screen.getByRole("heading", { name: "Entre no OFX Simples PRO" }),
    ).toBeVisible();
    expect(
      screen.queryByRole("button", { name: "Atualizar" }),
    ).not.toBeInTheDocument();
  });
  it("encerra a visualização protegida quando a renovação confirma uma sessão expirada", async () => {
    const authService = {
      currentUser: vi.fn().mockResolvedValue({
        user_id: "usr-1",
        name: "Canário",
        email: "canario@example.com",
      }),
      login: vi.fn(),
      logout: vi.fn(),
    };
    render(
      <ProSessionGate authService={authService}>
        <div>Dados da sessão</div>
      </ProSessionGate>,
    );
    await screen.findByText("Dados da sessão");
    act(() => expireProSession());
    expect(
      screen.getByRole("heading", { name: "Entre no OFX Simples PRO" }),
    ).toBeInTheDocument();
    expect(screen.queryByText("Dados da sessão")).not.toBeInTheDocument();
  });
  it("solicita login quando o visitante ainda é anônimo", async () => {
    const authService = {
      currentUser: vi.fn().mockResolvedValue(null),
      login: vi.fn(),
      logout: vi.fn(),
    };

    render(
      <ProSessionGate authService={authService}>
        <div>Upload autenticado</div>
      </ProSessionGate>,
    );

    expect(
      await screen.findByRole("heading", { name: "Entre no OFX Simples PRO" }),
    ).toBeInTheDocument();
    expect(screen.queryByText("Upload autenticado")).not.toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Esqueci minha senha" }),
    ).toHaveAttribute(
      "href",
      "https://www.ofxsimples.com.br/esqueci-senha.html",
    );
  });

  it("libera o upload depois que o backend cria a sessão HttpOnly", async () => {
    const authService = {
      currentUser: vi.fn().mockResolvedValue(null),
      login: vi.fn().mockResolvedValue({
        user_id: "usr-1",
        name: "Usuário Canário",
        email: "canario@example.com",
        plan_code: "paid",
      }),
      logout: vi.fn(),
    };

    render(
      <ProSessionGate authService={authService}>
        <div>Upload autenticado</div>
      </ProSessionGate>,
    );
    await screen.findByRole("heading", { name: "Entre no OFX Simples PRO" });

    fireEvent.change(screen.getByLabelText("E-mail"), {
      target: { value: "canario@example.com" },
    });
    fireEvent.change(screen.getByLabelText("Senha"), {
      target: { value: "senha-segura" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Entrar" }));

    await waitFor(() =>
      expect(authService.login).toHaveBeenCalledWith(
        "canario@example.com",
        "senha-segura",
      ),
    );
    expect(await screen.findByText("Upload autenticado")).toBeInTheDocument();
  });
});
