import { act } from "react";
import { createRoot, type Root } from "test-renderer";
import SaldosGrupo from "../app/(main)/group/saldos";

jest.mock("react-native", () => ({
  ActivityIndicator: "ActivityIndicator",
  SafeAreaView: "SafeAreaView",
  ScrollView: "ScrollView",
  StatusBar: "StatusBar",
  StyleSheet: { create: (styles: object) => styles },
  Text: "Text",
  TouchableOpacity: "TouchableOpacity",
  View: "View",
}));

jest.mock("expo-router", () => ({
  router: { back: jest.fn(), push: jest.fn() },
  useFocusEffect: jest.fn(),
  useLocalSearchParams: () => ({}),
}));

jest.mock("expo-clipboard", () => ({
  setStringAsync: jest.fn(),
}));

jest.mock("@/services/api", () => ({
  notificacoesApi: { cobrar: jest.fn() },
  saldosApi: { obter: jest.fn() },
}));

jest.mock("@/contexts/UsuarioContext", () => ({
  useUsuario: () => ({ usuario: null }),
}));

jest.mock("@/services/feedback", () => ({
  Alert: { alert: jest.fn() },
}));

jest.mock("@/hooks/useAppTheme", () => ({
  useAppTheme: () =>
    jest.requireActual<typeof import("@/constants/Cores")>(
      "@/constants/Cores",
    ).Cores,
  useAppThemeScheme: () => "light",
}));

describe("tipografia de Saldos e Acertos", () => {
  let root: Root;

  beforeEach(async () => {
    root = createRoot({ textComponentTypes: ["Text"] });
    await act(async () => {
      root.render(<SaldosGrupo />);
    });
  });

  afterEach(async () => {
    await act(async () => root.unmount());
  });

  it("uses the app's sans-serif family for all visible text", () => {
    const textNodes = root.container.queryAll(
      (instance) => instance.type === "Text",
    );

    expect(textNodes.length).toBeGreaterThan(0);
    for (const textNode of textNodes) {
      expect(textNode.props.style).toMatchObject({
        fontFamily: "sans-serif",
      });
    }
  });

  it("avoids extra-bold text weights", () => {
    const textNodes = root.container.queryAll(
      (instance) => instance.type === "Text",
    );

    for (const textNode of textNodes) {
      expect(textNode.props.style).not.toHaveProperty("fontWeight", "800");
    }
  });
});
