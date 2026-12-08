# -*- coding: utf-8 -*-
"""光伏层压台 · 行业规则册（pv08：门闩文案与层压腔哈希/EL口令缺边规则同册）。"""
from __future__ import annotations
from typing import Any

CHAIN = '玻璃到料 → 串焊排版 → 层压批 → 抽真空段 → 固化温区 → EL 检测 → 边框封装 → 出厂层压签'
FORBID = '硫化Tc90/生胎入模/鞣制灰碱/游丝位差/试块标养/F0杀菌/窑火入窑'
PRODUCT = 'cc-pvlamin-lab'

DRAFT_LIKE = {"草稿", "试硫", "试排", "试压", "试灰", "试酸"}


def _hint(title: str, status: str) -> str:
    return f"{title}当前态={status}；主链={CHAIN}"


def rule_glasses_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """玻璃到料入口规则：状态与邻工序对照。"""
    row = row or {}
    status = str(row.get("status") or '草稿')
    title = '玻璃到料'
    return {
        "step": 1,
        "slug": 'glasses',
        "title": title,
        "table": 'glass_inbound',
        "status": status,
        "default_status": '草稿',
        "hint": _hint(title, status),
    }

def rule_glasses_blockers(row: dict[str, Any] | None = None) -> list[str]:
    """玻璃到料阻断文案。"""
    info = rule_glasses_entry(row)
    out = []
    if info["status"] in DRAFT_LIKE:
        out.append("玻璃到料仍为试/草稿档，下游正式写口应拒")
    if info["status"] in {"失败"}:
        out.append("玻璃到料失败档禁止签发类写口")
    return out

def rule_strings_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """串焊排版入口规则：状态与邻工序对照。"""
    row = row or {}
    status = str(row.get("status") or '试排')
    title = '串焊排版'
    return {
        "step": 2,
        "slug": 'strings',
        "title": title,
        "table": 'string_layout',
        "status": status,
        "default_status": '试排',
        "hint": _hint(title, status),
    }

def rule_strings_blockers(row: dict[str, Any] | None = None) -> list[str]:
    """串焊排版阻断文案。"""
    info = rule_strings_entry(row)
    out = []
    if info["status"] in DRAFT_LIKE:
        out.append("串焊排版仍为试/草稿档，下游正式写口应拒")
    if info["status"] in {"失败"}:
        out.append("串焊排版失败档禁止签发类写口")
    return out

def rule_batches_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """层压批入口规则：状态与邻工序对照。"""
    row = row or {}
    status = str(row.get("status") or '试压')
    title = '层压批'
    return {
        "step": 3,
        "slug": 'batches',
        "title": title,
        "table": 'lamin_batch',
        "status": status,
        "default_status": '试压',
        "hint": _hint(title, status),
    }

def rule_batches_blockers(row: dict[str, Any] | None = None) -> list[str]:
    """层压批阻断文案。"""
    info = rule_batches_entry(row)
    out = []
    if info["status"] in DRAFT_LIKE:
        out.append("层压批仍为试/草稿档，下游正式写口应拒")
    if info["status"] in {"失败"}:
        out.append("层压批失败档禁止签发类写口")
    return out

def rule_vacuums_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """抽真空段入口规则：状态与邻工序对照。"""
    row = row or {}
    status = str(row.get("status") or '待开')
    title = '抽真空段'
    return {
        "step": 4,
        "slug": 'vacuums',
        "title": title,
        "table": 'vacuum_segment',
        "status": status,
        "default_status": '待开',
        "hint": _hint(title, status),
    }

def rule_vacuums_blockers(row: dict[str, Any] | None = None) -> list[str]:
    """抽真空段阻断文案。"""
    info = rule_vacuums_entry(row)
    out = []
    if info["status"] in DRAFT_LIKE:
        out.append("抽真空段仍为试/草稿档，下游正式写口应拒")
    if info["status"] in {"失败"}:
        out.append("抽真空段失败档禁止签发类写口")
    return out

