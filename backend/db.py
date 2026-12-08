# -*- coding: utf-8 -*-
from __future__ import annotations
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DATA = Path(os.environ.get("PVLAMIN_DATA") or "/data")
DB_PATH = DATA / "pvlamin.sqlite3"

SCHEMA = """
CREATE TABLE IF NOT EXISTS glass_inbound(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  glass_lot TEXT NOT NULL,
  vendor TEXT NOT NULL,
  thick_mm REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS string_layout(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  layout_no TEXT NOT NULL,
  glass_lot TEXT NOT NULL,
  cell_count REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS lamin_batch(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  batch_no TEXT NOT NULL,
  layout_no TEXT NOT NULL,
  stack_pcs REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS vacuum_segment(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  vac_no TEXT NOT NULL,
  batch_no TEXT NOT NULL,
  mbar REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS cure_zone(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  zone_no TEXT NOT NULL,
  batch_no TEXT NOT NULL,
  hold_c REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS el_inspect(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  el_no TEXT NOT NULL,
  batch_no TEXT NOT NULL,
  dark_pct REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS frame_pack(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  frame_no TEXT NOT NULL,
  batch_no TEXT NOT NULL,
  seal_mm REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS lamin_cert(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  cert_no TEXT NOT NULL,
  batch_no TEXT NOT NULL,
  power_w REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT,
  chamber_no TEXT DEFAULT '',
  chamber_hash TEXT DEFAULT '',
  el_code TEXT DEFAULT '',
  promoted_at TEXT,
  promote_actor TEXT
);
CREATE TABLE IF NOT EXISTS cert_edge_ledger(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  cert_id INTEGER NOT NULL,
  cert_no TEXT NOT NULL,
  batch_no TEXT NOT NULL,
  edge_kind TEXT NOT NULL,
  edge_slot TEXT NOT NULL,
  edge_value TEXT NOT NULL,
  edge_digest TEXT,
  source TEXT NOT NULL DEFAULT 'main',
  status TEXT NOT NULL DEFAULT 'active',
  actor TEXT,
  created_at TEXT,
  UNIQUE(cert_no, edge_kind, source)
);
CREATE TABLE IF NOT EXISTS cert_promotion(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  cert_id INTEGER NOT NULL,
  cert_no TEXT NOT NULL UNIQUE,
  batch_no TEXT NOT NULL UNIQUE,
  chamber_hash TEXT NOT NULL,
  el_code TEXT NOT NULL,
  qc_checked INTEGER NOT NULL DEFAULT 0,
  actor TEXT,
  created_at TEXT
);
CREATE TABLE IF NOT EXISTS bypass_ledger(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  intent_no TEXT UNIQUE NOT NULL,
  cert_no TEXT NOT NULL,
  batch_no TEXT NOT NULL,
  channel TEXT NOT NULL DEFAULT 'shadow-b',
  payload TEXT NOT NULL,
  result TEXT NOT NULL DEFAULT 'logged',
  actor TEXT,
  created_at TEXT
);
CREATE TABLE IF NOT EXISTS shadow_cert_box(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  box_no TEXT NOT NULL UNIQUE,
  intent_no TEXT NOT NULL,
  cert_no TEXT NOT NULL,
  batch_no TEXT NOT NULL,
  track TEXT NOT NULL,
  chamber_no TEXT DEFAULT '',
  chamber_hash TEXT DEFAULT '',
  el_code TEXT DEFAULT '',
  intent_status TEXT NOT NULL DEFAULT 'intent',
  read_only INTEGER NOT NULL DEFAULT 0,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT,
  UNIQUE(cert_no, track)
);
CREATE TABLE IF NOT EXISTS el_passcode(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  el_no TEXT,
  batch_no TEXT NOT NULL,
  el_code TEXT NOT NULL UNIQUE,
  actor TEXT,
  created_at TEXT
);
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  username TEXT UNIQUE NOT NULL,
  password TEXT NOT NULL,
  role TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_log(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  table_name TEXT, row_id INTEGER, action TEXT, detail TEXT, actor TEXT, created_at TEXT
);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    DATA.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    # 并发抬证时让写锁等待而非立即 database is locked（争用仲裁靠事务+唯一约束）。
    conn.execute("PRAGMA busy_timeout=10000")
    return conn


def _migrate(conn: sqlite3.Connection) -> None:
    """对旧库幂等补列（CREATE TABLE IF NOT EXISTS 不会改已存在的表）。"""
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(lamin_cert)").fetchall()}
    for name, decl in [
        ("chamber_no", "TEXT DEFAULT ''"),
        ("chamber_hash", "TEXT DEFAULT ''"),
        ("el_code", "TEXT DEFAULT ''"),
        ("promoted_at", "TEXT"),
        ("promote_actor", "TEXT"),
    ]:
        if name not in cols:
            conn.execute(f"ALTER TABLE lamin_cert ADD COLUMN {name} {decl}")


def ensure_db() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA)
        _migrate(conn)
        conn.commit()


def audit(table: str, row_id: int, action: str, detail: str, actor: str) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO audit_log(table_name, row_id, action, detail, actor, created_at) VALUES (?,?,?,?,?,?)",
            (table, row_id, action, detail, actor, now_iso()),
        )
        conn.commit()
