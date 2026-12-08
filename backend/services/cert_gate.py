# -*- coding: utf-8 -*-
"""pv08 腔号哈希 + EL 合格口令 · 抬证门闩（甲侧主边 / 乙侧影子 / 争用仲裁）。

铁律（工单）：
1. 草稿签不得装扮正式；抬证入正式集合必须在**同一事务**内同写
   lamin_cert 主边槽、cert_edge_ledger 两条血缘边（腔号哈希 / EL 口令）、
   cert_promotion 批次主边账；任一缺边整笔回滚。
2. 同批双人并发抬证只允一笔：BEGIN IMMEDIATE 串行化 +
   cert_promotion.batch_no/cert_no UNIQUE + 条件 UPDATE 三重仲裁，负方 409。
3. 乙侧抬证意图只落 bypass_ledger + shadow_cert_box 双轨影子匣，
   主签章席 lamin_cert 不改；抬正后影子匣只读归档。
4. 物流挂靠/核验闸只读主边齐套读引用（main:cert:...），
   影子轨永不提供并行读引用；缺码/缺哈希/草稿一律红灯不可挂车。
"""
from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
from typing import Any

from db import connect, now_iso

PRODUCT = "cc-pvlamin-lab"

DRAFT_STATUS = "草稿"
FORMAL_STATUS = "正式"
FORMAL_STATUSES = {"正式", "已签发"}

EDGE_CHAMBER = "chamber_hash"
EDGE_EL = "el_code"

REQUIRED_EDGES: list[dict[str, str]] = [
    {
        "kind": EDGE_CHAMBER,
        "slot": EDGE_CHAMBER,
        "label": "层压腔编号哈希摘要",
        "empty_hint": "腔号哈希槽为空",
    },
    {
        "kind": EDGE_EL,
        "slot": EDGE_EL,
        "label": "EL合格口令",
        "empty_hint": "EL合格口令槽为空",
    },
]

SHADOW_TRACKS = ("track_1", "track_2")

# 三个假绿面 + 腔号附页 + 策略设置，必须共用本模块同一判定。
BLOCK_SURFACES = [
    "签章主册/页眉外发徽",
    "签发目录",
    "核验策略设置",
    "腔号附页",
    "边框挂靠/物流核验屏",
    "层压核验闸",
]


class CertGateError(ValueError):
    """缺边/核验失败等 400 类门闩错误。"""

    http_status = 400


class PromotionConflict(CertGateError):
    """并发争用 / 重复抬证 409。"""

    http_status = 409


# ---------------------------------------------------------------------------
# 口径与文案（前端哈希预览口与抬证口共用，保证账实同源）
# ---------------------------------------------------------------------------
def chamber_digest(batch_no: str, chamber_no: str, cert_no: str = "") -> str:
    """层压腔编号摘要：对 批次|腔号|证号 规范串做 SHA-256。"""
    raw = f"pvlamin-chamber|{str(batch_no or '').strip()}|{str(chamber_no or '').strip()}|{str(cert_no or '').strip()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def missing_edge_copy(cert_no: str, missing: list[str]) -> str:
    labels = "、".join(missing)
    return (
        f"缺边拒抬（证号 {cert_no}）：{labels}未入账；"
        "腔号哈希摘要与EL合格口令须同事务写入主边账，草稿签不得装扮正式，本次抬证整笔回滚。"
    )


def cert_policy() -> dict[str, Any]:
    return {
        "product": PRODUCT,
        "draft_status": DRAFT_STATUS,
        "formal_status": FORMAL_STATUS,
        "formal_statuses": sorted(FORMAL_STATUSES),
        "required_edges": REQUIRED_EDGES,
        "one_formal_per_batch": True,
        "atomic_cross_table_write": [
            "lamin_cert(主边槽)",
            "cert_edge_ledger(chamber_hash)",
            "cert_edge_ledger(el_code)",
            "cert_promotion(批次主边账)",
        ],
        "read_source": "main-cert-edge-ledger",
        "shadow_tracks": list(SHADOW_TRACKS),
        "shadow_read_reference_allowed": False,
        "block_surfaces": BLOCK_SURFACES,
        "missing_copy_rule": "缺边即拒入正式集合",
    }


