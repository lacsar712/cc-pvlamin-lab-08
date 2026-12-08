# -*- coding: utf-8 -*-
"""Framework-agnostic handlers; adapters translate Request/Response."""
from __future__ import annotations

import json
import re
from importlib import import_module
from pathlib import Path
import os

from auth import ensure_users, login, user_of
from db import ensure_db
from seed import seed_data
from session_util import COOKIE, TOKEN_HDR, current_user, require_login, require_write
from services.policy import policy_bundle
from services import GATE_MOD, cert_gate

FRONTEND = Path(os.environ.get("LAB_FRONTEND") or str(Path(__file__).resolve().parents[1] / "frontend"))


def boot() -> None:
    ensure_users()
    ensure_db()
    seed_data()


def json_bytes(data, status: int = 200):
    return status, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8"


def html_bytes(name: str):
    path = FRONTEND / name
    if not path.is_file():
        return 404, b"not found", "text/plain"
    return 200, path.read_text(encoding="utf-8").encode("utf-8"), "text/html; charset=utf-8"


def static_bytes(rel: str):
    base = FRONTEND.resolve()
    fp = (FRONTEND / rel).resolve()
    if not str(fp).startswith(str(base)) or not fp.is_file():
        return 404, b"not found", "text/plain"
    ctype = "application/octet-stream"
    if fp.suffix == ".css":
        ctype = "text/css; charset=utf-8"
    elif fp.suffix == ".js":
        ctype = "application/javascript; charset=utf-8"
    return 200, fp.read_bytes(), ctype


