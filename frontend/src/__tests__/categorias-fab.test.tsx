import { act } from "react";
import { createRoot, type Root } from "test-renderer";
import CategoriasScreen from "../app/(main)/categorias";

jest.mock("react-native", () => ({
  ActivityIndicator: "ActivityIndicator",
  Modal: "Modal",
  SafeAreaView: "SafeAreaView",
  ScrollView: "ScrollView",
  StyleSheet: { create: (styles: object) => styles },
  Text: "Text",
  TextInput: "TextInput",
  TouchableOpacity: "TouchableOpacity",
  View: "View",
}));

jest.mock("expo-router", () => ({
  router: { back: jest.fn() },
  useFocusEffect: jest.fn(),
}));

jest.mock("@/services/api", () => ({
  categoriasApi: {
    listar: jest.fn(),
    criar: jest.fn(),
    atualizar: jest.fn(),
    deletar: jest.fn(),
  },
}));

jest.mock("@/services/feedback", () => ({
  Alert: { alert: jest.fn() },
}));

jest.mock("@/components/IconeCategoria", () => ({
  IconeCategoria: "IconeCategoria",
}));

jest.mock("@/hooks/useAppTheme", () => ({
  useAppTheme: () =>
    jest.requireActual<typeof import("@/constants/Cores")>(
      "@/constants/Cores",
    ).Cores,
}));

jest.mock("@/hooks/useFieldFocus", () => ({
  useFieldFocus: () => ({
    focusedField: null,
    focusHandlers: () => ({}),
  }),
}));

describe("botão flutuante de categorias", () => {
  let root: Root;

  beforeEach(async () => {
    root = createRoot({ textComponentTypes: ["Text"] });
    await act(async () => {
      root.render(<CategoriasScreen />);
    });
  });

  afterEach(async () => {
    await act(async () => root.unmount());
  });

  it("places the add-category action in the lower-right corner", () => {
    const addButton = root.container.queryAll(
      (instance) =>
        instance.type === "TouchableOpacity"
        && instance.props.accessibilityLabel === "Adicionar categoria",
    )[0];

    expect(addButton).toBeTruthy();
    expect(addButton.props.style).toMatchObject({
      position: "absolute",
      bottom: 20,
      right: 20,
      zIndex: 10,
    });
    expect(addButton.props.style).not.toHaveProperty("top");
  });

  it("opens the existing category creation form", () => {
    const addButton = root.container.queryAll(
      (instance) =>
        instance.type === "TouchableOpacity"
        && instance.props.accessibilityLabel === "Adicionar categoria",
    )[0];

    act(() => addButton.props.onPress());

    const modal = root.container.queryAll(
      (instance) => instance.type === "Modal",
    )[0];
    expect(modal.props.visible).toBe(true);
    expect(
      root.container.queryAll(
        (instance) =>
          instance.type === "Text"
          && instance.children.includes("Nova categoria"),
      ),
    ).toHaveLength(1);
  });
});