# ---------------------------------------------------------------------------
# 联读视图：主册槽位 + 血缘边账 联合判定（所有读面唯一事实源）
# ---------------------------------------------------------------------------
def _edge_map(conn: sqlite3.Connection, cert_id: int) -> dict[str, dict]:
    rows = conn.execute(
        "SELECT * FROM cert_edge_ledger WHERE cert_id=? AND source='main' AND status='active'",
        (cert_id,),
    ).fetchall()
    return {r["edge_kind"]: dict(r) for r in rows}


def authoritative_ref(cert: dict[str, Any], chamber_hash: str, el_code: str) -> str:
    """物流闸只读的齐套读引用：指向新边哈希与口令齐套状态。"""
    return (
        f"main:cert:{cert['id']}:{cert['cert_no']}:"
        f"chamber_hash={str(chamber_hash or '')[:12]}:"
        f"el_code={'set' if str(el_code or '') else 'empty'}"
    )


def cert_view(conn: sqlite3.Connection, row: sqlite3.Row | dict) -> dict[str, Any]:
    """把 lamin_cert 行渲染成签章/目录/附页/物流共用的齐套视图。"""
    c = dict(row)
    edges = _edge_map(conn, c["id"])

    slot_ch = str(c.get("chamber_hash") or "")
    slot_code = str(c.get("el_code") or "")
    edge_ch = str(edges.get(EDGE_CHAMBER, {}).get("edge_value") or "")
    edge_code = str(edges.get(EDGE_EL, {}).get("edge_value") or "")

    # 账实同源：槽位与血缘边任一有值即以边账为准做齐套判定，且要求一致。
    chamber_hash = slot_ch or edge_ch
    el_code = slot_code or edge_code

    missing_kinds: list[str] = []
    missing_labels: list[str] = []
    for spec in REQUIRED_EDGES:
        value = chamber_hash if spec["kind"] == EDGE_CHAMBER else el_code
        if not value:
            missing_kinds.append(spec["kind"])
            missing_labels.append(spec["label"])

    status = str(c.get("status") or DRAFT_STATUS)
    formal = status in FORMAL_STATUSES
    edges_complete = not missing_kinds
    sealed = formal and edges_complete

    if sealed:
        badge_state, badge_text, outbound = "on", "已签章", "on"
    elif formal and not edges_complete:
        badge_state, badge_text, outbound = "broken", "正式缺边·禁发", "off"
    else:
        badge_state, badge_text, outbound = "off", "草稿·未签章", "off"

    detail = (
        "齐套：腔号哈希摘要与EL合格口令已同事务入账，可入正式集合。"
        if sealed
        else missing_edge_copy(c.get("cert_no", "?"), missing_labels or ["状态非正"])
    )

    return {
        **c,
        "edges": {
            EDGE_CHAMBER: edges.get(EDGE_CHAMBER),
            EDGE_EL: edges.get(EDGE_EL),
        },
        "chamber_hash": chamber_hash,
        "el_code": el_code,
        "missing_edges": missing_kinds,
        "missing_labels": missing_labels,
        "edges_complete": edges_complete,
        "formal": formal,
        "sealed": sealed,
        "badge_state": badge_state,
        "badge_text": badge_text,
        "outbound_badge": outbound,
        "detail_text": detail,
        "read_ref": authoritative_ref(c, chamber_hash, el_code) if edges_complete else "",
        # 账实同源核对结果
        "ledger_consistent": (
            (not slot_ch or not edge_ch or slot_ch == edge_ch)
            and (not slot_code or not edge_code or slot_code == edge_code)
        ),
    }


def catalog(limit: int = 500) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM lamin_cert ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [cert_view(conn, r) for r in rows]


