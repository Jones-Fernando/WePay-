import { act, useEffect } from "react";
import { createRoot, type Root } from "test-renderer";
import { router, useSegments } from "expo-router";
import { UsuarioProvider, useUsuario } from "./UsuarioContext";

let sessionLoading: boolean | undefined;
let sessionLoadingAtRedirect: boolean | undefined;

jest.mock("expo-router", () => ({
  router: { replace: jest.fn() },
  useSegments: jest.fn(),
}));

jest.mock("@/services/apiConfig", () => ({
  API_ENABLED: false,
}));

jest.mock("@/services/authSession", () => ({
  clearSessionTokens: jest.fn(),
  getAccessToken: jest.fn(),
  getRefreshToken: jest.fn(),
  refreshAccessToken: jest.fn(),
  saveSessionTokens: jest.fn(),
  subscribeSessionExpired: jest.fn(() => jest.fn()),
}));

jest.mock("@/services/api", () => ({
  ApiError: class ApiError extends Error {},
  authApi: {
    login: jest.fn(),
    logout: jest.fn(),
    me: jest.fn(),
  },
}));

jest.mock("@/services/pushNotifications", () => ({
  limparTokenPushSalvo: jest.fn(),
  obterTokenPushSalvo: jest.fn(),
}));

function SessionLoadingProbe() {
  const { carregando } = useUsuario();
  useEffect(() => {
    sessionLoading = carregando;
  }, [carregando]);
  return null;
}

describe("UsuarioProvider public routes", () => {
  let root: Root | undefined;

  beforeEach(() => {
    sessionLoading = undefined;
    sessionLoadingAtRedirect = undefined;
    (router.replace as jest.Mock).mockReset();
    (router.replace as jest.Mock).mockImplementation(() => {
      sessionLoadingAtRedirect = sessionLoading;
    });
  });

  afterEach(async () => {
    if (root) {
      await act(async () => root?.unmount());
      root = undefined;
    }
  });

  async function mountAt(segment: string) {
    (useSegments as jest.Mock).mockReturnValue([segment]);
    root = createRoot();

    await act(async () => {
      root?.render(
        <UsuarioProvider>
          <SessionLoadingProbe />
        </UsuarioProvider>,
      );
    });
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 10));
    });
  }

  it.each(["privacidade", "termos-de-uso"])(
    "does not redirect unauthenticated users from %s",
    async (segment) => {
      await mountAt(segment);

      expect(sessionLoading).toBe(false);
      expect(router.replace).not.toHaveBeenCalledWith("/(auth)/login");
    },
  );

  it("redirects an unauthenticated user from a protected route after loading", async () => {
    await mountAt("despesas-pessoais");

    expect(sessionLoading).toBe(false);
    expect(router.replace).toHaveBeenCalledWith("/(auth)/login");
    expect(sessionLoadingAtRedirect).toBe(false);
  });
});
