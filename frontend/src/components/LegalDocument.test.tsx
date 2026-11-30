import { act } from "react";
import { createRoot, type Root } from "test-renderer";
import { CoresPorTema } from "@/constants/Cores";
import LegalDocument from "./LegalDocument";

jest.mock("expo-router", () => ({
  Link: "Link",
}));

jest.mock("@/hooks/useAppTheme", () => ({
  useAppTheme: () => ({
    fundo: "#F5FBF7",
    fundoElevado: "#FFFFFF",
    texto: "#0B3B33",
    textoSuave: "#6B8F86",
    textoSecundario: "#12483F",
    textoSecundarioSuave: "#46685F",
    principal: "#00C896",
    textoSobrePrincipal: "#0B3B33",
    textoPositivo: "#00A17A",
    textoPositivoSuave: "#087A5C",
    borda: "#E1EEE8",
    bordaDestaque: "#C9EFE1",
    superficieVerde: "#E8F9F2",
  }),
}));

jest.mock("react-native", () => ({
  Pressable: "Pressable",
  ScrollView: "ScrollView",
  StyleSheet: {
    create: (styles: object) => styles,
    hairlineWidth: 1,
  },
  Text: "Text",
  View: "View",
  useWindowDimensions: () => ({ width: 900, height: 900 }),
}));

function relativeLuminance(color: string) {
  const [red, green, blue] = color
    .slice(1)
    .match(/.{2}/g)!
    .map((channel) => parseInt(channel, 16) / 255)
    .map((channel) =>
      channel <= 0.04045
        ? channel / 12.92
        : ((channel + 0.055) / 1.055) ** 2.4,
    );
  return 0.2126 * red + 0.7152 * green + 0.0722 * blue;
}

function contrastRatio(foreground: string, background: string) {
  const foregroundLuminance = relativeLuminance(foreground);
  const backgroundLuminance = relativeLuminance(background);
  return (
    (Math.max(foregroundLuminance, backgroundLuminance) + 0.05) /
    (Math.min(foregroundLuminance, backgroundLuminance) + 0.05)
  );
}

describe("LegalDocument", () => {
  let root: Root | undefined;

  afterEach(async () => {
    if (root) {
      await act(async () => root?.unmount());
      root = undefined;
    }
  });

  async function renderDocument(document: "privacidade" | "termos-de-uso") {
    const currentRoot = createRoot();
    root = currentRoot;
    await act(async () => {
      currentRoot.render(<LegalDocument document={document} />);
    });
    return currentRoot;
  }

  it("renders accurate privacy facts and links to both documents", async () => {
    const currentRoot = await renderDocument("privacidade");
    const renderedText = JSON.stringify(currentRoot.container.toJSON());
    const links = currentRoot.container.queryAll(
      (instance) => instance.type === "Link" && instance.props.href,
    );

    expect(renderedText).toContain("Política de Privacidade");
    expect(renderedText).toContain("Google Gemini");
    expect(renderedText).toContain("Gmail API");
    expect(renderedText).toContain("não acessa conteúdo de caixas postais Gmail");
    expect(renderedText).toContain("portabilidade");
    expect(renderedText).toContain("Atualmente, o Resend");
    expect(renderedText).toContain("SMTP é uma alternativa");
    expect(renderedText).toContain("requisitos de Uso Limitado");
    expect(renderedText).toContain("não serão vendidos nem usados para publicidade");
    expect(renderedText).toContain("token do dispositivo");
    expect(renderedText).toContain("não formalizou prazos específicos de retenção");
    expect(renderedText).not.toMatch(
      /Informações a confirmar pelo responsável|precisa ser confirmado|\[Seu nome completo\]|Instruções para o responsável|não está comprovado que|idade mínima.*não está definida/iu,
    );
    expect(links.map((link) => link.props.href)).toContain(
      "mailto:wepayfinanceapp@gmail.com",
    );
    expect(links.map((link) => link.props.href)).toEqual([
      "/",
      "/privacidade",
      "/termos-de-uso",
      "mailto:wepayfinanceapp@gmail.com",
      "/privacidade",
      "/termos-de-uso",
    ]);
    expect(
      currentRoot.container.queryAll(
        (instance) =>
          instance.type === "Pressable" &&
          instance.props.accessibilityLabel ===
            "Enviar e-mail para wepayfinanceapp@gmail.com",
      ),
    ).toHaveLength(1);
    expect(
      currentRoot.container.queryAll(
        (instance) =>
          instance.type === "Text" &&
          instance.props.accessibilityRole === "header" &&
          instance.props["aria-level"] === 1,
      ),
    ).toHaveLength(1);
    expect(
      currentRoot.container.queryAll(
        (instance) =>
          instance.type === "Text" &&
          instance.props.accessibilityRole === "header" &&
          instance.props["aria-level"] === 2,
      ).length,
    ).toBeGreaterThan(0);
    expect(
      currentRoot.container.queryAll(
        (instance) =>
          instance.type === "View" &&
          instance.props.accessibilityRole === "navigation" &&
          instance.props.accessibilityLabel === "Documentos legais",
      ),
    ).toHaveLength(2);
    expect(
      currentRoot.container.queryAll(
        (instance) =>
          instance.type === "Pressable" &&
          instance.props.accessibilityRole === "link" &&
          instance.props.accessibilityLabel === "WePay, voltar ao início",
      ),
    ).toHaveLength(1);
    expect(renderedText).toContain("Documentos legais");
  });

  it("renders terms without owner-facing notes", async () => {
    const currentRoot = await renderDocument("termos-de-uso");
    const renderedText = JSON.stringify(currentRoot.container.toJSON());

    expect(renderedText).toContain("Termos de Uso");
    expect(renderedText).toContain("A pessoa deve revisá-lo antes de salvar");
    expect(renderedText).toContain("legislação brasileira aplicável");
    expect(renderedText).not.toMatch(
      /Informações a confirmar pelo responsável|precisa ser confirmad[ao]|\[Seu nome completo\]|Instruções para o responsável|não está comprovado que|idade mínima.*não está definida/iu,
    );
    expect(
      currentRoot.container.queryAll(
        (instance) =>
          instance.type === "Link" &&
          instance.props.href === "mailto:wepayfinanceapp@gmail.com",
      ),
    ).toHaveLength(1);
  });

  it("uses AA-contrast semantic colors on legal-page surfaces in both themes", () => {
    for (const palette of Object.values(CoresPorTema)) {
      const legalSurfaces = [
        palette.fundo,
        palette.fundoElevado,
        palette.superficieVerde,
      ];
      const smallTextColors = [
        palette.textoPositivoSuave,
        palette.textoSecundarioSuave,
      ];

      for (const foreground of smallTextColors) {
        for (const background of legalSurfaces) {
          expect(contrastRatio(foreground, background)).toBeGreaterThanOrEqual(
            4.5,
          );
        }
      }
    }
  });
});
