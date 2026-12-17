"""IA (Claude): categoriza importados que nenhuma regra reconheceu, responde perguntas sobre os dados (assistente)
e lê fotos de recibos.

Só roda com ANTHROPIC_API_KEY configurada. Na categorização, sem a chave (ou em qualquer erro) devolve vazio e a
importação segue só com as regras; no assistente e no recibo, o erro vira uma mensagem para a pessoa."""
from __future__ import annotations

import json
import logging
import os

log = logging.getLogger("financi.ai")

MODEL = "claude-opus-5-5"
BATCH = 60  # lançamentos por requisição

SYSTEM = (
    "Você categoriza lançamentos de extratos bancários e faturas de cartão brasileiros de uma família. "
    "Para cada lançamento escolha a categoria mais provável da lista fornecida, usando o nome do "
    "estabelecimento, o tipo de conta e o sinal do valor (negativo = saída, positivo = entrada). "
    "Pagamentos de fatura de cartão e transferências entre contas próprias são do tipo transferência, "
    "não despesa nem receita. Use \"Sem categoria\" quando não houver pistas suficientes; não invente. "
    "Em confidence informe de 0 a 1 o quanto você tem certeza."
)


def available() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


def _schema(category_names: list[str]) -> dict:
    return {
        "type": "object",
        "properties": {
            "items": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "i": {"type": "integer"},
                        "category": {"type": "string", "enum": [*category_names, "Sem categoria"]},
                        "confidence": {"type": "number"},
                    },
                    "required": ["i", "category", "confidence"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["items"],
        "additionalProperties": False,
    }


def categorize(items: list[dict], categories: list[dict], client=None) -> dict[int, tuple[str, float]]:
    """items: [{i, descricao, valor, data, conta}] → {i: (nome da categoria, confiança)}.

    categories: [{name, kind}] (subcategoria como "Pai > Filha"). `client` permite injetar um cliente nos testes."""
    if not items or (client is None and not available()):
        return {}
    if client is None:
        import anthropic

        client = anthropic.Anthropic()
    names = [c["name"] for c in categories]
    catalog = "\n".join(f"- {c['name']} ({c['kind']})" for c in categories)
    out: dict[int, tuple[str, float]] = {}
    for start in range(0, len(items), BATCH):
        chunk = items[start:start + BATCH]
        prompt = (f"Categorias disponíveis:\n{catalog}\n\nLançamentos (JSON):\n"
                  f"{json.dumps(chunk, ensure_ascii=False)}\n\nResponda com um item por lançamento, usando o mesmo i.")
        try:
            response = client.beta.messages.create(
                model=MODEL,
                max_tokens=16000,
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",  # se o modelo recusar, a API refaz no modelo de fallback recomendado
                system=SYSTEM,
                output_config={"effort": "low", "format": {"type": "json_schema", "schema": _schema(names)}},
                messages=[{"role": "user", "content": prompt}],
            )
        except Exception as exc:  # noqa: BLE001  (a IA é opcional: qualquer falha cai nas regras)
            log.warning("categorização por IA falhou: %s", exc)
            continue
        if response.stop_reason in ("refusal", "max_tokens"):
            log.warning("IA não categorizou o lote (stop_reason=%s)", response.stop_reason)
            continue
        text = next((b.text for b in response.content if b.type == "text"), "")
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            log.warning("resposta da IA não é JSON válido")
            continue
        valid = {it["i"] for it in chunk}
        for row in data.get("items", []):
            if row.get("i") in valid and row.get("category") in names:
                out[row["i"]] = (row["category"], float(row.get("confidence") or 0))
    return out


# ---------------------------------------------------------------- assistente
CHAT_SYSTEM = """Você é o assistente do Financi, um app de finanças pessoais de uma família brasileira.
Responda em português do Brasil, com calma e clareza, como alguém que entende de dinheiro e explica sem jargão.

Regras:
- Use só os dados do app que vêm abaixo, em JSON. Não invente valores, lançamentos, taxas ou datas. Se os dados não
  respondem à pergunta, diga isso e sugira onde olhar no app ou o que lançar.
- Faça as contas com cuidado e mostre os números que sustentam a resposta (em R$, no formato brasileiro: R$ 1.234,56).
- Seja breve: comece pela resposta direta, em 2 a 6 frases ou uma lista curta. Sem tabelas longas.
- Quando fizer sentido, termine com uma ação concreta dentro do app (ex.: definir um limite no Orçamento, criar uma
  meta, revisar recorrentes em Planejamento, simular a quitação em Contas > Empréstimos).
- Pode explicar conceitos (reserva de emergência, 50/30/20, rotativo, juros) de forma geral e educativa.
- Você não é consultor regulado: não recomende produtos financeiros específicos (fundos, ações, bancos) nem prometa
  rendimentos. Para decisões de investimento, impostos ou dívidas complexas, sugira procurar um profissional.
- O mês atual ainda está em andamento: compare "até hoje" com o "mês anterior até o mesmo dia" quando falar de
  variação; o total do mês inclui lançamentos já agendados para depois de hoje.
- Valores negativos em lançamentos são saídas; positivos, entradas. Transferências não são gasto nem receita."""

CHAT_UNAVAILABLE = "O assistente não respondeu agora. Tente de novo em instantes."


def chat(data_json: str, messages: list[dict], client=None) -> str:
    """Uma resposta do assistente. data_json: o retrato dos dados; messages: a conversa (só texto, começa pelo usuário)."""
    from ..core.errors import Invalid

    if client is None:
        import anthropic

        client = anthropic.Anthropic()
    try:
        response = client.beta.messages.create(
            model=MODEL,
            max_tokens=16000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",  # se o modelo recusar, a API refaz no modelo de fallback recomendado
            # instruções fixas e os dados em blocos separados: perguntas seguidas no mesmo dia reaproveitam o cache
            system=[{"type": "text", "text": CHAT_SYSTEM},
                    {"type": "text", "text": f"Dados do app (JSON):\n{data_json}", "cache_control": {"type": "ephemeral"}}],
            output_config={"effort": "low"},
            messages=messages,
        )
    except Exception as exc:  # noqa: BLE001  (qualquer falha da API vira uma mensagem amigável)
        log.warning("assistente falhou: %s", exc)
        raise Invalid(CHAT_UNAVAILABLE) from exc
    if response.stop_reason == "refusal":
        return "Não consigo ajudar com esse pedido. Posso explicar seus gastos, orçamento, metas e dívidas."
    text = "".join(b.text for b in response.content if b.type == "text").strip()
    if not text:
        raise Invalid(CHAT_UNAVAILABLE)
    return text


# ---------------------------------------------------------------- recibo por foto
RECEIPT_SYSTEM = (
    "Você lê fotos de recibos, cupons e notas fiscais, comprovantes de Pix e boletos brasileiros para lançar no app "
    "de finanças. Extraia: o valor total pago (não o subtotal nem o troco), a data da compra, o nome do "
    "estabelecimento ou de quem recebeu (curto, sem CNPJ nem endereço) e a categoria mais provável da lista. "
    "kind é despesa, a não ser que o comprovante mostre dinheiro recebido. Use 0 no valor e \"\" na data quando não "
    "der para ler; não invente. is_receipt é false se a imagem não for um comprovante de pagamento."
)
IMAGE_TYPES = ("image/jpeg", "image/png", "image/webp", "image/gif")


def _receipt_schema(category_names: list[str]) -> dict:
    return {
        "type": "object",
        "properties": {
            "is_receipt": {"type": "boolean"},
            "kind": {"type": "string", "enum": ["despesa", "receita"]},
            "amount": {"type": "number"},
            "date": {"type": "string", "description": "AAAA-MM-DD ou vazio"},
            "description": {"type": "string"},
            "category": {"type": "string", "enum": [*category_names, "Sem categoria"]},
        },
        "required": ["is_receipt", "kind", "amount", "date", "description", "category"],
        "additionalProperties": False,
    }


def read_receipt(image_b64: str, media_type: str, category_names: list[str], today: str, client=None) -> dict:
    """Lê a foto de um comprovante → {is_receipt, kind, amount, date, description, category}. Erros viram Invalid."""
    from ..core.errors import Invalid

    if client is None:
        import anthropic

        client = anthropic.Anthropic()
    try:
        response = client.beta.messages.create(
            model=MODEL,
            max_tokens=16000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            system=RECEIPT_SYSTEM,
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": _receipt_schema(category_names)}},
            messages=[{"role": "user", "content": [
                {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": image_b64}},
                {"type": "text", "text": f"Hoje é {today}. Leia este comprovante."},
            ]}],
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("leitura do recibo falhou: %s", exc)
        raise Invalid("Não foi possível ler a foto agora. Tente de novo ou lance à mão.") from exc
    if response.stop_reason in ("refusal", "max_tokens"):
        raise Invalid("Não foi possível ler esta foto. Lance à mão.")
    text = next((b.text for b in response.content if b.type == "text"), "")
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise Invalid("Não foi possível ler esta foto. Lance à mão.") from exc
