# -*- coding: utf-8 -*-
"""pv08 甲侧 · 签章主册抬证门闩。

覆盖工单条款：
- 夹具 DRAFT-CERT-H 缺腔号哈希 / EL 口令，草稿不得装扮正式；
- 哈希槽或口令槽空 -> 抬证整笔回滚，正式证计数不增，草稿标记不解，
  缺边文案写入签章详情；
- 抬正须同一事务同写 lamin_cert 主边槽 + cert_edge_ledger 腔号哈希/EL 口令
  两条血缘边 + cert_promotion 主边账；跨表联查账实同源；
- 失败测甲：外发徽若亮而腔号哈希槽仍空，即为假绿，必须红。
"""
from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------------------
# 0. 夹具本体：DRAFT-CERT-H 必须是缺边草稿
# ---------------------------------------------------------------------------
def test_fixture_draft_cert_h_is_bare_draft(lab):
    cert = lab.create_draft_cert()
    lab.seed_chain("BATCH-H-08")

    row = lab.sql_one("SELECT * FROM lamin_cert WHERE cert_no=?", ("DRAFT-CERT-H",))
    assert row["status"] == "草稿"
    assert (row.get("chamber_hash") or "") == ""
    assert (row.get("el_code") or "") == ""

    st, data = lab.json("GET", "/api/certs/catalog")
    assert st == 200, data
    item = next(x for x in data["items"] if x["cert_no"] == "DRAFT-CERT-H")
    assert item["formal"] is False
    assert item["sealed"] is False
    assert item["edges_complete"] is False
    assert "chamber_hash" in item["missing_edges"]
    assert "el_code" in item["missing_edges"]
    assert item["outbound_badge"] == "off"
    assert "缺边" in item["detail_text"]
    # 页眉外发徽不得亮
    assert item["badge_state"] == "off"


# ---------------------------------------------------------------------------
# 1. 先复现挂红：缺哈希偷抬（新门闩口）必须 400 且整笔回滚
# ---------------------------------------------------------------------------
def test_red_repro_empty_hash_stealth_promote_rolls_back(lab):
    cert = lab.create_draft_cert()
    lab.seed_chain("BATCH-H-08")
    before_summary = lab.json("GET", "/api/certs/summary")[1]

    body = lab.promote_body(cert, chamber_hash="", el_code="EL-PASS-H-9")
    st, data = lab.json("POST", "/api/certs/promote", body)

    # 见红点：旧骨架没有门闩口时这里是 404；有口但缺边时必须 400。
    assert st == 400, data
    assert "缺边" in data["error"]
    assert "哈希" in data["error"]
    assert "DRAFT-CERT-H" in data["error"]

    # 整笔回滚：主册仍是草稿、槽仍空
    row = lab.sql_one("SELECT * FROM lamin_cert WHERE id=?", (cert["id"],))
    assert row["status"] == "草稿"
    assert (row["chamber_hash"] or "") == ""
    assert (row["el_code"] or "") == ""
    assert not row.get("promoted_at")

    # 血缘边 / 抬证主边账一条都不得落
    assert lab.sql_one("SELECT COUNT(*) c FROM cert_edge_ledger")["c"] == 0
    assert lab.sql_one("SELECT COUNT(*) c FROM cert_promotion")["c"] == 0

    # 正式证计数不增；草稿标记不解（草稿档计数在失败抬证前后保持不变）
    after_summary = lab.json("GET", "/api/certs/summary")[1]
    assert after_summary.get("formal_count", after_summary["by_status"].get("正式", 0)) == 0
    assert after_summary["by_status"].get("草稿", 0) == before_summary["by_status"].get("草稿", 0)


def test_empty_el_code_also_rejected_with_copy(lab):
    cert = lab.create_draft_cert(cert_no="DRAFT-CERT-H-CODE", batch="BATCH-H-CODE")
    lab.seed_chain("BATCH-H-CODE", frame_no="FRAM-H-CODE", el_no="EL-H-CODE")
    body = lab.promote_body(cert, chamber_no="CHAMBER-C-1", el_code="")
    st, data = lab.json("POST", "/api/certs/promote", body)
    assert st == 400, data
    assert "EL" in data["error"] and "口令" in data["error"]
    row = lab.sql_one("SELECT status, el_code FROM lamin_cert WHERE id=?", (cert["id"],))
    assert row["status"] == "草稿" and not row["el_code"]