def get_cert_view(cert_id: int | None = None, cert_no: str | None = None) -> dict[str, Any] | None:
    with connect() as conn:
        if cert_id is not None:
            row = conn.execute("SELECT * FROM lamin_cert WHERE id=?", (cert_id,)).fetchone()
        else:
            row = conn.execute("SELECT * FROM lamin_cert WHERE cert_no=?", (cert_no,)).fetchone()
        return cert_view(conn, row) if row else None


def joint_verify(cert_no: str) -> dict[str, Any]:
    """跨表联查：主册槽位 vs 血缘边账 vs 抬证主边账，账实同源。"""
    with connect() as conn:
        row = conn.execute("SELECT * FROM lamin_cert WHERE cert_no=?", (cert_no,)).fetchone()
        if row is None:
            raise CertGateError(f"证书不存在: {cert_no}")
        view = cert_view(conn, row)
        promo = conn.execute(
            "SELECT * FROM cert_promotion WHERE cert_no=?", (cert_no,)
        ).fetchone()
        ch_edge = view["edges"].get(EDGE_CHAMBER) or {}
        el_edge = view["edges"].get(EDGE_EL) or {}
        hash_same = bool(view["chamber_hash"]) and view["chamber_hash"] == ch_edge.get("edge_value") == row["chamber_hash"]
        code_same = bool(view["el_code"]) and view["el_code"] == el_edge.get("edge_value") == row["el_code"]
        promo_same = (
            promo is not None
            and promo["chamber_hash"] == row["chamber_hash"]
            and promo["el_code"] == row["el_code"]
        )
        return {
            "cert_no": cert_no,
            "slot_chamber_hash": row["chamber_hash"],
            "edge_chamber_hash": ch_edge.get("edge_value") or "",
            "promo_chamber_hash": promo["chamber_hash"] if promo else "",
            "slot_el_code": row["el_code"],
            "edge_el_code": el_edge.get("edge_value") or "",
            "promo_el_code": promo["el_code"] if promo else "",
            "hash_same": bool(hash_same),
            "code_same": bool(code_same),
            "promotion_aligned": bool(promo_same),
            "complete": view["edges_complete"] and view["formal"],
            "consistent": bool(hash_same and code_same and promo_same and view["ledger_consistent"]),
        }


# ---------------------------------------------------------------------------
# 甲侧：抬证（事务核心）
# ---------------------------------------------------------------------------
def _resolve_cert(conn: sqlite3.Connection, cert_id: int | None, cert_no: str | None) -> sqlite3.Row:
    if cert_id is not None:
        row = conn.execute("SELECT * FROM lamin_cert WHERE id=?", (int(cert_id),)).fetchone()
    elif cert_no:
        row = conn.execute("SELECT * FROM lamin_cert WHERE cert_no=?", (str(cert_no),)).fetchone()
    else:
        raise CertGateError("必须指定 cert_id 或 cert_no")
    if row is None:
        raise CertGateError("证书不存在，无法抬证")
    return row


