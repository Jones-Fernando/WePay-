export const TAMANHO_MAXIMO_IMAGEM_RECIBO = 8 * 1024 * 1024;

const TIPOS_MIME_PERMITIDOS = new Set([
  "image/jpeg",
  "image/png",
  "image/webp",
]);

const TIPOS_POR_EXTENSAO: Record<string, string> = {
  jpg: "image/jpeg",
  jpeg: "image/jpeg",
  png: "image/png",
  webp: "image/webp",
};

function nomeComExtensao(nome: string, extensao: string): string {
  const nomeBase = nome.replace(/\.[^.]+$/, "") || "recibo";
  return `${nomeBase}.${extensao}`;
}

export function obterTipoMimeRecibo(
  tipoMime?: string | null,
  nomeArquivo?: string | null,
): string {
  const tipoInformado = tipoMime?.split(";")[0].trim().toLowerCase() ?? "";
  const tipoNormalizado =
    tipoInformado === "image/jpg" ? "image/jpeg" : tipoInformado;

  if (TIPOS_MIME_PERMITIDOS.has(tipoNormalizado)) return tipoNormalizado;
  if (tipoNormalizado && tipoNormalizado !== "application/octet-stream") {
    throw new Error("Formato inválido. Use uma imagem JPEG, PNG ou WEBP.");
  }

  const extensao = nomeArquivo?.split(".").pop()?.toLowerCase() ?? "";
  const tipoPorExtensao = TIPOS_POR_EXTENSAO[extensao];
  if (tipoPorExtensao) return tipoPorExtensao;

  throw new Error("Formato inválido. Use uma imagem JPEG, PNG ou WEBP.");
}

export async function prepararImagemWeb(
  arquivo: File,
  tipoMimeAlternativo?: string | null,
): Promise<File> {
  const tipoArquivo = arquivo.type.toLowerCase();
  const tipoMime = obterTipoMimeRecibo(
    !tipoArquivo || tipoArquivo === "application/octet-stream"
      ? tipoMimeAlternativo || tipoArquivo
      : tipoArquivo,
    arquivo.name,
  );
  if (arquivo.size <= 0) {
    throw new Error("O arquivo selecionado está vazio.");
  }

  if (arquivo.size <= TAMANHO_MAXIMO_IMAGEM_RECIBO) {
    if (arquivo.type.toLowerCase() === tipoMime && arquivo.name) return arquivo;
    const extensaoMime = tipoMime.split("/")[1];
    const extensao = extensaoMime === "jpeg" ? "jpg" : extensaoMime;
    return new File(
      [arquivo],
      nomeComExtensao(arquivo.name, extensao),
      { type: tipoMime, lastModified: arquivo.lastModified },
    );
  }

  if (
    typeof globalThis.createImageBitmap !== "function"
    || typeof document === "undefined"
  ) {
    throw new Error(
      "A imagem excede 8 MiB e não pôde ser compactada neste navegador. Selecione uma imagem menor.",
    );
  }

  let bitmap: ImageBitmap;
  try {
    bitmap = await globalThis.createImageBitmap(arquivo);
  } catch {
    throw new Error(
      "Não foi possível abrir a imagem para compactação. Selecione outro arquivo.",
    );
  }

  try {
    let escala = Math.min(
      1,
      2400 / Math.max(bitmap.width, bitmap.height),
    );
    const nomeBase = arquivo.name.replace(/\.[^.]+$/, "") || "recibo";

    for (let tentativa = 0; tentativa < 5; tentativa += 1) {
      const canvas = document.createElement("canvas");
      canvas.width = Math.max(1, Math.round(bitmap.width * escala));
      canvas.height = Math.max(1, Math.round(bitmap.height * escala));

      const contexto = canvas.getContext("2d");
      if (!contexto) {
        throw new Error("Não foi possível compactar a imagem selecionada.");
      }
      contexto.drawImage(bitmap, 0, 0, canvas.width, canvas.height);

      const blob = await new Promise<Blob>((resolve, reject) => {
        canvas.toBlob(
          (resultado) => {
            if (resultado) resolve(resultado);
            else reject(new Error("Não foi possível compactar a imagem selecionada."));
          },
          "image/jpeg",
          Math.max(0.5, 0.82 - tentativa * 0.08),
        );
      });

      const tipoComprimido = blob.type || "image/jpeg";
      if (!TIPOS_MIME_PERMITIDOS.has(tipoComprimido)) {
        throw new Error("O navegador retornou um formato de imagem inválido.");
      }
      if (blob.size <= TAMANHO_MAXIMO_IMAGEM_RECIBO) {
        const extensao = tipoComprimido === "image/jpeg"
          ? "jpg"
          : tipoComprimido.split("/")[1];
        return new File(
          [blob],
          `${nomeBase}.${extensao}`,
          { type: tipoComprimido, lastModified: arquivo.lastModified },
        );
      }
      escala *= 0.8;
    }
  } finally {
    bitmap.close();
  }

  throw new Error(
    "A imagem continua acima de 8 MiB após a compactação. Selecione uma imagem menor.",
  );
}
