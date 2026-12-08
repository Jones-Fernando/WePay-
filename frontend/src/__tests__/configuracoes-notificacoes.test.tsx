import { act } from "react";
import { createRoot, type Root, type TestInstance } from "test-renderer";
import { router } from "expo-router";
import { useUsuario } from "@/contexts/UsuarioContext";
import { usePreferencias } from "@/contexts/PreferenciasContext";
import { authApi } from "@/services/api";
import Configuracoes from "../app/(main)/configuracoes";

jest.mock("react-native", () => ({
  ActivityIndicator: "ActivityIndicator",
  Modal: "Modal",
  SafeAreaView: "SafeAreaView",
  ScrollView: "ScrollView",
  StyleSheet: { create: (styles: object) => styles },
  Switch: "Switch",
  Text: "Text",
  TextInput: "TextInput",
  TouchableOpacity: "TouchableOpacity",
  View: "View",
}));

jest.mock("expo-router", () => ({
  Link: "Link",
  router: {
    back: jest.fn(),
    push: jest.fn(),
    replace: jest.fn(),
  },
}));

jest.mock("@/contexts/UsuarioContext", () => ({
  useUsuario: jest.fn(),
}));

jest.mock("@/contexts/PreferenciasContext", () => ({
  usePreferencias: jest.fn(),
}));

jest.mock("@/services/api", () => ({
  authApi: { excluirConta: jest.fn() },
}));

jest.mock("@/services/feedback", () => ({
  Alert: { alert: jest.fn() },
}));

jest.mock("@/components/external-link", () => ({
  ExternalLink: "Text",
}));

jest.mock("@/hooks/useAppTheme", () => ({
  useAppTheme: () =>
    jest.requireActual<typeof import("@/constants/Cores")>(
      "@/constants/Cores",
    ).Cores,
}));

function textContent(instance: TestInstance): string {
  return instance.children
    .map((child) =>
      typeof child === "string" ? child : textContent(child),
    )
    .join("");
}

const logoutConta = jest.fn(async (_revogarNoServidor?: boolean) => {});