def promote_cert(
    *,
    cert_id: int | None = None,
    cert_no: str | None = None,
    chamber_no: str = "",
    chamber_hash: str = "",
    el_code: str = "",
    actor: str = "dispatcher",
    qc_checked: bool = False,
    note: str = "",
) -> dict[str, Any]:
    """缺边整笔回滚；齐套则同事务写主册+两边血缘+批次抬证账并归档影子匣。"""
    chamber_no = str(chamber_no or "").strip()
    chamber_hash = str(chamber_hash or "").strip()
    el_code = str(el_code or "").strip()
    actor = str(actor or "dispatcher")

    conn = connect()
    resolved_id: int | None = None
    cert_no_resolved = ""
    batch_no = ""
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = _resolve_cert(conn, cert_id, cert_no)
        resolved_id = int(row["id"])
        cert_id = resolved_id  # 后续一律以主册真实主键为准
        cert_no_resolved = str(row["cert_no"])
        batch_no = str(row["batch_no"])
        ts = now_iso()

        if str(row["status"]) in FORMAL_STATUSES:
            raise PromotionConflict(
                f"{cert_no_resolved} 已抬正入正式集合，禁止重复抬证"
            )

        # ---- 缺边校验（在任何业务写入之前；错误文案落到签章详情）----
        missing_labels: list[str] = []
        if not chamber_no:
            missing_labels.append("层压腔编号(chamber_no)为空")
        if not chamber_hash:
            missing_labels.append("层压腔编号哈希摘要槽(chamber_hash)为空")
        if not el_code:
            missing_labels.append("EL合格口令槽(el_code)为空")
        if missing_labels:
            raise CertGateError(missing_edge_copy(cert_no_resolved, missing_labels))

        expected = chamber_digest(batch_no, chamber_no, cert_no_resolved)
        if chamber_hash != expected:
            raise CertGateError(
                f"腔号哈希摘要与腔号口径不一致（证号 {cert_no_resolved}）；"
                "请用签章页“生成腔号摘要”按同一口径写入哈希槽"
            )

        # ---- 同批唯一正式签仲裁（应用层预检 + UNIQUE 兜底）----
        sibling = conn.execute(
            "SELECT cert_no FROM cert_promotion WHERE batch_no=? AND cert_id<>?",
            (batch_no, cert_id),
        ).fetchone()
        if sibling is not None:
            raise PromotionConflict(
                f"同批 {batch_no} 已有正式签 {sibling['cert_no']}；"
                "同批双人并发抬证只允一笔，本次请求拒绝"
            )

        # ---- 主边证册：条件更新，仅草稿可抬 ----
        cur = conn.execute(
            "UPDATE lamin_cert SET status=?, chamber_no=?, chamber_hash=?, el_code=?, "
            "promoted_at=?, promote_actor=?, updated_at=? WHERE id=? AND status=?",
            (FORMAL_STATUS, chamber_no, chamber_hash, el_code, ts, actor, ts,
             cert_id, DRAFT_STATUS),
        )
        if cur.rowcount != 1:
            raise PromotionConflict(
                f"{cert_no_resolved} 状态已被其他会话变更，并发抬证冲突，请刷新后重试"
            )

        # ---- 腔号哈希血缘边 ----
        conn.execute(
            "INSERT INTO cert_edge_ledger(cert_id,cert_no,batch_no,edge_kind,edge_slot,"
            "edge_value,edge_digest,source,status,actor,created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (cert_id, cert_no_resolved, batch_no, EDGE_CHAMBER, "chamber_hash",
             chamber_hash, hashlib.sha256(chamber_hash.encode()).hexdigest(),
             "main", "active", actor, ts),
        )
        # ---- EL 口令血缘边 ----
        conn.execute(
            "INSERT INTO cert_edge_ledger(cert_id,cert_no,batch_no,edge_kind,edge_slot,"
            "edge_value,edge_digest,source,status,actor,created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (cert_id, cert_no_resolved, batch_no, EDGE_EL, "el_code",
             el_code, hashlib.sha256(el_code.encode()).hexdigest(),
             "main", "active", actor, ts),
        )
        # ---- 批次主边抬证账（batch_no / cert_no 双 UNIQUE 是争用终审）----
        conn.execute(
            "INSERT INTO cert_promotion(cert_id,cert_no,batch_no,chamber_hash,el_code,"
            "qc_checked,actor,created_at) VALUES (?,?,?,?,?,?,?,?)",
            (cert_id, cert_no_resolved, batch_no, chamber_hash, el_code,
             1 if qc_checked else 0, actor, ts),
        )

        # ---- 乙侧影子空匣随主抬正只读归档（同一事务）----
        conn.execute(
            "UPDATE shadow_cert_box SET intent_status='archived', read_only=1, updated_at=? "
            "WHERE cert_no=? AND intent_status='intent'",
            (ts, cert_no_resolved),
        )
        conn.execute(
            "UPDATE bypass_ledger SET result='archived' WHERE cert_no=? AND result='mirrored'",
            (cert_no_resolved,),
        )

        # ---- 审计血缘同事务留痕 ----
        conn.execute(
            "INSERT INTO audit_log(table_name,row_id,action,detail,actor,created_at) "
            "VALUES (?,?,?,?,?,?)",
            ("lamin_cert", cert_id, "promote",
             f"抬证入正式集合 batch={batch_no} chamber={chamber_no} "
             f"chamber_hash={chamber_hash[:12]} el_code=set qc={1 if qc_checked else 0} "
             f"note={note or ''}",
             actor, ts),
        )
        conn.commit()
    except sqlite3.IntegrityError as exc:
        conn.rollback()
        # UNIQUE(cert_promotion.batch_no/cert_no) 争用终审失败 -> 409 且整笔回滚
        raise PromotionConflict(
            f"同批 {batch_no or row['batch_no']} 抬证并发争用：仅允许一笔正式签，本笔整笔回滚（{exc}）"
        ) from exc
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    view = get_cert_view(cert_id=cert_id)
    if view is None:  # pragma: no cover
        raise CertGateError("抬证后读取失败")
    view["joint"] = joint_verify(cert_no_resolved)
    return view