def handle(method: str, path: str, body: dict | None, cookies: dict, headers: dict, path_params: dict | None = None):
    """Return (status, body_bytes, content_type, set_cookie|None, del_cookie|None, redirect|None)."""
    class R:
        pass
    req = R()
    req.cookies = cookies or {}
    req.headers = headers or {}
    req.json_body = body or {}
    req.query = {}
    if "?" in path:
        path, qs = path.split("?", 1)
        for part in qs.split("&"):
            if "=" in part:
                k, v = part.split("=", 1)
                req.query[k] = v

    path_params = path_params or {}

    def _user():
        return current_user(req)

    if method == "GET" and path == "/login":
        st, b, ct = html_bytes("login.html")
        return st, b, ct, None, None, None
    if method == "GET" and path in ("/", ""):
        if not _user():
            return 302, b"", "text/plain", None, None, "/login"
        # first page
        from services import FIRST_PAGE
        st, b, ct = html_bytes(f"{FIRST_PAGE}.html")
        return st, b, ct, None, None, None
    if method == "GET" and path.endswith(".html"):
        if not _user():
            return 302, b"", "text/plain", None, None, "/login"
        st, b, ct = html_bytes(path.lstrip("/"))
        return st, b, ct, None, None, None
    if method == "GET" and path.startswith("/static/"):
        st, b, ct = static_bytes(path[len("/static/"):])
        return st, b, ct, None, None, None

    if method == "POST" and path == "/api/login":
        token = login(str((body or {}).get("username") or ""), str((body or {}).get("password") or ""))
        if not token:
            return json_bytes({"error": "用户名或密码错误"}, 401) + (None, None, None)
        st, b, ct = json_bytes({"ok": True, "user": user_of(token), "token": token})
        return st, b, ct, (COOKIE, token), None, None
    if method == "POST" and path == "/api/logout":
        st, b, ct = json_bytes({"ok": True})
        return st, b, ct, None, COOKIE, None
    if method == "GET" and path == "/api/me":
        try:
            u = require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        return json_bytes({"user": u}) + (None, None, None)
    if method == "GET" and path == "/api/policy":
        try:
            require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        return json_bytes(policy_bundle()) + (None, None, None)

    gate = import_module(f"services.{GATE_MOD}")
    if method == "GET" and path.startswith("/api/gate/snapshot"):
        try:
            require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        return json_bytes(gate.snapshot(req.query.get("ref") or req.query.get("batch_no") or "")) + (None, None, None)
    if method == "GET" and path == "/api/gate/triage":
        try:
            require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        return json_bytes(gate.triage()) + (None, None, None)
    if method == "GET" and path == "/api/gate/board":
        try:
            require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        return json_bytes(gate.board()) + (None, None, None)

    # ===================================================================
    # pv08 腔号哈希摘要 + EL 合格口令 · 抬证门闩
    # 三假绿面（签章主册/物流挂靠屏/层压闸）共用 services.cert_gate 判定。
    # ===================================================================
    def _require_login_json():
        try:
            return require_login(req), None
        except PermissionError:
            return None, json_bytes({"error": "未登录"}, 401) + (None, None, None)

    def _require_write_json():
        try:
            return require_write(req), None
        except PermissionError as e:
            return None, json_bytes({"error": str(e)}, 403) + (None, None, None)

    if method == "GET" and path == "/api/certs/catalog":
        _u, denied = _require_login_json()
        if denied:
            return denied
        return json_bytes({"items": cert_gate.catalog()}) + (None, None, None)

    if method == "POST" and path == "/api/certs/chamber-hash":
        _u, denied = _require_login_json()
        if denied:
            return denied
        b = body or {}
        digest = cert_gate.chamber_digest(
            b.get("batch_no") or "", b.get("chamber_no") or "", b.get("cert_no") or ""
        )
        return json_bytes({"chamber_hash": digest}) + (None, None, None)

    promote_path = path in ("/api/certs/promote", "/api/certs/raise") or bool(
        re.match(r"^/api/certs/\d+/promote$", path)
    )
    if method == "POST" and promote_path:
        u, denied = _require_write_json()
        if denied:
            return denied
        b = body or {}
        pid = None
        m_path = re.match(r"^/api/certs/(\d+)/promote$", path)
        if m_path:
            pid = int(m_path.group(1))
        if b.get("cert_id") is not None:
            try:
                pid = int(b["cert_id"])
            except (TypeError, ValueError):
                pid = None
        try:
            view = cert_gate.promote_cert(
                cert_id=pid,
                cert_no=b.get("cert_no"),
                chamber_no=b.get("chamber_no") or b.get("chamber") or "",
                chamber_hash=b.get("chamber_hash") or b.get("hash") or b.get("chamber_digest") or "",
                el_code=b.get("el_code") or b.get("el_passcode") or b.get("code") or "",
                actor=u["username"],
                qc_checked=bool(b.get("qc_checked", False)),
                note=str(b.get("note") or b.get("actor_note") or ""),
            )
        except cert_gate.CertGateError as e:
            return json_bytes({"error": str(e)}, getattr(e, "http_status", 400)) + (None, None, None)
        return json_bytes({"ok": True, "item": view, "joint": view.get("joint")}) + (None, None, None)

    if method == "GET" and path in ("/api/gate/logistics", "/api/logistics/board", "/api/logistics/list"):
        _u, denied = _require_login_json()
        if denied:
            return denied
        return json_bytes(cert_gate.logistics_board()) + (None, None, None)

    if method == "GET" and path == "/api/shadow/boxes":
        _u, denied = _require_login_json()
        if denied:
            return denied
        return json_bytes({"items": cert_gate.shadow_boxes()}) + (None, None, None)

    if method == "POST" and path in ("/api/shadow/intent", "/api/shadow-box/intent"):
        u, denied = _require_write_json()
        if denied:
            return denied
        b = body or {}
        try:
            result = cert_gate.record_shadow_intent(
                cert_id=b.get("cert_id"),
                cert_no=b.get("cert_no"),
                chamber_no=b.get("chamber_no") or "",
                chamber_hash=b.get("chamber_hash") or "",
                el_code=b.get("el_code") or "",
                note=str(b.get("note") or ""),
                actor=u["username"],
            )
        except cert_gate.CertGateError as e:
            return json_bytes({"error": str(e)}, getattr(e, "http_status", 400)) + (None, None, None)
        return json_bytes({"ok": True, **result}) + (None, None, None)

    if method == "GET" and path == "/api/els/passcodes":
        _u, denied = _require_login_json()
        if denied:
            return denied
        svc = import_module("services.els_svc")
        return json_bytes({"items": svc.list_passcodes()}) + (None, None, None)

    if method == "POST" and path == "/api/els/passcode":
        u, denied = _require_write_json()
        if denied:
            return denied
        svc = import_module("services.els_svc")
        try:
            item = svc.issue_passcode(body or {}, u["username"])
        except ValueError as e:
            return json_bytes({"error": str(e)}, 400) + (None, None, None)
        return json_bytes({"item": item}) + (None, None, None)

    from services import API_MAP
    for slug, modname in API_MAP.items():
        base = f"/api/{slug}"
        if path == base and method == "GET":
            try:
                require_login(req)
            except PermissionError:
                return json_bytes({"error": "未登录"}, 401) + (None, None, None)
            svc = import_module(f"services.{modname}")
            return json_bytes({"items": svc.list_items()}) + (None, None, None)
        if path == base + "/summary" and method == "GET":
            try:
                require_login(req)
            except PermissionError:
                return json_bytes({"error": "未登录"}, 401) + (None, None, None)
            svc = import_module(f"services.{modname}")
            return json_bytes(svc.summarize()) + (None, None, None)
        if path == base and method == "POST":
            try:
                u = require_write(req)
            except PermissionError as e:
                return json_bytes({"error": str(e)}, 403) + (None, None, None)
            svc = import_module(f"services.{modname}")
            try:
                item = svc.create_item(body or {}, u["username"])
            except ValueError as e:
                return json_bytes({"error": str(e)}, 400) + (None, None, None)
            return json_bytes({"item": item}) + (None, None, None)
        if path.startswith(base + "/") and path.endswith("/status") and method == "POST":
            try:
                u = require_write(req)
            except PermissionError as e:
                return json_bytes({"error": str(e)}, 403) + (None, None, None)
            parts = path.strip("/").split("/")
            # api/{slug}/{id}/status
            try:
                item_id = int(parts[2])
            except Exception:
                return json_bytes({"error": "bad id"}, 400) + (None, None, None)
            svc = import_module(f"services.{modname}")
            try:
                item = svc.update_status(item_id, str((body or {}).get("status") or ""), u["username"])
            except ValueError as e:
                return json_bytes({"error": str(e)}, 400) + (None, None, None)
            return json_bytes({"item": item}) + (None, None, None)

    return 404, b"not found", "text/plain", None, None, None