describe("controles de notificações nas Configurações", () => {
  let root: Root | undefined;
  const atualizar = jest.fn();

  beforeEach(() => {
    jest.clearAllMocks();
    jest.mocked(useUsuario).mockReturnValue({
      usuario: null,
      carregando: false,
      erroRestauracao: null,
      restaurarSessao: jest.fn(async () => {}),
      login: jest.fn(async () => {}),
      logout: logoutConta,
      atualizarPerfil: jest.fn(),
      atualizarSaldoTotal: jest.fn(),
    });
    jest.mocked(usePreferencias).mockReturnValue({
      preferencias: {
        notificacoes: true,
        som: false,
        despesas: true,
        cobrancas: false,
        tema: "Sistema",
      },
      carregando: false,
      atualizar,
    });
  });

  afterEach(async () => {
    if (root) {
      await act(async () => root?.unmount());
      root = undefined;
    }
  });

  it("maps each switch to its own notification preference", async () => {
    const currentRoot = createRoot({ textComponentTypes: ["Text"] });
    root = currentRoot;
    await act(async () => {
      currentRoot.render(<Configuracoes />);
    });

    const switches = currentRoot.container.queryAll(
      (instance) => instance.type === "Switch",
    );
    expect(switches.map((item) => item.props.value)).toEqual([
      true,
      false,
      true,
      false,
    ]);

    act(() => {
      switches[0].props.onValueChange(false);
      switches[1].props.onValueChange(true);
      switches[2].props.onValueChange(false);
      switches[3].props.onValueChange(true);
    });

    expect(atualizar.mock.calls).toEqual([
      [{ despesas: false }],
      [{ cobrancas: true }],
      [{ notificacoes: false }],
      [{ som: true }],
    ]);
  });

  it("disables notification switches while preferences are loading", async () => {
    jest.mocked(usePreferencias).mockReturnValue({
      preferencias: {
        notificacoes: false,
        som: true,
        despesas: false,
        cobrancas: true,
        tema: "Sistema",
      },
      carregando: true,
      atualizar,
    });

    const currentRoot = createRoot({ textComponentTypes: ["Text"] });
    root = currentRoot;
    await act(async () => {
      currentRoot.render(<Configuracoes />);
    });

    const switches = currentRoot.container.queryAll(
      (instance) => instance.type === "Switch",
    );
    expect(switches).toHaveLength(4);
    expect(switches.every((item) => item.props.disabled)).toBe(true);
  });

  it("opens the account deletion modal from the delete button", async () => {
    const currentRoot = createRoot({ textComponentTypes: ["Text"] });
    root = currentRoot;
    await act(async () => {
      currentRoot.render(<Configuracoes />);
    });

    const deleteButton = currentRoot.container.queryAll(
      (instance) =>
        instance.type === "TouchableOpacity"
        && textContent(instance).startsWith("Excluir minha conta"),
    )[0];
    expect(deleteButton).toBeTruthy();

    act(() => deleteButton.props.onPress());

    const modals = currentRoot.container.queryAll(
      (instance) => instance.type === "Modal",
    );
    expect(modals.map((modal) => modal.props.visible)).toEqual([false, true]);
  });

  it("keeps the session and deletion modal open when the current password is wrong", async () => {
    jest.mocked(authApi.excluirConta).mockRejectedValue(
      new Error("Senha incorreta. Tente novamente."),
    );
    const currentRoot = createRoot({ textComponentTypes: ["Text"] });
    root = currentRoot;
    await act(async () => {
      currentRoot.render(<Configuracoes />);
    });

    const deleteButton = currentRoot.container.queryAll(
      (instance) =>
        instance.type === "TouchableOpacity"
        && textContent(instance).startsWith("Excluir minha conta"),
    )[0];
    act(() => deleteButton.props.onPress());

    const passwordInput = currentRoot.container.queryAll(
      (instance) =>
        instance.type === "TextInput"
        && instance.props.placeholder === "Senha atual",
    )[0];
    act(() => passwordInput.props.onChangeText("errada"));

    const confirmButton = currentRoot.container.queryAll(
      (instance) =>
        instance.type === "TouchableOpacity"
        && textContent(instance) === "Excluir conta",
    )[0];
    await act(async () => {
      await confirmButton.props.onPress();
    });

    expect(
      currentRoot.container.queryAll((instance) => instance.type === "Modal")
        .map((modal) => modal.props.visible),
    ).toEqual([false, true]);
    expect(
      currentRoot.container.queryAll(
        (instance) =>
          instance.type === "Text"
          && textContent(instance) === "Senha incorreta. Tente novamente.",
      ),
    ).toHaveLength(1);
    expect(logoutConta).not.toHaveBeenCalled();
    expect(router.replace).not.toHaveBeenCalled();
  });

  it("clears the session and redirects only after account deletion succeeds", async () => {
    jest.mocked(authApi.excluirConta).mockResolvedValue({
      status: "sucesso",
    });
    const currentRoot = createRoot({ textComponentTypes: ["Text"] });
    root = currentRoot;
    await act(async () => {
      currentRoot.render(<Configuracoes />);
    });

    const deleteButton = currentRoot.container.queryAll(
      (instance) =>
        instance.type === "TouchableOpacity"
        && textContent(instance).startsWith("Excluir minha conta"),
    )[0];
    act(() => deleteButton.props.onPress());

    const passwordInput = currentRoot.container.queryAll(
      (instance) =>
        instance.type === "TextInput"
        && instance.props.placeholder === "Senha atual",
    )[0];
    act(() => passwordInput.props.onChangeText("SenhaCorreta123!"));

    const confirmButton = currentRoot.container.queryAll(
      (instance) =>
        instance.type === "TouchableOpacity"
        && textContent(instance) === "Excluir conta",
    )[0];
    await act(async () => {
      await confirmButton.props.onPress();
    });

    expect(logoutConta).toHaveBeenCalledWith(false);
    expect(router.replace).toHaveBeenCalledWith("/(auth)/login");
  });
});
