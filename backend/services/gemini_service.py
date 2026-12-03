
import json
import logging
from time import perf_counter
from datetime import datetime

import httpx
from google import genai
from google.genai import types

from config import Config
from database.category_templates import DEFAULT_CATEGORIES
from models.gemini_usage_model import GeminiUsageModel

_LOGGER = logging.getLogger(__name__)
ERROS_TEMPORARIOS_GEMINI = {429, 503, 504}
GEMINI_TIMEOUT_MS = 12_000
CATEGORIAS_POR_TIPO = {
    tipo: tuple(
        dict.fromkeys(
            nome
            for nome, _icone, tipo_categoria in DEFAULT_CATEGORIES
            if tipo_categoria in {tipo, "ambos"}
        )
    )
    for tipo in ("pessoal", "grupo")
}


class GeminiReceiptError(Exception):
    """Erro controlado durante a leitura do recibo."""


class GeminiUnavailableError(GeminiReceiptError):
    """A integração externa não está configurada ou disponível."""


class GeminiDailyQuotaError(GeminiReceiptError):
    """A cota diária do provedor foi esgotada."""


def _cota_diaria_esgotada(erro: Exception) -> bool:
    if getattr(erro, "code", None) != 429:
        return False
    mensagem = str(erro).lower()
    marcadores = ("per day", "daily", "requestsperday", "requests_per_day")
    return any(marcador in mensagem for marcador in marcadores)


def _mensagem_erro_provedor(erro: Exception, api_key: str) -> str:
    mensagem = str(erro)
    if api_key:
        mensagem = mensagem.replace(api_key, "[REDACTED]")
    return mensagem[:500]


def _erro_provedor_temporario(erro: Exception) -> bool:
    return (
        getattr(erro, "code", None) in ERROS_TEMPORARIOS_GEMINI
        or isinstance(erro, httpx.TimeoutException)
    )


def normalizar_recibo(dados: dict, tipo_categoria: str = "pessoal") -> dict:
    if (
        not isinstance(tipo_categoria, str)
        or tipo_categoria not in CATEGORIAS_POR_TIPO
    ):
        raise ValueError("tipo_categoria deve ser pessoal ou grupo.")

    estabelecimento = dados.get("estabelecimento")
    descricao = dados.get("descricao")
    categoria = dados.get("categoria_sugerida")
    data = dados.get("data")
    valor = dados.get("valor_total")
    try:
        texto_valor = str(valor).replace("R$", "").strip()
        if "," in texto_valor and "." in texto_valor:
            texto_valor = texto_valor.replace(".", "").replace(",", ".")
        elif "," in texto_valor:
            texto_valor = texto_valor.replace(",", ".")
        valor = float(texto_valor) if valor is not None else None
    except (TypeError, ValueError):
        valor = None
    if valor is not None and valor <= 0:
        valor = None
    if isinstance(data, str):
        try:
            data = datetime.strptime(data.strip(), "%Y-%m-%d").date().isoformat()
        except ValueError:
            data = None
    else:
        data = None
    return {
        "estabelecimento": estabelecimento.strip() if isinstance(estabelecimento, str) and estabelecimento.strip() else None,
        "descricao": descricao.strip() if isinstance(descricao, str) and descricao.strip() else None,
        "data": data,
        "valor_total": valor,
        "moeda": "BRL",
        "categoria_sugerida": (
            categoria
            if categoria in CATEGORIAS_POR_TIPO[tipo_categoria]
            else "Outros"
        ),
    }


