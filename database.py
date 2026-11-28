import json
import sqlite3
import os
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path(os.getenv("AP_DB_PATH", str(Path(__file__).with_name("ap_copilot.db"))))


@contextmanager
def connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def initialize():
    with connect() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS runs (
            run_id TEXT PRIMARY KEY, created_at TEXT NOT NULL, filename TEXT NOT NULL,
            vendor TEXT, invoice_number TEXT, total REAL, decision TEXT NOT NULL,
            extracted_json TEXT NOT NULL, rules_json TEXT NOT NULL, text_content TEXT,
            reviewer_action TEXT, reviewer_comment TEXT, file_hash TEXT, invoice_date TEXT,
            document BLOB, stage_events TEXT, extraction_method TEXT, model_used TEXT,
            processing_ms REAL
        )""")
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(runs)")}
        if "file_hash" not in columns:
            conn.execute("ALTER TABLE runs ADD COLUMN file_hash TEXT")
        if "invoice_date" not in columns:
            conn.execute("ALTER TABLE runs ADD COLUMN invoice_date TEXT")
        if "document" not in columns:
            conn.execute("ALTER TABLE runs ADD COLUMN document BLOB")
        if "stage_events" not in columns:
            conn.execute("ALTER TABLE runs ADD COLUMN stage_events TEXT")
        if "extraction_method" not in columns:
            conn.execute("ALTER TABLE runs ADD COLUMN extraction_method TEXT")
        if "model_used" not in columns:
            conn.execute("ALTER TABLE runs ADD COLUMN model_used TEXT")
        if "processing_ms" not in columns:
            conn.execute("ALTER TABLE runs ADD COLUMN processing_ms REAL")
        conn.execute("""CREATE TABLE IF NOT EXISTS review_actions (
            action_id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id TEXT NOT NULL, action TEXT NOT NULL, comment TEXT NOT NULL,
            reviewed_at TEXT NOT NULL
        )""")
        conn.execute("""CREATE TABLE IF NOT EXISTS processing_failures (
            failure_id INTEGER PRIMARY KEY AUTOINCREMENT,
            attempted_at TEXT NOT NULL, filename TEXT NOT NULL,
            file_hash TEXT, stage TEXT NOT NULL, message TEXT NOT NULL
        )""")
        conn.execute("""CREATE TABLE IF NOT EXISTS extraction_cache (
            file_hash TEXT NOT NULL, extraction_method TEXT NOT NULL, model_used TEXT NOT NULL,
            extracted_json TEXT NOT NULL, created_at TEXT NOT NULL,
            PRIMARY KEY(file_hash, extraction_method, model_used)
        )""")
        conn.execute("""CREATE TABLE IF NOT EXISTS reviewer_corrections (
            correction_id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id TEXT NOT NULL, field_name TEXT NOT NULL, original_value TEXT,
            corrected_value TEXT NOT NULL, correction_note TEXT NOT NULL, recorded_at TEXT NOT NULL
        )""")
        correction_columns = {row["name"] for row in conn.execute("PRAGMA table_info(reviewer_corrections)")}
        for name, definition in {
            "source_evidence": "TEXT", "previous_decision": "TEXT", "new_decision": "TEXT"
        }.items():
            if name not in correction_columns:
                conn.execute(f"ALTER TABLE reviewer_corrections ADD COLUMN {name} {definition}")
        conn.execute("""CREATE TABLE IF NOT EXISTS evaluations (
            evaluation_id INTEGER PRIMARY KEY AUTOINCREMENT, evaluated_at TEXT NOT NULL,
            extraction_mode TEXT NOT NULL, total_cases INTEGER NOT NULL, processed_cases INTEGER NOT NULL,
            decisions_correct INTEGER NOT NULL, fields_correct INTEGER NOT NULL, fields_total INTEGER NOT NULL,
            confusion_json TEXT NOT NULL, details_json TEXT NOT NULL
        )""")


def save_run(run):
    with connect() as conn:
        conn.execute("""INSERT INTO runs
            (run_id,created_at,filename,vendor,invoice_number,total,decision,extracted_json,rules_json,text_content,file_hash,invoice_date,document,stage_events,extraction_method,model_used,processing_ms)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (
            run["run_id"], run["created_at"], run["filename"], run.get("vendor"),
            run.get("invoice_number"), run.get("total"), run["decision"],
            json.dumps(run["extracted"]), json.dumps(run["rules"]), run.get("text_content"),
            run.get("file_hash"), run.get("invoice_date"), run.get("document"), json.dumps(run.get("stage_events", [])),
            run.get("extraction_method"), run.get("model_used"), run.get("processing_ms")))