def test_both_slots_empty_rejected(lab):
    cert = lab.create_draft_cert(cert_no="DRAFT-CERT-H-BOTH", batch="BATCH-H-BOTH")
    st, data = lab.json("POST", "/api/certs/promote",
                         {"cert_id": cert["id"], "chamber_no": "", "chamber_hash": "", "el_code": ""})
    assert st == 400, data
    assert "缺边" in data["error"]
    assert lab.sql_one("SELECT status FROM lamin_cert WHERE id=?", (cert["id"],))["status"] == "草稿"


# ---------------------------------------------------------------------------
# 2. 旧通用状态口的偷抬后门也必须同拦（草稿 -> 正式 不得绕过边槽）
# ---------------------------------------------------------------------------
def test_legacy_status_backdoor_to_formal_is_blocked(lab):
    cert = lab.create_draft_cert()
    # 旧骨架：/api/certs/{id}/status 直接把 status 置为 正式，无任何边写入。
    st, data = lab.json("POST", f"/api/certs/{cert['id']}/status", {"status": "正式"})
    assert st == 400, data
    row = lab.sql_one("SELECT status FROM lamin_cert WHERE id=?", (cert["id"],))
    assert row["status"] == "草稿"
    assert lab.sql_one("SELECT COUNT(*) c FROM cert_promotion")["c"] == 0


def test_legacy_create_cannot_dress_draft_as_formal(lab):
    st, data = lab.json("POST", "/api/certs", {
        "cert_no": "DRAFT-CERT-FAKE", "batch_no": "BATCH-FAKE",
        "power_w": 100, "status": "正式",
    })
    assert st == 400, data
    assert lab.sql_one("SELECT COUNT(*) c FROM lamin_cert WHERE cert_no='DRAFT-CERT-FAKE'")["c"] == 0


# ---------------------------------------------------------------------------
# 3. 齐套抬正：同一事务跨表双写，联查账实同源，徽亮
# ---------------------------------------------------------------------------
def test_complete_promotion_writes_main_registry_and_bloodline_edges_atomically(lab):
    cert = lab.create_draft_cert(cert_no="DRAFT-CERT-OK", batch="BATCH-A-01")
    lab.seed_chain("BATCH-A-01", frame_no="FRAM-A-01", el_no="EL-A-01")

    # 哈希摘要由网关按规范口径生成（腔号附页/哈希槽同源）
    st, h = lab.json("POST", "/api/certs/chamber-hash",
                     {"batch_no": "BATCH-A-01", "chamber_no": "CHAMBER-A-09",
                      "cert_no": "DRAFT-CERT-OK"})
    assert st == 200 and len(h["chamber_hash"]) == 64, h
    body = lab.promote_body(cert, chamber_no="CHAMBER-A-09",
                            chamber_hash=h["chamber_hash"], el_code="EL-PASS-A-7")
    st, data = lab.json("POST", "/api/certs/promote", body)
    assert st == 200, data

    view = data["item"]
    assert view["status"] == "正式"
    assert view["formal"] is True and view["sealed"] is True
    assert view["badge_state"] == "on"
    assert view["badge_text"] == "已签章"
    assert view["outbound_badge"] == "on"
    assert view["missing_edges"] == []

    # 主边证册槽位
    row = lab.sql_one("SELECT * FROM lamin_cert WHERE id=?", (cert["id"],))
    assert row["status"] == "正式"
    assert row["chamber_no"] == "CHAMBER-A-09"
    assert row["chamber_hash"] == h["chamber_hash"]
    assert row["el_code"] == "EL-PASS-A-7"
    assert row["promoted_at"] and row["promote_actor"] == "dispatcher"

    # 腔号哈希 / EL 口令两条血缘边同事务落账
    edges = lab.sql_all(
        "SELECT * FROM cert_edge_ledger WHERE cert_id=? AND source='main' ORDER BY edge_kind",
        (cert["id"],),
    )
    assert {e["edge_kind"] for e in edges} == {"chamber_hash", "el_code"}
    ch_edge = next(e for e in edges if e["edge_kind"] == "chamber_hash")
    el_edge = next(e for e in edges if e["edge_kind"] == "el_code")
    assert ch_edge["edge_value"] == h["chamber_hash"]
    assert el_edge["edge_value"] == "EL-PASS-A-7"
    assert all(e["status"] == "active" for e in edges)

    # 抬证主边账：一证一笔、一批一笔
    promo = lab.sql_one("SELECT * FROM cert_promotion WHERE cert_no=?", ("DRAFT-CERT-OK",))
    assert promo is not None
    assert promo["batch_no"] == "BATCH-A-01"
    assert promo["chamber_hash"] == h["chamber_hash"]
    assert promo["el_code"] == "EL-PASS-A-7"

    # 跨表联查：槽与边账实同源
    joint = data["joint"]
    assert joint["consistent"] is True
    assert joint["hash_same"] is True and joint["code_same"] is True
    assert joint["complete"] is True

    # 正式证计数 +1，目录徽亮
    summary = lab.json("GET", "/api/certs/summary")[1]
    assert summary["formal_count"] == 1
    catalog = lab.json("GET", "/api/certs/catalog")[1]
    cat_item = next(x for x in catalog["items"] if x["cert_no"] == "DRAFT-CERT-OK")
    assert cat_item["badge_state"] == "on"
    assert cat_item["read_ref"].startswith("main:cert:")
    assert h["chamber_hash"][:12] in cat_item["read_ref"]
    assert "el_code=set" in cat_item["read_ref"]

    # 审计与业务同事务留痕
    aud = lab.sql_one("SELECT COUNT(*) c FROM audit_log WHERE table_name='lamin_cert' AND action='promote'")
    assert aud["c"] == 1