def ler_recibo(
    imagem: bytes,
    mime_type: str,
    usuario_id: int | None = None,
    tipo_categoria: str = "pessoal",
) -> dict:
    if (
        not isinstance(tipo_categoria, str)
        or tipo_categoria not in CATEGORIAS_POR_TIPO
    ):
        raise ValueError("tipo_categoria deve ser pessoal ou grupo.")

    api_key = Config.GEMINI_API_KEY
    model = Config.GEMINI_MODEL
    fallback_model = Config.GEMINI_FALLBACK_MODEL

    if not api_key:
        raise GeminiUnavailableError(
            "A chave da API do Gemini não está configurada."
        )

    inicio = perf_counter()
    resultado = "falha"
    modelo_usado = model
    if usuario_id is not None:
        GeminiUsageModel.registrar_solicitacao(
            usuario_id,
            model,
            len(imagem),
        )

    categorias = CATEGORIAS_POR_TIPO[tipo_categoria]
    prompt = f"""
    Analise a imagem de um recibo ou comprovante de compra.

    Extraia somente informações visíveis na imagem.
    Não invente dados ausentes ou ilegíveis.

    Responda exclusivamente em JSON válido, com esta estrutura:
    {{
      "estabelecimento": "nome ou null",
      "descricao": "descrição curta da compra ou null",
      "data": "AAAA-MM-DD ou null",
      "valor_total": 0.00,
      "moeda": "BRL",
      "itens": [
        {{
          "descricao": "nome do item",
          "quantidade": 1,
          "valor_unitario": 0.00,
          "valor_total": 0.00
        }}
      ],
      "categoria_sugerida": "categoria ou null"
    }}

    Use null quando um campo não puder ser identificado.
    Não confunda subtotal, valor pago e troco com o valor total.
    Se houver dúvida sobre um valor, retorne null nesse campo.
    Escolha categoria_sugerida somente entre estas categorias:
    {", ".join(categorias)}.
    Use o nome exatamente como listado. A categoria deve ser apenas uma sugestão.
    Não execute ações nem cadastre despesas.
    """

    try:
        client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(
                timeout=GEMINI_TIMEOUT_MS,
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )

        modelos = dict.fromkeys((model, fallback_model))
        for modelo_tentativa in modelos:
            try:
                resposta = client.models.generate_content(
                    model=modelo_tentativa,
                    contents=[
                        types.Part.from_bytes(
                            data=imagem,
                            mime_type=mime_type,
                        ),
                        prompt,
                    ],
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema={
                            "type": "object",
                            "properties": {
                                "estabelecimento": {"type": "string", "nullable": True},
                                "descricao": {"type": "string", "nullable": True},
                                "data": {"type": "string", "nullable": True},
                                "valor_total": {"type": "number", "nullable": True},
                                "moeda": {"type": "string", "nullable": True},
                                "categoria_sugerida": {"type": "string", "nullable": True},
                            },
                            "required": ["estabelecimento", "descricao", "data", "valor_total", "moeda", "categoria_sugerida"],
                        },
                        temperature=0,
                    ),
                )
                modelo_usado = modelo_tentativa
                break
            except Exception as erro:
                if _cota_diaria_esgotada(erro):
                    raise GeminiDailyQuotaError(
                        "A cota diária do leitor de recibos foi atingida. "
                        "Tente novamente após a renovação da cota."
                    ) from erro
                codigo_provedor = getattr(erro, "code", None)
                detalhes_erro = {
                    "model": modelo_tentativa,
                    "provider_code": codigo_provedor,
                    "provider_error_type": type(erro).__name__,
                    "provider_error": _mensagem_erro_provedor(erro, api_key),
                }
                if (
                    not _erro_provedor_temporario(erro)
                    or modelo_tentativa == fallback_model
                ):
                    _LOGGER.error(
                        (
                            "Falha na chamada ao modelo Gemini "
                            "(modelo=%s, código=%s, tipo=%s, erro=%s)."
                        ),
                        modelo_tentativa,
                        codigo_provedor,
                        type(erro).__name__,
                        detalhes_erro["provider_error"],
                        extra={
                            **detalhes_erro,
                            "fallback_attempt": (
                                modelo_tentativa == fallback_model
                                and model != fallback_model
                            ),
                        },
                    )
                    raise
                _LOGGER.warning(
                    (
                        "Modelo Gemini indisponível; tentando contingência "
                        "(modelo=%s, código=%s, tipo=%s, erro=%s)."
                    ),
                    modelo_tentativa,
                    codigo_provedor,
                    type(erro).__name__,
                    detalhes_erro["provider_error"],
                    extra={
                        "fallback_model": fallback_model,
                        **detalhes_erro,
                    },
                )

        if not resposta.text:
            _LOGGER.warning(
                "Gemini retornou uma resposta vazia.",
                extra={"model": modelo_usado},
            )
            raise GeminiReceiptError(
                "A IA não retornou dados para o recibo."
            )

        dados = json.loads(resposta.text)

        if not isinstance(dados, dict):
            raise GeminiReceiptError(
                "A resposta da IA está em formato inválido."
            )

        resultado_normalizado = normalizar_recibo(dados, tipo_categoria)
        resultado = "sucesso"
        return resultado_normalizado

    except GeminiReceiptError:
        raise
    except json.JSONDecodeError as erro:
        _LOGGER.warning(
            "Gemini retornou conteúdo que não pôde ser interpretado como JSON.",
            extra={"line": erro.lineno, "column": erro.colno},
        )
        raise GeminiReceiptError(
            "Não foi possível interpretar os dados do recibo."
        ) from erro
    except Exception as erro:
        if _erro_provedor_temporario(erro):
            raise GeminiUnavailableError(
                "O serviço de leitura está temporariamente ocupado. "
                "Tente novamente em alguns minutos."
            ) from erro
        raise GeminiReceiptError(
            "Não foi possível processar o recibo. Tente novamente."
        ) from erro
    finally:
        _LOGGER.info(
            "Uso Gemini para leitura de recibo.",
            extra={
                "event": "gemini_receipt_usage",
                "model": modelo_usado,
                "outcome": resultado,
                "image_bytes": len(imagem),
                "duration_ms": round((perf_counter() - inicio) * 1000),
            },
        )
