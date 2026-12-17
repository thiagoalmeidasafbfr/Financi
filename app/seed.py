"""Categorias e regras de partida de um banco novo (as regras aprendidas com as correções têm prioridade)."""
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import Category, Rule

# (categoria-pai ou None, tipo, [subcategorias]); sem pai, cada nome vira uma categoria principal
CATEGORIES = [
    ("Moradia", "despesa", ["Aluguel", "Condomínio", "Energia", "Água", "Gás", "Internet e TV", "IPTU", "Manutenção da casa"]),
    ("Alimentação", "despesa", ["Supermercado", "Restaurantes", "Delivery", "Padaria e café"]),
    ("Transporte", "despesa", ["Combustível", "Apps de transporte", "Transporte público", "Estacionamento e pedágio",
                               "Manutenção do carro", "Seguro do carro"]),
    ("Saúde", "despesa", ["Plano de saúde", "Farmácia", "Consultas e exames"]),
    ("Educação", "despesa", ["Escola", "Cursos e livros"]),
    ("Lazer", "despesa", ["Lazer e passeios", "Viagens"]),
    ("Compras", "despesa", ["Roupas", "Casa e utilidades", "Eletrônicos", "Compras online"]),
    ("Assinaturas", "despesa", ["Streaming e apps", "Telefone"]),
    ("Cuidados pessoais", "despesa", ["Beleza e cuidados", "Academia"]),
    ("Impostos e taxas", "despesa", ["Tarifas bancárias", "Impostos", "Juros e encargos"]),
    ("Dívidas", "despesa", ["Parcela de empréstimo", "Consignado", "Financiamento"]),
    ("Outros", "despesa", ["Saques", "Outros gastos"]),
    (None, "despesa", ["Filhos", "Pets", "Presentes e doações"]),
    (None, "receita", ["Salário", "13º e férias", "Bônus e PLR", "Freelance e extras", "Rendimentos", "Reembolsos",
                       "Restituição de IR", "Outras receitas"]),
]

# palavras que indicam transferência (pagamento de fatura, aplicação/resgate): não são receita nem despesa
TRANSFER = "__transferencia__"

