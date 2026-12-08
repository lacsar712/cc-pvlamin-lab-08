# -*- coding: utf-8 -*-
"""联读门闩 · 光伏层压台（pv08：层压核验闸与签章主册共用 cert_gate 事实源）。"""
from __future__ import annotations
from typing import Any
from db import connect
from services import cert_gate


def snapshot(ref: str = "") -> dict[str, Any]:
    with connect() as conn:
        packs = {
        "glasses": conn.execute("SELECT * FROM glass_inbound ORDER BY id DESC LIMIT 8").fetchall(),
        "strings": conn.execute("SELECT * FROM string_layout ORDER BY id DESC LIMIT 8").fetchall(),
        "batches": conn.execute("SELECT * FROM lamin_batch ORDER BY id DESC LIMIT 8").fetchall(),
        "vacuums": conn.execute("SELECT * FROM vacuum_segment ORDER BY id DESC LIMIT 8").fetchall(),
        "cures": conn.execute("SELECT * FROM cure_zone ORDER BY id DESC LIMIT 8").fetchall(),
        "els": conn.execute("SELECT * FROM el_inspect ORDER BY id DESC LIMIT 8").fetchall(),
        "frames": conn.execute("SELECT * FROM frame_pack ORDER BY id DESC LIMIT 8").fetchall(),
        "certs": conn.execute("SELECT * FROM lamin_cert ORDER BY id DESC LIMIT 8").fetchall(),
        }
    out = {k: [dict(r) for r in rows] for k, rows in packs.items()}
    checks = []
    for k, rows in out.items():
        ok = bool(rows)
        checks.append({
            "title": k,
            "ok": ok,
            "detail": ("已有记录" if ok else "尚无记录") + (f" · 引用={ref}" if ref else ""),
        })
    # pv08 腔号哈希 + EL 口令齐套检查（层压核验闸第三只眼，与签章/物流同源）
    cg = cert_gate.cert_gate_bundle(ref)
    for c in cg["catalog"]:
        if not c["sealed"]:
            checks.append({
                "title": f"cert-edge:{c['cert_no']}",
                "ok": False,
                "detail": c["detail_text"],
            })
        else:
            checks.append({
                "title": f"cert-edge:{c['cert_no']}",
                "ok": True,
                "detail": f"腔号哈希与EL口令齐套 · 读引用 {c['read_ref']}",
            })
    from services.rules import rules_bundle
    return {
        "ref": ref,
        "pages": out,
        "rules": rules_bundle(),
        "cert_gate": cg,
        "readiness": {
            "summary_zh": "联读齐套概览：八工序有册 + 出厂签腔号哈希/EL口令双边齐套方可抬正挂车",
            "checks": checks,
        },
    }


def triage() -> dict[str, Any]:
    items = []
    snap = snapshot()
    for c in snap["readiness"]["checks"]:
        if not c["ok"]:
            kind = "缺边" if str(c["title"]).startswith("cert-edge:") else "缺册"
            ref = c["title"].split(":", 1)[1] if kind == "缺边" else c["title"]
            items.append({"kind": kind, "ref": ref, "text": c["detail"]})
    from services.rules import all_rule_entries
    for e in all_rule_entries():
        if e.get("status") in {"草稿", "试硫", "试排", "试压", "试灰", "试酸", "失败"}:
            items.append({"kind": "规则提示", "ref": e["slug"], "text": e["hint"]})
    return {"count": len(items), "items": items}


def board() -> dict[str, Any]:
    t = triage()
    from services.rules import rules_bundle
    return {
        "title": '光伏层压台',
        "triage": t,
        "chain": '玻璃到料 → 串焊排版 → 层压批 → 抽真空段 → 固化温区 → EL 检测 → 边框封装 → 出厂层压签',
        "rules": rules_bundle(),
        # 物流挂靠屏数据直接挂在闸板上，三屏同一判定
        "logistics": cert_gate.logistics_board(),
        "cert_policy": cert_gate.cert_policy(),
    }
