"""Small standalone readiness endpoint: run with `uvicorn health_app:app --port 8000`."""
from pathlib import Path

from fastapi import FastAPI, HTTPException

import database
from pipeline import ROOT

app = FastAPI(title="AP Copilot health")


@app.get("/health")
def health():
    checks = {
        "vendor_master": (ROOT / "data/vendors.csv").is_file(),
        "purchase_orders": (ROOT / "data/pos.csv").is_file(),
        "policy": (ROOT / "config/policy.json").is_file(),
        "sample_invoices": len(list((ROOT / "sample_invoices").glob("*.pdf"))) >= 20,
    }
    try:
        database.initialize()
        database.list_runs(limit=1)
        checks["database"] = True
    except Exception:
        checks["database"] = False
    payload = {"status": "healthy" if all(checks.values()) else "degraded", "checks": checks}
    if not all(checks.values()):
        raise HTTPException(status_code=503, detail=payload)
    return payload
