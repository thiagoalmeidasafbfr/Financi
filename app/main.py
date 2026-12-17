import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import auth, migrations
from .api import assist, core, imports, money, transactions
from .core.errors import AppError
from .db import engine
from .integrations import ai

ROOT = Path(__file__).resolve().parent.parent
# Arquivos estáticos ficam em public/: no Vercel a CDN os serve direto em /static/...;
# rodando localmente, o próprio app serve a pasta.
STATIC = ROOT / "public" / "static"
INDEX = Path(__file__).parent / "index.html"
SW = Path(__file__).parent / "sw.js"

FIELD_NAMES = {"amount": "valor", "date": "data", "due_date": "vencimento", "account_id": "conta", "category_id": "categoria",
               "description": "descrição", "kind": "tipo", "name": "nome", "target": "valor da meta",
               "installment": "parcela", "installments": "parcelas", "total": "nº de parcelas", "monthly_rate": "juros"}


@asynccontextmanager
async def lifespan(_: FastAPI):
    migrations.upgrade()
    yield


app = FastAPI(title="Financi", description="Finanças pessoais: contas, cartões, lançamentos, planejamento e relatórios",
              lifespan=lifespan)
app.add_middleware(GZipMiddleware, minimum_size=1024)


@app.exception_handler(AppError)
async def app_error(_: Request, exc: AppError):
    return JSONResponse({"detail": exc.message}, status_code=exc.status)


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, exc: RequestValidationError):
    """Erro de formato (campo faltando, número inválido) com mensagem legível."""
    fields = []
    for err in exc.errors():
        loc = [str(x) for x in err.get("loc", ()) if x not in ("body", "query", "path")]
        if loc:
            fields.append(FIELD_NAMES.get(loc[-1], loc[-1]))
    detail = "Confira " + ", ".join(dict.fromkeys(fields)) if fields else "Dados inválidos"
    return JSONResponse({"detail": detail, "errors": jsonable(exc.errors())}, status_code=422)


def jsonable(errors) -> list:
    return [{"loc": e.get("loc"), "msg": e.get("msg"), "type": e.get("type")} for e in errors]


@app.middleware("http")
async def require_login(request: Request, call_next):
    """Com FINANCI_PASSWORD definida (obrigatório ao publicar), a API pede login (ver auth.py).

    A página e os arquivos estáticos não têm dados e abrem direto: a tela de entrada é do próprio app."""
    if auth.needs_auth(request.url.path) and not auth.is_authenticated(request):
        return JSONResponse({"detail": "Entre para continuar"}, status_code=401)
    return await call_next(request)


@app.get("/healthz", include_in_schema=False)
def healthz():
    return {"ok": True}


@app.get("/api/status", tags=["status"])
def status():
    """Usado pela interface para avisar sobre configuração insegura ao publicar."""
    return {
        "database": engine.dialect.name,
        "auth": bool(os.environ.get("FINANCI_PASSWORD")),
        "hosted": bool(os.environ.get("VERCEL")),
        "ai": ai.available(),
    }


app.include_router(auth.router)
for module in (core, transactions, money, imports, assist):
    app.include_router(module.router)


if STATIC.is_dir():
    app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(INDEX, headers={"Cache-Control": "no-cache"})


@app.get("/sw.js", include_in_schema=False)
def service_worker():
    """Fica na raiz para controlar o app inteiro (guarda a casca do app no aparelho: abre sem esperar o servidor)."""
    return FileResponse(SW, media_type="text/javascript", headers={"Cache-Control": "no-cache"})
