# -*- coding: utf-8 -*-
"""pv08 腔号哈希 + EL 口令抬证门闩 · 共享测试夹具。

每个用例拿到独立临时 SQLite（通过改写 db 模块的 DB_PATH/DATA 全局，
所有 ``from db import connect`` 的调用方都经同一模块全局解析路径）。
HTTP 层直接走 http_core.handle（与 falcon 网关同一处理函数），
鉴权用 auth.login 签发的会话 token（cookie + 头双通道）。
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

# 未显式指定 PVLAMIN_DATA 时，给后端一个可写的默认库（避免落到 /data）。
os.environ.setdefault("PVLAMIN_DATA", "/tmp/pvlamin-pytest-default-data")
os.environ.setdefault("LAB_FRONTEND", str(ROOT / "frontend"))

_TEMPLATE_LOCK = threading.Lock()
_TEMPLATE_PATH: str | None = None


def _seeded_template_db() -> str:
    """会话级模板：建表 + 种子（含 DRAFT-CERT-H）只付一次 DDL/fsync 成本。"""
    global _TEMPLATE_PATH
    if _TEMPLATE_PATH and Path(_TEMPLATE_PATH).is_file():
        return _TEMPLATE_PATH
    with _TEMPLATE_LOCK:
        if _TEMPLATE_PATH and Path(_TEMPLATE_PATH).is_file():
            return _TEMPLATE_PATH
        import db

        tdir = Path(tempfile.gettempdir()) / "pv08-pytest-template"
        tdir.mkdir(parents=True, exist_ok=True)
        tpath = tdir / "pvlamin-template.sqlite3"
        if tpath.exists():
            tpath.unlink()
        db.DATA = tdir
        db.DB_PATH = tpath
        db.ensure_db()
        from seed import seed_data

        seed_data()
        _TEMPLATE_PATH = str(tpath)
        return _TEMPLATE_PATH


class Lab:
    """测试实验室：临时库（模板副本）+ 网关调用 + 夹具构造。"""

    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        import db

        template = _seeded_template_db()
        self.tmp = tmp_path
        self.data = tmp_path / "data"
        self.data.mkdir(parents=True, exist_ok=True)
        target = self.data / "pvlamin.sqlite3"
        shutil.copy2(template, target)
        # 关键：重定向 db 模块的路径全局；connect() 在调用时读取。
        monkeypatch.setattr(db, "DATA", self.data)
        monkeypatch.setattr(db, "DB_PATH", target)
        monkeypatch.setenv("PVLAMIN_DATA", str(self.data))
        monkeypatch.setenv("LAB_FRONTEND", str(ROOT / "frontend"))

        from auth import login

        self._login = login
        self.token = login("dispatcher", "pvlamin")
        self.readonly_token = login("observer", "pvlamin")
        self._lock = threading.Lock()

    # ---- 网关调用 -------------------------------------------------------
    def login(self, user: str = "dispatcher", password: str = "pvlamin") -> str:
        return self._login(user, password)

    def call(self, method: str, path: str, body: dict | None = None,
             token: str | None = "__DEFAULT__", cookies: dict | None = None):
        from http_core import handle

        if token == "__DEFAULT__":
            token = self.token
        ck = dict(cookies or {})
        hd: dict[str, str] = {}
        if token:
            ck.setdefault("pvlamin_session", token)
            hd["X-Pvlamin-Token"] = token
        return handle(method, path, body if body is not None else {}, ck, hd)

    def json(self, method: str, path: str, body: dict | None = None,
             token: str | None = "__DEFAULT__") -> tuple[int, dict]:
        st, raw, _ct, _setc, _delc, _redir = self.call(method, path, body, token)
        try:
            data = json.loads(raw.decode("utf-8"))
        except Exception:  # pragma: no cover
            data = {"_raw": raw.decode("utf-8", "replace")}
        return st, data

    # ---- 数据库直查（账实同源联查）-------------------------------------
    def sql_all(self, sql: str, args: tuple = ()) -> list[dict]:
        import db

        with db.connect() as conn:
            rows = conn.execute(sql, args).fetchall()
            return [dict(r) for r in rows]

    def sql_one(self, sql: str, args: tuple = ()) -> dict | None:
        rows = self.sql_all(sql, args)
        return rows[0] if rows else None

    def sql_exec(self, sql: str, args: tuple = ()) -> int:
        import db

        with db.connect() as conn:
            cur = conn.execute(sql, args)
            conn.commit()
            return int(cur.lastrowid or 0)

    # ---- 业务夹具 -------------------------------------------------------
    def create_draft_cert(self, cert_no: str = "DRAFT-CERT-H",
                          batch: str = "BATCH-H-08", power: float = 400.0,
                          note: str = "pv08 夹具：缺腔号哈希与 EL 口令的草稿证",
                          actor: str = "seeder") -> dict:
        # 种子库已内置 DRAFT-CERT-H 红夹具：同证号幂等取回，避免重复行串账。
        existing = self.sql_one("SELECT * FROM lamin_cert WHERE cert_no=?", (cert_no,))
        if existing is not None:
            return existing
        from services.certs_svc import create_item

        return create_item(
            {
                "cert_no": cert_no,
                "batch_no": batch,
                "power_w": power,
                "status": "草稿",
                "note": note,
            },
            actor,
        )

    def seed_chain(self, batch: str, *, frame_no: str | None = None,
                   el_no: str | None = None, frame_status: str = "已封",
                   el_status: str = "已完成", batch_status: str = "已完成") -> None:
        """补齐同批上游：层压批 / EL 检测 / 边框封装记录（边槽仍空在证上）。"""
        import db

        ts = db.now_iso()
        frame_no = frame_no or f"FRAM-{batch}"
        el_no = el_no or f"EL-{batch}"
        with db.connect() as conn:
            conn.execute(
                "INSERT INTO lamin_batch(batch_no, layout_no, stack_pcs, status, note, actor, created_at, updated_at)"
                " VALUES (?,?,?,?,?,?,?,?)",
                (batch, f"LAYO-{batch}", 12.0, batch_status, "pv08-chain", "seeder", ts, ts),
            )
            conn.execute(
                "INSERT INTO el_inspect(el_no, batch_no, dark_pct, status, note, actor, created_at, updated_at)"
                " VALUES (?,?,?,?,?,?,?,?)",
                (el_no, batch, 0.8, el_status, "EL 合格但口令未回写签", "seeder", ts, ts),
            )
            conn.execute(
                "INSERT INTO frame_pack(frame_no, batch_no, seal_mm, status, note, actor, created_at, updated_at)"
                " VALUES (?,?,?,?,?,?,?,?)",
                (frame_no, batch, 12.5, frame_status, "边框已封装待物流挂靠", "seeder", ts, ts),
            )
            conn.commit()

    @staticmethod
    def chamber_hash(batch: str, chamber_no: str, cert_no: str = "") -> str:
        from services.cert_gate import chamber_digest

        return chamber_digest(batch, chamber_no, cert_no)

    def promote_body(self, cert: dict, *, chamber_no: str = "CHAMBER-H-01",
                     chamber_hash: str | None = None, el_code: str = "EL-PASS-H-9",
                     qc: bool = True, **over) -> dict:
        if chamber_hash is None:
            chamber_hash = self.chamber_hash(cert["batch_no"], chamber_no, cert["cert_no"])
        body = {
            "cert_id": cert["id"],
            "cert_no": cert["cert_no"],
            "chamber_no": chamber_no,
            "chamber_hash": chamber_hash,
            "el_code": el_code,
            "qc_checked": qc,
            "actor_note": "pv08 抬证",
        }
        body.update(over)
        return body


@pytest.fixture()
def lab(tmp_path, monkeypatch) -> Lab:
    return Lab(tmp_path, monkeypatch)
