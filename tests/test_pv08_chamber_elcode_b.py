# -*- coding: utf-8 -*-
"""pv08 乙侧 · 旁路账册 / 双轨影子证匣 / 物流挂靠单读引用。

覆盖工单条款：
- 乙侧抬证意图落入旁路账册，双写两轨影子证匣，主签章席（lamin_cert）不改；
- 失败测乙：物流挂靠灯误认“缺码证”可挂车 -> 假绿，必须红；
- 抬正后物流闸只读新边哈希与口令齐套的主边读引用；影子空匣进只读归档；
- 禁止正式与影子两套读引用并行；
- 签发目录 / 核验策略设置 / 腔号附页 / 边框挂靠屏 / 层压核验闸同拦。
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------------------
# 1. 乙侧意图：旁路账册 + 两轨影子证匣，主册不动
# ---------------------------------------------------------------------------
def test_shadow_intent_double_writes_two_tracks_but_main_desk_unchanged(lab):
    cert = lab.create_draft_cert(cert_no="DRAFT-CERT-SH", batch="BATCH-SH-01")
    before = lab.sql_one("SELECT * FROM lamin_cert WHERE id=?", (cert["id"],))

    st, data = lab.json("POST", "/api/shadow/intent", {
        "cert_id": cert["id"],
        "chamber_no": "CHAMBER-SH-1",
        "chamber_hash": "sha-shadow-placeholder",
        "el_code": "EL-SH-1",
        "note": "乙侧抬证意图",
    })
    assert st == 200, data
    intent = data["intent"]
    assert intent["intent_no"].startswith("INT-")
    assert len(data["boxes"]) == 2
    tracks = {b["track"] for b in data["boxes"]}
    assert tracks == {"track_1", "track_2"}

    ledger = lab.sql_one("SELECT * FROM bypass_ledger WHERE intent_no=?", (intent["intent_no"],))
    assert ledger is not None
    assert ledger["cert_no"] == "DRAFT-CERT-SH"
    assert ledger["result"] == "mirrored"

    boxes = lab.sql_all("SELECT * FROM shadow_cert_box WHERE cert_no='DRAFT-CERT-SH' ORDER BY track")
    assert len(boxes) == 2
    for b in boxes:
        assert b["chamber_hash"] == "sha-shadow-placeholder"
        assert b["el_code"] == "EL-SH-1"
        assert b["intent_status"] == "intent"
        assert b["read_only"] == 0
        assert b["box_no"].startswith("BOX-DRAFT-CERT-SH-")

    # 主签章席一字不改：仍是缺边草稿，影子槽值不得串入主册
    after = lab.sql_one("SELECT * FROM lamin_cert WHERE id=?", (cert["id"],))
    assert after["status"] == "草稿"
    assert (after["chamber_hash"] or "") == ""
    assert (after["el_code"] or "") == ""
    assert after["updated_at"] == before["updated_at"] or after["promoted_at"] is None


def test_shadow_intent_requires_existing_cert_and_write_role(lab):
    st, data = lab.json("POST", "/api/shadow/intent", {"cert_no": "NO-SUCH-CERT"})
    assert st == 400, data
    st2, _ = lab.json("POST", "/api/shadow/intent", {"cert_id": 1}, token=lab.readonly_token)
    assert st2 == 403


# ---------------------------------------------------------------------------
# 2. 失败测乙：缺 EL 口令的证，物流挂靠灯绝不能假绿挂车
# ---------------------------------------------------------------------------
def test_logistics_lamp_red_for_missing_code_cert_even_with_frame(lab):
    # 构造“半套边”证：腔号哈希槽有值、EL 口令槽空，但状态仍草稿；
    # 同批边框封装已完成（挂靠物理条件具备）——最易触发误认假绿。
    cert = lab.create_draft_cert(cert_no="DRAFT-CERT-NOCODE", batch="BATCH-NOCODE")
    lab.seed_chain("BATCH-NOCODE", frame_no="FRAM-NOCODE", el_no="EL-NOCODE")
    lab.sql_exec(
        "UPDATE lamin_cert SET chamber_no=?, chamber_hash=? WHERE id=?",
        ("CHAMBER-NC-1", lab.chamber_hash("BATCH-NOCODE", "CHAMBER-NC-1", "DRAFT-CERT-NOCODE"), cert["id"]),
    )

    st, board = lab.json("GET", "/api/gate/logistics")
    assert st == 200, board
    assert board["source"] == "main-cert-edge-ledger"
    item = next(i for i in board["items"] if i["cert_no"] == "DRAFT-CERT-NOCODE")
    assert item["lamp"] == "red"
    assert item["attach_ok"] is False
    assert item["hitchable"] is False
    assert "el_code" in item["missing_edges"]
    assert any("EL" in r and "口令" in r for r in item["reasons"])
    # 物流核验（可挂车）列表拉不到该证
    assert all(v["cert_no"] != "DRAFT-CERT-NOCODE" for v in board["verified"])
    assert not any(ref and "DRAFT-CERT-NOCODE" in ref for ref in board["read_refs"])
    assert board["counts"]["red"] >= 1


def test_logistics_lamp_red_for_bare_draft_and_unpromoted_half_edge(lab):
    bare = lab.create_draft_cert(cert_no="DRAFT-CERT-BARE", batch="BATCH-BARE")
    lab.seed_chain("BATCH-BARE", frame_no="FRAM-BARE", el_no="EL-BARE")
    # 双槽都有值但状态仍是草稿（绕过抬正口的脏数据）也不得绿
    half = lab.create_draft_cert(cert_no="DRAFT-CERT-HALF", batch="BATCH-HALF")
    lab.seed_chain("BATCH-HALF", frame_no="FRAM-HALF", el_no="EL-HALF")
    h = lab.chamber_hash("BATCH-HALF", "CH-HALF", "DRAFT-CERT-HALF")
    lab.sql_exec("UPDATE lamin_cert SET chamber_no=?, chamber_hash=?, el_code=? WHERE id=?",
                 ("CH-HALF", h, "EL-HALF-1", half["id"]))

    board = lab.json("GET", "/api/gate/logistics")[1]
    by_no = {i["cert_no"]: i for i in board["items"]}
    assert by_no["DRAFT-CERT-BARE"]["lamp"] == "red"
    assert by_no["DRAFT-CERT-BARE"]["attach_ok"] is False
    assert by_no["DRAFT-CERT-HALF"]["lamp"] == "red"
    assert by_no["DRAFT-CERT-HALF"]["reasons"] and any("正式" in r for r in by_no["DRAFT-CERT-HALF"]["reasons"])
    assert {v["cert_no"] for v in board["verified"]}.isdisjoint(
        {"DRAFT-CERT-BARE", "DRAFT-CERT-HALF"})


# ---------------------------------------------------------------------------
# 3. 抬正后：物流闸只读主边齐套引用，灯绿、可挂车
# ---------------------------------------------------------------------------
def test_logistics_green_after_main_promote_reads_single_main_ref(lab):
    cert = lab.create_draft_cert(cert_no="DRAFT-CERT-GREEN", batch="BATCH-GREEN")
    lab.seed_chain("BATCH-GREEN", frame_no="FRAM-GREEN", el_no="EL-GREEN")
    body = lab.promote_body(cert, chamber_no="CHAMBER-G-1", el_code="EL-GREEN-9")
    assert lab.json("POST", "/api/certs/promote", body)[0] == 200

    board = lab.json("GET", "/api/gate/logistics")[1]
    item = next(i for i in board["items"] if i["cert_no"] == "DRAFT-CERT-GREEN")
    assert item["lamp"] == "green"
    assert item["attach_ok"] is True and item["hitchable"] is True
    assert item["frame_no"] == "FRAM-GREEN"
    assert item["read_ref"].startswith("main:cert:")
    assert body["chamber_hash"][:12] in item["read_ref"]

    verified_nos = [v["cert_no"] for v in board["verified"]]
    assert "DRAFT-CERT-GREEN" in verified_nos
    refs_for = [r for r in board["read_refs"] if "DRAFT-CERT-GREEN" in r]
    assert len(refs_for) == 1  # 正式与影子不得两套读引用并行
    assert refs_for[0].startswith("main:")
    assert not any("shadow" in r.lower() for r in board["read_refs"])


def test_missing_frame_link_keeps_lamp_red_even_with_complete_edges(lab):
    cert = lab.create_draft_cert(cert_no="DRAFT-CERT-NOFRAME", batch="BATCH-NOFRAME")
    # 故意不 seed frame_pack
    body = lab.promote_body(cert, chamber_no="CH-NF", el_code="EL-NF")
    assert lab.json("POST", "/api/certs/promote", body)[0] == 200
    board = lab.json("GET", "/api/gate/logistics")[1]
    item = next(i for i in board["items"] if i["cert_no"] == "DRAFT-CERT-NOFRAME")
    assert item["lamp"] == "red"
    assert item["attach_ok"] is False
    assert any("边框" in r for r in item["reasons"])


# ---------------------------------------------------------------------------
# 4. 影子空匣：抬正后只读归档；物流永远不读影子轨
# ---------------------------------------------------------------------------
def test_shadow_empty_box_archived_readonly_after_formal_promotion(lab):
    cert = lab.create_draft_cert(cert_no="DRAFT-CERT-ARCH", batch="BATCH-ARCH")
    lab.seed_chain("BATCH-ARCH", frame_no="FRAM-ARCH", el_no="EL-ARCH")
    # 乙侧先登记一个“空匣”意图（槽全空也允许落旁路账）
    st, intent_data = lab.json("POST", "/api/shadow/intent", {"cert_id": cert["id"]})
    assert st == 200, intent_data
    assert all(b["el_code"] == "" and b["chamber_hash"] == "" for b in intent_data["boxes"])

    # 甲侧主册齐套抬正
    body = lab.promote_body(cert, chamber_no="CH-ARCH", el_code="EL-ARCH-1")
    assert lab.json("POST", "/api/certs/promote", body)[0] == 200

    boxes = lab.json("GET", "/api/shadow/boxes")[1]["items"]
    mine = [b for b in boxes if b["cert_no"] == "DRAFT-CERT-ARCH"]
    assert len(mine) == 2
    assert all(b["intent_status"] == "archived" and b["read_only"] == 1 for b in mine)
    ledger = lab.sql_one("SELECT result FROM bypass_ledger WHERE cert_no='DRAFT-CERT-ARCH'")
    assert ledger["result"] == "archived"

    # 物流闸仍只有主边一套读引用；影子匣引用不得混入
    board = lab.json("GET", "/api/gate/logistics")[1]
    refs = [r for r in board["read_refs"] if "DRAFT-CERT-ARCH" in r]
    assert len(refs) == 1 and refs[0].startswith("main:")
    shadow_refs = [f"shadow-archive:{b['box_no']}" for b in mine]
    assert not any(sr in board["read_refs"] for sr in shadow_refs)


def test_gate_board_and_snapshot_carry_same_cert_gate_view(lab):
    cert = lab.create_draft_cert(cert_no="DRAFT-CERT-GATE", batch="BATCH-GATE")
    board = lab.json("GET", "/api/gate/board")[1]
    assert "logistics" in board and "items" in board["logistics"]
    snap = lab.json("GET", "/api/gate/snapshot?ref=BATCH-GATE")[1]
    assert "cert_gate" in snap
    cg = snap["cert_gate"]
    assert any(i["cert_no"] == "DRAFT-CERT-GATE" for i in cg["catalog"])
    # triage 必须把缺边证列为阻断项
    tri = lab.json("GET", "/api/gate/triage")[1]
    assert any(i.get("ref") == "DRAFT-CERT-GATE" and i.get("kind") == "缺边" for i in tri["items"])


# ---------------------------------------------------------------------------
# 5. EL 检测席：合格口令台账（口令有出处、可记账）
# ---------------------------------------------------------------------------
def test_el_seat_issues_and_lists_passcode(lab):
    lab.seed_chain("BATCH-ELP", el_no="EL-ELP")
    st, data = lab.json("POST", "/api/els/passcode", {"batch_no": "BATCH-ELP", "el_no": "EL-ELP"})
    assert st == 200, data
    code = data["item"]["el_code"]
    assert code
    listed = lab.json("GET", "/api/els/passcodes")[1]["items"]
    assert any(p["el_code"] == code and p["batch_no"] == "BATCH-ELP" for p in listed)
    # observer 只读不能发口令
    assert lab.json("POST", "/api/els/passcode", {"batch_no": "BATCH-ELP"}, token=lab.readonly_token)[0] == 403


# ---------------------------------------------------------------------------
# 6. 前端三屏接线：边框挂靠屏 + EL 席口令台账
# ---------------------------------------------------------------------------
def test_frame_page_has_logistics_attachment_surface():
    html = (ROOT / "frontend" / "frames.html").read_text(encoding="utf-8")
    js = (ROOT / "frontend" / "js" / "pages" / "frames.js").read_text(encoding="utf-8")
    assert "logistics-board" in html and "物流挂靠" in html
    assert "/api/gate/logistics" in js
    css = (ROOT / "frontend" / "css" / "pvlamin.css").read_text(encoding="utf-8")
    assert ".lamp" in css and ".lamp.green" in css and ".lamp.red" in css


def test_el_page_has_passcode_ledger_surface():
    html = (ROOT / "frontend" / "els.html").read_text(encoding="utf-8")
    js = (ROOT / "frontend" / "js" / "pages" / "els.js").read_text(encoding="utf-8")
    assert "passcode" in html.lower() or "口令" in html
    assert "/api/els/passcode" in js or "/api/els/passcodes" in js