# trecho da descrição normalizada (maiúsculas, sem acento) → categoria
KEYWORDS = {
    "Apps de transporte": ["UBER", "99APP", "99 TAXI", "99POP", "CABIFY", "INDRIVE"],
    "Delivery": ["IFOOD", "RAPPI", "ZE DELIVERY", "AIQFOME", "JAMES DELIVERY"],
    "Restaurantes": ["RESTAURANTE", "LANCHONETE", "PIZZARIA", "CHURRASCARIA", "OUTBACK", "MC DONALDS", "MCDONALDS",
                     "BURGER KING", "SUBWAY", "BAR DO", "SPOLETO", "MADERO"],
    "Padaria e café": ["PADARIA", "PANIFICADORA", "CAFETERIA", "STARBUCKS", "CAFE "],
    "Supermercado": ["SUPERMERC", "MERCADO ", "CARREFOUR", "ASSAI", "ATACADAO", "PAO DE ACUCAR", "EXTRA HIPER",
                     "HIPERMERCADO", "SONDA", "DIA BRASIL", "HORTIFRUTI", "OXXO", "BIG BOMPRECO", "SAMS CLUB",
                     "MUFFATO", "ZAFFARI", "SAVEGNAGO", "ATACADISTA"],
    "Combustível": ["POSTO", "SHELL", "IPIRANGA", "PETROBRAS", "BR DISTRIBUIDORA", "AUTO POSTO", "COMBUSTIVE"],
    "Estacionamento e pedágio": ["ESTACIONAMENTO", "ESTAPAR", "SEM PARAR", "CONECTCAR", "VELOE", "PEDAGIO", "TAG "],
    "Transporte público": ["METRO", "BILHETE UNICO", "SPTRANS", "CPTM", "RIOCARD", "BRT "],
    "Farmácia": ["DROGA", "FARMA", "RAIA", "PAGUE MENOS", "PANVEL", "PACHECO", "DROGASIL", "NISSEI"],
    "Plano de saúde": ["UNIMED", "AMIL", "BRADESCO SAUDE", "SULAMERICA", "HAPVIDA", "NOTREDAME", "PORTO SAUDE"],
    "Consultas e exames": ["LABORATORIO", "CLINICA", "HOSPITAL", "FLEURY", "DASA", "LAVOISIER", "ODONTO"],
    "Streaming e apps": ["NETFLIX", "SPOTIFY", "DISNEY", "HBO", "PRIME VIDEO", "AMAZON PRIME", "YOUTUBE",
                         "APPLE COM BILL", "APPLE COM", "GOOGLE PLAY", "GLOBOPLAY", "DEEZER", "PARAMOUNT", "CRUNCHYROLL",
                         "CHATGPT", "OPENAI", "CLAUDE AI", "ANTHROPIC", "MICROSOFT", "DROPBOX", "ICLOUD"],
    "Telefone": ["VIVO", "CLARO", "TIM ", "OI MOVEL", "NEXTEL"],
    "Internet e TV": ["NET SERVICOS", "SKY ", "VIVO FIBRA", "CLARO NET", "OI FIBRA"],
    "Energia": ["ENEL", "CEMIG", "COPEL", "LIGHT ", "CPFL", "ELETROPAULO", "COELBA", "CELESC", "ENERGISA", "EQUATORIAL"],
    "Água": ["SABESP", "CEDAE", "COPASA", "SANEPAR", "EMBASA", "CASAN", "COMPESA", "AGUAS DE"],
    "Gás": ["COMGAS", "ULTRAGAZ", "LIQUIGAS", "SUPERGASBRAS", "NACIONAL GAS"],
    "Academia": ["SMART FIT", "SMARTFIT", "BLUEFIT", "BODYTECH", "TOTALPASS", "GYMPASS", "WELLHUB"],
    "Compras online": ["MERCADOLIVRE", "MERCADO LIVRE", "AMAZON", "SHOPEE", "ALIEXPRESS", "SHEIN", "MAGAZINE LUIZA",
                       "MAGALU", "AMERICANAS", "CASAS BAHIA", "SUBMARINO", "KABUM"],
    "Roupas": ["RENNER", "RIACHUELO", "C&A", "ZARA", "HERING", "CENTAURO", "NETSHOES", "MARISA"],
    "Casa e utilidades": ["LEROY MERLIN", "TOK STOK", "ETNA", "CAMICADO", "TELHANORTE"],
    "Pets": ["PETZ", "COBASI", "PET SHOP", "PETSHOP", "VETERIN"],
    "Viagens": ["LATAM", "GOL LINHAS", "AZUL LINHAS", "BOOKING", "AIRBNB", "DECOLAR", "HOTEL", "123MILHAS", "MAXMILHAS"],
    "Tarifas bancárias": ["TARIFA", "TAR PACOTE", "CESTA DE SERVICOS", "ANUIDADE", "TAXA DE MANUT"],
    "Juros e encargos": ["IOF", "JUROS", "ENCARGOS", "MULTA ATRASO", "MORA"],
    "Impostos": ["DARF", "DAS SIMPLES", "IPVA", "LICENCIAMENTO", "DETRAN", "RECEITA FEDERAL", "GPS INSS"],
    "Saques": ["SAQUE", "SAQ "],
    "Salário": ["SALARIO", "PROVENTOS", "FOLHA DE PAGAMENTO", "PAGTO SALARIO", "REMUNERACAO", "CREDITO DE SALARIO"],
    "Rendimentos": ["RENDIMENTO", "REND PAGO", "JUROS SOBRE CAPITAL", "DIVIDENDOS", "REMUNERACAO APLIC"],
    "Restituição de IR": ["RESTITUICAO", "REST IRPF"],
    TRANSFER + ":fatura": ["PAGAMENTO DE FATURA", "PAGTO FATURA", "PGTO FATURA", "PAGAMENTO FATURA", "PAG FATURA",
                            "PAGAMENTO RECEBIDO", "PAGAMENTO EFETUADO", "PAGTO CARTAO", "PAG CARTAO CREDITO"],
    TRANSFER + ":aplicacao": ["APLICACAO", "RESGATE", "CDB", "TESOURO DIRETO", "POUPANCA", "INVEST FACIL", "RDB"],
    "Consignado": ["CONSIGNADO", "EMPRESTIMO CONSIG"],
    "Parcela de empréstimo": ["EMPRESTIMO", "PARCELA EMPREST", "CREDITO PESSOAL", "CDC "],
    "Financiamento": ["FINANCIAMENTO", "FINANC VEIC", "CAIXA HABITACAO"],
}


def seed(db: Session) -> None:
    """Cria as categorias e regras de partida num banco sem categorias (não mexe em bancos que já têm dados)."""
    if db.scalar(select(func.count()).select_from(Category)):
        return
    order = 0
    by_name: dict[str, Category] = {}
    for parent_name, kind, names in CATEGORIES:
        parent = None
        if parent_name:
            order += 10
            parent = Category(name=parent_name, kind=kind, sort_order=order)
            db.add(parent)
        for name in names:
            order += 10
            c = Category(name=name, kind=kind, sort_order=order, parent=parent)
            db.add(c)
            by_name[name] = c
    db.flush()
    seen = {(r.pattern, r.match) for r in db.scalars(select(Rule))}
    for target, words in KEYWORDS.items():
        is_transfer = target.startswith(TRANSFER)
        cat = None if is_transfer else by_name.get(target)
        if not is_transfer and cat is None:
            continue
        for w in words:
            if (w, "contains") not in seen:
                db.add(Rule(pattern=w, match="contains", category_id=cat.id if cat else None, transfer=is_transfer,
                            source="padrao"))
                seen.add((w, "contains"))
    db.flush()