def test_hash_mismatch_is_rejected_without_writes(lab):
    cert = lab.create_draft_cert(cert_no="DRAFT-CERT-BADH", batch="BATCH-BADH")
    body = lab.promote_body(cert, chamber_no="CH-X", chamber_hash="0" * 64, el_code="EL-X")
    st, data = lab.json("POST", "/api/certs/promote", body)
    assert st == 400, data
    assert "哈希" in data["error"]
    assert lab.sql_one("SELECT status FROM lamin_cert WHERE id=?", (cert["id"],))["status"] == "草稿"
    assert lab.sql_one("SELECT COUNT(*) c FROM cert_edge_ledger")["c"] == 0


def test_repromote_already_formal_is_conflict(lab):
    cert = lab.create_draft_cert(cert_no="DRAFT-CERT-AGAIN", batch="BATCH-AGAIN")
    lab.seed_chain("BATCH-AGAIN", frame_no="FRAM-AGAIN", el_no="EL-AGAIN")
    body = lab.promote_body(cert, chamber_no="CH-AG")
    assert lab.json("POST", "/api/certs/promote", body)[0] == 200
    st, data = lab.json("POST", "/api/certs/promote", body)
    assert st == 409, data
    assert lab.sql_one("SELECT COUNT(*) c FROM cert_promotion WHERE cert_no='DRAFT-CERT-AGAIN'")["c"] == 1


def test_observer_readonly_session_cannot_promote(lab):
    cert = lab.create_draft_cert()
    body = lab.promote_body(cert)
    st, data = lab.json("POST", "/api/certs/promote", body, token=lab.readonly_token)
    assert st == 403, data
    assert lab.sql_one("SELECT status FROM lamin_cert WHERE id=?", (cert["id"],))["status"] == "草稿"


def test_unauthenticated_promote_is_rejected(lab):
    cert = lab.create_draft_cert()
    st = lab.call("POST", "/api/certs/promote", lab.promote_body(cert), token=None)[0]
    assert st in (401, 403)


# ---------------------------------------------------------------------------
# 4. 前端三拦面的静态接线（签章页 / 腔号附页 / 策略设置）
# ---------------------------------------------------------------------------
def test_cert_page_wires_seal_badge_slots_detail_appendix_and_policy():
    html = (ROOT / "frontend" / "certs.html").read_text(encoding="utf-8")
    js = (ROOT / "frontend" / "js" / "pages" / "certs.js").read_text(encoding="utf-8")
    css = (ROOT / "frontend" / "css" / "pvlamin.css").read_text(encoding="utf-8")
    for marker in ["seal-badge", "promote-cert", "chamber_no", "chamber_hash",
                    "el_code", "qc-checked", "cert-detail", "腔号附页",
                    "btn-promote", "btn-hash"]:
        assert marker in html, f"certs.html 缺少 {marker}"
    for marker in ["/api/certs/promote", "/api/certs/chamber-hash", "/api/certs/catalog",
                   "/api/shadow/intent", "缺边"]:
        assert marker in js, f"certs.js 缺少接线 {marker}"
    assert ".seal-badge.on" in css and ".seal-badge.off" in css
    # 策略设置口必须下发缺边门闩配置
    import sys
    sys.path.insert(0, str(ROOT / "backend"))
    from services.policy import policy_bundle
    pol = policy_bundle()
    assert "cert_edge" in pol
    kinds = {e["kind"] for e in pol["cert_edge"]["required_edges"]}
    assert {"chamber_hash", "el_code"} <= kinds