def rule_cures_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """固化温区入口规则：状态与邻工序对照。"""
    row = row or {}
    status = str(row.get("status") or '升温中')
    title = '固化温区'
    return {
        "step": 5,
        "slug": 'cures',
        "title": title,
        "table": 'cure_zone',
        "status": status,
        "default_status": '升温中',
        "hint": _hint(title, status),
    }

def rule_cures_blockers(row: dict[str, Any] | None = None) -> list[str]:
    """固化温区阻断文案。"""
    info = rule_cures_entry(row)
    out = []
    if info["status"] in DRAFT_LIKE:
        out.append("固化温区仍为试/草稿档，下游正式写口应拒")
    if info["status"] in {"失败"}:
        out.append("固化温区失败档禁止签发类写口")
    return out

def rule_els_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """EL检测入口规则：状态与邻工序对照。"""
    row = row or {}
    status = str(row.get("status") or '待测')
    title = 'EL检测'
    return {
        "step": 6,
        "slug": 'els',
        "title": title,
        "table": 'el_inspect',
        "status": status,
        "default_status": '待测',
        "hint": _hint(title, status),
    }

def rule_els_blockers(row: dict[str, Any] | None = None) -> list[str]:
    """EL检测阻断文案。"""
    info = rule_els_entry(row)
    out = []
    if info["status"] in DRAFT_LIKE:
        out.append("EL检测仍为试/草稿档，下游正式写口应拒")
    if info["status"] in {"失败"}:
        out.append("EL检测失败档禁止签发类写口")
    return out

def rule_frames_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """边框封装入口规则：状态与邻工序对照。"""
    row = row or {}
    status = str(row.get("status") or '未封')
    title = '边框封装'
    return {
        "step": 7,
        "slug": 'frames',
        "title": title,
        "table": 'frame_pack',
        "status": status,
        "default_status": '未封',
        "hint": _hint(title, status),
    }

def rule_frames_blockers(row: dict[str, Any] | None = None) -> list[str]:
    """边框封装阻断文案。"""
    info = rule_frames_entry(row)
    out = []
    if info["status"] in DRAFT_LIKE:
        out.append("边框封装仍为试/草稿档，下游正式写口应拒")
    if info["status"] in {"失败"}:
        out.append("边框封装失败档禁止签发类写口")
    return out

def rule_certs_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """出厂层压签入口规则：状态与邻工序对照。"""
    row = row or {}
    status = str(row.get("status") or '草稿')
    title = '出厂层压签'
    return {
        "step": 8,
        "slug": 'certs',
        "title": title,
        "table": 'lamin_cert',
        "status": status,
        "default_status": '草稿',
        "hint": _hint(title, status),
    }

def rule_certs_blockers(row: dict[str, Any] | None = None) -> list[str]:
    """出厂层压签阻断文案（pv08：缺腔号哈希/EL口令边同拦）。"""
    info = rule_certs_entry(row)
    out = []
    if info["status"] in DRAFT_LIKE:
        out.append("出厂层压签仍为试/草稿档，下游正式写口应拒")
    if info["status"] in {"失败"}:
        out.append("出厂层压签失败档禁止签发类写口")
    # pv08 硬门闩：草稿证缺腔号哈希摘要 / EL 合格口令，抬证与物流挂靠同拦。
    if isinstance(row, dict) and info["status"] == '草稿':
        if not str(row.get("chamber_hash") or "").strip():
            out.append("腔号哈希摘要槽为空：抬证须同事务写入腔号编号摘要")
        if not str(row.get("el_code") or "").strip():
            out.append("EL合格口令槽为空：EL通过码未记账，禁止入正式集合/物流挂车")
    return out

def all_rule_entries() -> list[dict[str, Any]]:
    return [
        rule_glasses_entry(),
        rule_strings_entry(),
        rule_batches_entry(),
        rule_vacuums_entry(),
        rule_cures_entry(),
        rule_els_entry(),
        rule_frames_entry(),
        rule_certs_entry(),
    ]

def rules_bundle() -> dict[str, Any]:
    return {
        "product": PRODUCT,
        "chain": CHAIN,
        "forbid": FORBID,
        "entries": all_rule_entries(),
    }
