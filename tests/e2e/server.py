"""Sobe o app para os testes de interface: banco próprio (DATABASE_URL) e "hoje" fixo (E2E_TODAY)."""
import os
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import uvicorn  # noqa: E402

from app.core import dates  # noqa: E402

dates.freeze(date.fromisoformat(os.environ["E2E_TODAY"]))

from app.main import app  # noqa: E402

uvicorn.run(app, host="127.0.0.1", port=int(os.environ["E2E_PORT"]), log_level="warning")