def list_runs(limit=500):
    with connect() as conn:
        rows = conn.execute("SELECT * FROM runs ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
    return [dict(row) for row in rows]


def get_run(run_id):
    with connect() as conn:
        row = conn.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
    return dict(row) if row else None


def get_run_by_hash(file_hash, extraction_method=None):
    with connect() as conn:
        if extraction_method:
            row = conn.execute("SELECT * FROM runs WHERE file_hash=? AND extraction_method=? ORDER BY created_at LIMIT 1", (file_hash, extraction_method)).fetchone()
        else:
            row = conn.execute("SELECT * FROM runs WHERE file_hash=? ORDER BY created_at LIMIT 1", (file_hash,)).fetchone()
    return dict(row) if row else None


def get_cached_extraction(file_hash, extraction_method, model_used):
    with connect() as conn:
        row = conn.execute("SELECT extracted_json FROM extraction_cache WHERE file_hash=? AND extraction_method=? AND model_used=?",
                           (file_hash, extraction_method, model_used)).fetchone()
    return json.loads(row["extracted_json"]) if row else None


def cache_extraction(file_hash, extraction_method, model_used, extracted):
    with connect() as conn:
        conn.execute("INSERT OR REPLACE INTO extraction_cache (file_hash,extraction_method,model_used,extracted_json,created_at) VALUES (?,?,?,?,?)",
                     (file_hash, extraction_method, model_used, json.dumps(extracted), now_iso()))


def review_run(run_id, action, comment):
    with connect() as conn:
        timestamp = now_iso()
        conn.execute("INSERT INTO review_actions (run_id,action,comment,reviewed_at) VALUES (?,?,?,?)", (run_id, action, comment, timestamp))
        conn.execute("UPDATE runs SET reviewer_action=?, reviewer_comment=? WHERE run_id=?", (action, comment, run_id))


def review_history(run_id):
    with connect() as conn:
        rows = conn.execute("SELECT action,comment,reviewed_at FROM review_actions WHERE run_id=? ORDER BY action_id", (run_id,)).fetchall()
    return [dict(row) for row in rows]


def update_stage_events(run_id, events):
    with connect() as conn:
        conn.execute("UPDATE runs SET stage_events=? WHERE run_id=?", (json.dumps(events), run_id))


def record_failure(filename, file_hash, stage, message):
    with connect() as conn:
        conn.execute("INSERT INTO processing_failures (attempted_at,filename,file_hash,stage,message) VALUES (?,?,?,?,?)",
                     (now_iso(), filename, file_hash, stage, message))


def list_failures(limit=100):
    with connect() as conn:
        rows = conn.execute("SELECT * FROM processing_failures ORDER BY failure_id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(row) for row in rows]


def record_correction(run_id, field_name, original_value, corrected_value, correction_note):
    with connect() as conn:
        conn.execute("INSERT INTO reviewer_corrections (run_id,field_name,original_value,corrected_value,correction_note,recorded_at) VALUES (?,?,?,?,?,?)",
                     (run_id, field_name, original_value, corrected_value, correction_note, now_iso()))


def apply_correction(run_id, field_name, original_value, corrected_value, correction_note,
                     source_evidence, extracted_json, rules_json, decision, vendor,
                     invoice_number, invoice_date, total):
    """Atomically retain a correction audit record and save the rerun result."""
    with connect() as conn:
        timestamp = now_iso()
        previous = conn.execute("SELECT decision FROM runs WHERE run_id=?", (run_id,)).fetchone()
        if not previous:
            raise ValueError("The invoice run no longer exists.")
        conn.execute("""INSERT INTO reviewer_corrections
            (run_id,field_name,original_value,corrected_value,correction_note,recorded_at,source_evidence,previous_decision,new_decision)
            VALUES (?,?,?,?,?,?,?,?,?)""",
            (run_id, field_name, original_value, corrected_value, correction_note,
             timestamp, source_evidence, previous["decision"], decision))
        conn.execute("""UPDATE runs SET extracted_json=?,rules_json=?,decision=?,vendor=?,invoice_number=?,
            invoice_date=?,total=? WHERE run_id=?""",
            (extracted_json, rules_json, decision, vendor, invoice_number, invoice_date, total, run_id))


def list_corrections(limit=1000):
    with connect() as conn:
        rows = conn.execute("SELECT * FROM reviewer_corrections ORDER BY correction_id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(row) for row in rows]


def save_evaluation(evaluation):
    with connect() as conn:
        conn.execute("INSERT INTO evaluations (evaluated_at,extraction_mode,total_cases,processed_cases,decisions_correct,fields_correct,fields_total,confusion_json,details_json) VALUES (?,?,?,?,?,?,?,?,?)",
                     (now_iso(), evaluation["extraction_mode"], evaluation["total_cases"], evaluation["processed_cases"],
                      evaluation["decisions_correct"], evaluation["fields_correct"], evaluation["fields_total"],
                      json.dumps(evaluation["confusion"]), json.dumps(evaluation["details"])))


def latest_evaluation():
    with connect() as conn:
        row = conn.execute("SELECT * FROM evaluations ORDER BY evaluation_id DESC LIMIT 1").fetchone()
    if not row:
        return None
    item = dict(row)
    item["confusion"] = json.loads(item.pop("confusion_json"))
    item["details"] = json.loads(item.pop("details_json"))
    return item


def now_iso():
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
