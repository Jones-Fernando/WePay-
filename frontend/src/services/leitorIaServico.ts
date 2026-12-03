import {
  getAccessToken,
  refreshAccessToken,
} from "@/services/authSession";
import { API_BASE_URL, API_ENABLED } from "@/services/apiConfig";
import { Platform } from "react-native";
import type { ImagePickerAsset } from "expo-image-picker";
import {
  obterTipoMimeRecibo,
  prepararImagemWeb,
  TAMANHO_MAXIMO_IMAGEM_RECIBO,
} from "@/services/imagemRecibo";

export type DadosRecibo = {
  estabelecimento?: string | null;
  descricao?: string | null;
  data?: string | null;
  valor_total?: number | null;
  moeda?: string | null;
  categoria_sugerida?: string | null;
};

export type TipoCategoriaRecibo = "pessoal" | "grupo";

type RespostaRecibo = {
  data: DadosRecibo;
  message?: string;
  mensagem?: string;
};

type ResultadoUpload = {
  status: number;
  texto: string;
};

export async function lerReciboComIa(
  imagem: {
    uri: ImagePickerAsset["uri"];
    fileName?: ImagePickerAsset["fileName"];
    fileSize?: ImagePickerAsset["fileSize"];
    mimeType?: ImagePickerAsset["mimeType"];
    file?: ImagePickerAsset["file"];
  },
  tipoCategoria: TipoCategoriaRecibo = "pessoal",
): Promise<DadosRecibo> {
  if (!API_ENABLED) {
    throw new Error(
      "A leitura de recibos não está disponível enquanto o backend não estiver publicado.",
    );
  }

  const ehWeb = Platform.OS === "web";
  const arquivoWeb = ehWeb ? imagem.file : undefined;
  if (ehWeb && !arquivoWeb) {
    throw new Error(
      "Não foi possível acessar o arquivo selecionado. Escolha a imagem novamente.",
    );
  }

  const nomeArquivoInformado = arquivoWeb?.name ?? imagem.fileName;
  const tipoMimeWeb = arquivoWeb?.type?.toLowerCase();
  const tipoMimeInformadoWeb =
    !tipoMimeWeb || tipoMimeWeb === "application/octet-stream"
      ? imagem.mimeType || tipoMimeWeb
      : tipoMimeWeb;
  const tipo = obterTipoMimeRecibo(
    ehWeb
      ? tipoMimeInformadoWeb
      : imagem.mimeType ?? (imagem.fileName ? undefined : "image/jpeg"),
    nomeArquivoInformado,
  );
  if (ehWeb && arquivoWeb?.size === 0) {
    throw new Error("O arquivo selecionado está vazio.");
  }
  if (
    !ehWeb
    && imagem.fileSize !== undefined
    && imagem.fileSize <= 0
  ) {
    throw new Error("O arquivo selecionado está vazio.");
  }
  if (
    !ehWeb
    && imagem.fileSize !== undefined
    && imagem.fileSize > TAMANHO_MAXIMO_IMAGEM_RECIBO
  ) {
    throw new Error(
      "A imagem excede 8 MiB. Selecione uma imagem menor e tente novamente.",
    );
  }

  let token = await getAccessToken();
  if (!token) throw new Error("Faça login para ler um recibo.");

  const extensao = tipo.split("/")[1] ?? "jpg";
  const nomeArquivo = nomeArquivoInformado || `recibo.${extensao}`;
  const corpo = new FormData();
  corpo.append("tipo_categoria", tipoCategoria);
  if (ehWeb && arquivoWeb) {
    const arquivoPreparado = await prepararImagemWeb(arquivoWeb, tipo);
    corpo.append("imagem", arquivoPreparado, arquivoPreparado.name);
  } else {
    // O React Native interpreta este descritor e cria o multipart com boundary.
    corpo.append(
      "imagem",
      { uri: imagem.uri, name: nomeArquivo, type: tipo } as unknown as Blob,
    );
  }

  const enviar = (accessToken: string) => new Promise<ResultadoUpload>(
    (resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open("POST", `${API_BASE_URL}/recibos/ler`);
      xhr.setRequestHeader("Authorization", `Bearer ${accessToken}`);
      xhr.onload = () => resolve({
        status: xhr.status,
        texto: xhr.responseText,
      });
      xhr.onerror = () =>
        reject(new Error("Não foi possível conectar ao servidor."));
      xhr.ontimeout = () => reject(new Error("Tempo de conexão esgotado."));
      xhr.timeout = 60000;
      xhr.send(corpo);
    },
  );

  let resposta = await enviar(token);
  if (resposta.status === 401) {
    const tokenRenovado = await refreshAccessToken();
    if (tokenRenovado) {
      token = tokenRenovado;
      resposta = await enviar(token);
    }
  }

  let json: RespostaRecibo;
  try {
    json = JSON.parse(resposta.texto) as RespostaRecibo;
  } catch {
    throw new Error("Resposta inválida do servidor.");
  }
  if (resposta.status < 200 || resposta.status >= 300) {
    throw new Error(json.message ?? json.mensagem ?? "Erro " + resposta.status);
  }
  return json.data;
}