# ---------------------------------------------------------------------------
# 乙侧：旁路账册 + 双轨影子证匣（主签章席不改）
# ---------------------------------------------------------------------------
def record_shadow_intent(
    *,
    cert_id: int | None = None,
    cert_no: str | None = None,
    chamber_no: str = "",
    chamber_hash: str = "",
    el_code: str = "",
    note: str = "",
    actor: str = "shadow-b",
) -> dict[str, Any]:
    chamber_no = str(chamber_no or "").strip()
    chamber_hash = str(chamber_hash or "").strip()
    el_code = str(el_code or "").strip()
    actor = str(actor or "shadow-b")
    intent_no = "INT-" + secrets.token_hex(8)
    ts = now_iso()
    payload = json.dumps(
        {"cert_id": cert_id, "cert_no": cert_no, "chamber_no": chamber_no,
         "chamber_hash": chamber_hash, "el_code": el_code, "note": note},
        ensure_ascii=False,
    )

    conn = connect()
    resolved_id: int | None = None
    resolved_no = ""
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = _resolve_cert(conn, cert_id, cert_no)
        resolved_id = int(row["id"])
        resolved_no = str(row["cert_no"])
        batch_no = str(row["batch_no"])
        conn.execute(
            "INSERT INTO bypass_ledger(intent_no,cert_no,batch_no,channel,payload,result,actor,created_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (intent_no, resolved_no, batch_no, "shadow-b", payload,
             "mirrored", actor, ts),
        )
        boxes = []
        for track in SHADOW_TRACKS:
            box_no = f"BOX-{resolved_no}-{track}"
            conn.execute(
                "INSERT INTO shadow_cert_box(box_no,intent_no,cert_no,batch_no,track,"
                "chamber_no,chamber_hash,el_code,intent_status,read_only,actor,created_at,updated_at)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(cert_no, track) DO UPDATE SET intent_no=excluded.intent_no,"
                "chamber_no=excluded.chamber_no, chamber_hash=excluded.chamber_hash,"
                "el_code=excluded.el_code, intent_status='intent', read_only=0, "
                "actor=excluded.actor, updated_at=excluded.updated_at",
                (box_no, intent_no, resolved_no, batch_no, track,
                 chamber_no, chamber_hash, el_code, "intent", 0, actor, ts, ts),
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    with connect() as conn2:
        ledger = dict(conn2.execute(
            "SELECT * FROM bypass_ledger WHERE intent_no=?", (intent_no,)
        ).fetchone())
        box_rows = [dict(r) for r in conn2.execute(
            "SELECT * FROM shadow_cert_box WHERE intent_no=? ORDER BY track", (intent_no,)
        ).fetchall()]
        main_row = dict(conn2.execute("SELECT * FROM lamin_cert WHERE id=?", (resolved_id,)).fetchone())
    return {
        "intent": ledger,
        "boxes": box_rows,
        "main_cert": main_row,
        "main_changed": False,
    }


def shadow_boxes(limit: int = 500) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM shadow_cert_box ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["read_ref"] = f"shadow-archive:{d['box_no']}" if d["intent_status"] == "archived" else ""
            out.append(d)
        return out


# ---------------------------------------------------------------------------
# 物流挂靠 / 核验闸：唯一主边读模型
# ---------------------------------------------------------------------------
def logistics_board() -> dict[str, Any]:
    with connect() as conn:
        cert_rows = conn.execute("SELECT * FROM lamin_cert ORDER BY id DESC").fetchall()
        frame_rows = conn.execute("SELECT * FROM frame_pack ORDER BY id DESC").fetchall()
        frames_by_batch: dict[str, dict] = {}
        for fr in frame_rows:
            frames_by_batch.setdefault(fr["batch_no"], dict(fr))

        items: list[dict[str, Any]] = []
        verified: list[dict[str, Any]] = []
        read_refs: list[str] = []
        green = red = 0

        for r in cert_rows:
            v = cert_view(conn, r)
            frame = frames_by_batch.get(v["batch_no"])
            frame_linked = bool(frame) and str(frame.get("status") or "") not in {"未封", "失败", "草稿"}

            reasons: list[str] = []
            if not v["formal"]:
                reasons.append(f"证状态为「{v['status']}」，尚未抬正入正式集合，禁止物流核验挂车")
            for label in v["missing_labels"]:
                reasons.append(f"缺边：{label}未入账，挂靠灯红")
            if v["formal"] and v["edges_complete"] and not frame_linked:
                reasons.append("边框封装无有效挂靠记录（frame_pack 缺失或未封）")

            attach_ok = bool(v["sealed"] and frame_linked)
            lamp = "green" if attach_ok else "red"
            if attach_ok:
                green += 1
            else:
                red += 1

            item = {
                "cert_no": v["cert_no"],
                "cert_id": v["id"],
                "batch_no": v["batch_no"],
                "status": v["status"],
                "lamp": lamp,
                "attach_ok": attach_ok,
                "hitchable": attach_ok,
                "formal": v["formal"],
                "edges_complete": v["edges_complete"],
                "missing_edges": v["missing_edges"],
                "missing_labels": v["missing_labels"],
                "reasons": reasons,
                "frame_no": frame["frame_no"] if frame else "",
                "frame_status": frame["status"] if frame else "",
                "read_ref": v["read_ref"] if attach_ok else "",
                "source": "main-cert-edge-ledger",
                "badge_state": v["badge_state"],
                "detail_text": v["detail_text"],
            }
            items.append(item)
            if attach_ok:
                verified.append({
                    "cert_no": item["cert_no"],
                    "batch_no": item["batch_no"],
                    "frame_no": item["frame_no"],
                    "read_ref": item["read_ref"],
                })
                read_refs.append(item["read_ref"])

    return {
        "title": "物流挂靠核验列表",
        "source": "main-cert-edge-ledger",
        "read_reference_policy": "仅读主边腔号哈希+EL口令齐套引用；影子证匣不提供读引用",
        "items": items,
        "verified": verified,
        "read_refs": read_refs,
        "counts": {"green": green, "red": red, "total": len(items)},
    }


def reference_index() -> dict[str, Any]:
    """读引用总账：main 为唯一生效读轨；shadow_archive 仅只读归档可查。"""
    board = logistics_board()
    return {
        "main": board["read_refs"],
        "shadow_archive": [b["read_ref"] for b in shadow_boxes() if b["read_ref"]],
        "parallel_read_allowed": False,
    }


def cert_gate_bundle(ref: str = "") -> dict[str, Any]:
    cat = catalog()
    board = logistics_board()
    focused = None
    if ref:
        focused = next((c for c in cat if c["cert_no"] == ref or c["batch_no"] == ref), None)
    return {
        "policy": cert_policy(),
        "catalog": cat,
        "logistics": board,
        "reference_index": reference_index(),
        "focused": focused,
        "summary": {
            "total": len(cat),
            "formal": sum(1 for c in cat if c["formal"]),
            "sealed": sum(1 for c in cat if c["sealed"]),
            "missing_edge": sum(1 for c in cat if not c["sealed"]),
        },
    }
