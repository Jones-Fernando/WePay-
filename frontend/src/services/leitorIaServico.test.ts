import {
  getAccessToken,
  refreshAccessToken,
} from "@/services/authSession";
import { Platform } from "react-native";
import {
  lerReciboComIa,
} from "@/services/leitorIaServico";
import { TAMANHO_MAXIMO_IMAGEM_RECIBO } from "@/services/imagemRecibo";

jest.mock("@/services/authSession", () => ({
  getAccessToken: jest.fn(),
  refreshAccessToken: jest.fn(),
}));

class XMLHttpRequestDouble {
  static instances: XMLHttpRequestDouble[] = [];

  timeout = 0;
  status = 0;
  responseText = "";
  onload: (() => void) | null = null;
  onerror: (() => void) | null = null;
  ontimeout: (() => void) | null = null;
  body: unknown;
  open = jest.fn();
  setRequestHeader = jest.fn();
  send = jest.fn((body: unknown) => {
    this.body = body;
  });

  constructor() {
    XMLHttpRequestDouble.instances.push(this);
  }
}

class FormDataDouble {
  append = jest.fn();
}

describe("lerReciboComIa", () => {
  const platformOriginal = Platform.OS;
  const formDataOriginal = globalThis.FormData;

  beforeEach(() => {
    XMLHttpRequestDouble.instances = [];
    jest.mocked(getAccessToken).mockResolvedValue("access-token");
    jest.mocked(refreshAccessToken).mockResolvedValue(null);
    Object.defineProperty(Platform, "OS", {
      configurable: true,
      value: "ios",
    });
    Object.defineProperty(globalThis, "XMLHttpRequest", {
      configurable: true,
      value: XMLHttpRequestDouble,
    });
    Object.defineProperty(globalThis, "FormData", {
      configurable: true,
      value: FormDataDouble,
    });
  });

  afterEach(() => {
    Object.defineProperty(Platform, "OS", {
      configurable: true,
      value: platformOriginal,
    });
    Object.defineProperty(globalThis, "FormData", {
      configurable: true,
      value: formDataOriginal,
    });
  });

  it("sends a real File in the web multipart without overriding its boundary", async () => {
    Object.defineProperty(Platform, "OS", {
      configurable: true,
      value: "web",
    });
    Object.defineProperty(globalThis, "FormData", {
      configurable: true,
      value: formDataOriginal,
    });

    const arquivo = new File(
      [new Uint8Array([0xff, 0xd8, 0xff])],
      "recibo.jpg",
      { type: "image/jpeg" },
    );
    const requisicao = lerReciboComIa({
      uri: "blob:https://wepay.example/receipt",
      fileName: arquivo.name,
      mimeType: arquivo.type,
      file: arquivo,
      fileSize: arquivo.size,
    }, "pessoal");
    await Promise.resolve();
    await Promise.resolve();
    await Promise.resolve();

    const xhr = XMLHttpRequestDouble.instances[0];
    expect(xhr.open).toHaveBeenCalledWith(
      "POST",
      expect.stringMatching(/\/recibos\/ler$/),
    );
    expect(xhr.setRequestHeader).toHaveBeenCalledWith(
      "Authorization",
      "Bearer access-token",
    );
    expect(xhr.setRequestHeader).not.toHaveBeenCalledWith(
      "Content-Type",
      expect.anything(),
    );
    expect(xhr.body).toBeInstanceOf(FormData);
    expect((xhr.body as FormData).get("tipo_categoria")).toBe("pessoal");
    expect((xhr.body as FormData).get("imagem")).toBeInstanceOf(File);
    expect(((xhr.body as FormData).get("imagem") as File).name).toBe("recibo.jpg");

    xhr.status = 200;
    xhr.responseText = JSON.stringify({ data: { estabelecimento: "Mercado" } });
    xhr.onload?.();
    await expect(requisicao).resolves.toEqual({ estabelecimento: "Mercado" });
  });

  it.each(["android", "ios"] as const)(
    "preserves the native React Native file descriptor on %s",
    async (platform) => {
      Object.defineProperty(Platform, "OS", {
        configurable: true,
        value: platform,
      });

      const requisicao = lerReciboComIa({
        uri: "file:///receipt.png",
        fileName: "receipt.png",
        fileSize: 64,
        mimeType: "image/png",
      }, "grupo");
      await Promise.resolve();

      const xhr = XMLHttpRequestDouble.instances[0];
      expect(xhr.body).toBeInstanceOf(FormDataDouble);
      expect((xhr.body as FormDataDouble).append).toHaveBeenCalledWith(
        "imagem",
        {
          uri: "file:///receipt.png",
          name: "receipt.png",
          type: "image/png",
        },
      );
      expect((xhr.body as FormDataDouble).append).toHaveBeenCalledWith(
        "tipo_categoria",
        "grupo",
      );
      expect(xhr.setRequestHeader).toHaveBeenCalledWith(
        "Authorization",
        "Bearer access-token",
      );

      xhr.status = 200;
      xhr.responseText = JSON.stringify({ data: {} });
      xhr.onload?.();
      await expect(requisicao).resolves.toEqual({});
    },
  );

  it("rejects unsupported image formats before opening an upload", async () => {
    await expect(lerReciboComIa({
      uri: "file:///receipt.gif",
      fileName: "receipt.gif",
      mimeType: "image/gif",
    })).rejects.toThrow("Formato inválido");

    expect(XMLHttpRequestDouble.instances).toHaveLength(0);
  });

  it("rejects native images above 8 MiB before opening an upload", async () => {
    await expect(lerReciboComIa({
      uri: "file:///receipt.jpg",
      fileName: "receipt.jpg",
      fileSize: TAMANHO_MAXIMO_IMAGEM_RECIBO + 1,
      mimeType: "image/jpeg",
    })).rejects.toThrow("excede 8 MiB");

    expect(XMLHttpRequestDouble.instances).toHaveLength(0);
  });

  it("rejects a stalled upload after the configured timeout", async () => {
    const request = lerReciboComIa({ uri: "file:///receipt.jpg" });
    await Promise.resolve();
    const xhr = XMLHttpRequestDouble.instances[0];

    expect(xhr.timeout).toBe(60000);
    xhr.ontimeout?.();

    await expect(request).rejects.toThrow("Tempo de conexão esgotado.");
  });

  it("shows the retryable server message when the AI provider is busy", async () => {
    const request = lerReciboComIa({ uri: "file:///receipt.jpg" });
    await Promise.resolve();
    const xhr = XMLHttpRequestDouble.instances[0];
    xhr.status = 503;
    xhr.responseText = JSON.stringify({
      message: "O serviço de leitura está temporariamente ocupado.",
    });
    xhr.onload?.();

    await expect(request).rejects.toThrow(
      "O serviço de leitura está temporariamente ocupado.",
    );
  });

  it("does not start a receipt request when the backend is disabled", async () => {
    let request: Promise<unknown> | undefined;

    jest.isolateModules(() => {
      jest.doMock("@/services/apiConfig", () => ({
        API_BASE_URL: "",
        API_ENABLED: false,
      }));
      const { lerReciboComIa: lerReciboComIaSemApi } = jest.requireActual<
        typeof import("@/services/leitorIaServico")
      >(
        "@/services/leitorIaServico",
      );
      request = lerReciboComIaSemApi({ uri: "file:///receipt.jpg" });
    });
    jest.dontMock("@/services/apiConfig");

    await expect(request).rejects.toThrow(
      "A leitura de recibos não está disponível enquanto o backend não estiver publicado.",
    );
    expect(XMLHttpRequestDouble.instances).toHaveLength(0);
    expect(getAccessToken).not.toHaveBeenCalled();
  });
});
