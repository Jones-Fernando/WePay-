import {
  obterTipoMimeRecibo,
  prepararImagemWeb,
  TAMANHO_MAXIMO_IMAGEM_RECIBO,
} from "@/services/imagemRecibo";

describe("imagem de recibo", () => {
  it.each([
    ["image/jpeg", "recibo.jpg", "image/jpeg"],
    ["image/png", "recibo.png", "image/png"],
    ["image/webp", "recibo.webp", "image/webp"],
    ["", "recibo.jpeg", "image/jpeg"],
  ])("aceita MIME e extensão suportados", (mime, nome, esperado) => {
    expect(obterTipoMimeRecibo(mime, nome)).toBe(esperado);
  });

  it("rejeita formatos não aceitos", () => {
    expect(() => obterTipoMimeRecibo("image/gif", "recibo.gif"))
      .toThrow("Formato inválido");
  });

  it("preserva um arquivo web válido dentro do limite", async () => {
    const arquivo = new File(
      [new Uint8Array([0xff, 0xd8, 0xff])],
      "recibo.jpg",
      { type: "image/jpeg" },
    );

    await expect(prepararImagemWeb(arquivo)).resolves.toBe(arquivo);
  });

  it("uses the picker MIME when the browser File has no MIME type", async () => {
    const arquivo = new File(
      [new Uint8Array([0x89, 0x50, 0x4e, 0x47])],
      "recibo.png",
      { type: "" },
    );
    const resultado = await prepararImagemWeb(arquivo, "image/png");

    expect(resultado.type).toBe("image/png");
    expect(resultado.name).toBe("recibo.png");
  });

  it("compacta arquivos web acima de 8 MiB para um File compatível", async () => {
    const bitmap = {
      width: 4000,
      height: 3000,
      close: jest.fn(),
    } as unknown as ImageBitmap;
    const imagemComprimida = new Blob(
      [new Uint8Array(1024)],
      { type: "image/jpeg" },
    );
    const contexto = { drawImage: jest.fn() };
    const canvas = {
      getContext: jest.fn(() => contexto),
      toBlob: jest.fn((callback: BlobCallback) => callback(imagemComprimida)),
    } as unknown as HTMLCanvasElement;
    const documentoOriginal = Object.getOwnPropertyDescriptor(globalThis, "document");
    const bitmapOriginal = Object.getOwnPropertyDescriptor(
      globalThis,
      "createImageBitmap",
    );

    Object.defineProperty(globalThis, "document", {
      configurable: true,
      value: { createElement: jest.fn(() => canvas) },
    });
    Object.defineProperty(globalThis, "createImageBitmap", {
      configurable: true,
      value: jest.fn().mockResolvedValue(bitmap),
    });

    try {
      const arquivo = new File(
        [new Uint8Array(TAMANHO_MAXIMO_IMAGEM_RECIBO + 1)],
        "recibo.png",
        { type: "image/png" },
      );
      const resultado = await prepararImagemWeb(arquivo);

      expect(resultado).toBeInstanceOf(File);
      expect(resultado.type).toBe("image/jpeg");
      expect(resultado.name).toBe("recibo.jpg");
      expect(resultado.size).toBeLessThanOrEqual(TAMANHO_MAXIMO_IMAGEM_RECIBO);
      expect(bitmap.close).toHaveBeenCalled();
      expect(contexto.drawImage).toHaveBeenCalledWith(
        bitmap,
        0,
        0,
        canvas.width,
        canvas.height,
      );
    } finally {
      if (documentoOriginal) {
        Object.defineProperty(globalThis, "document", documentoOriginal);
      } else {
        Reflect.deleteProperty(globalThis, "document");
      }
      if (bitmapOriginal) {
        Object.defineProperty(globalThis, "createImageBitmap", bitmapOriginal);
      } else {
        Reflect.deleteProperty(globalThis, "createImageBitmap");
      }
    }
  });

  it("rejeita arquivo web vazio", async () => {
    const arquivo = new File([], "vazio.jpg", { type: "image/jpeg" });

    await expect(prepararImagemWeb(arquivo)).rejects.toThrow(
      "arquivo selecionado está vazio",
    );
  });
});
