# -*- coding: utf-8 -*-
"""pv08 争用 · 同批双人并发抬证只允一笔。

两条并发路径：
- 同一草稿证、两个会话同时抬（状态条件更新 + 重复抬证冲突）；
- 同批两张不同草稿证、两个会话各抬一笔（cert_promotion.batch_no UNIQUE
  作为批次唯一正式签仲裁，负方整笔回滚）。

另校验交付的双请求脚本 scripts/promote_dual_request.py 存在且可静态审查。
"""
from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _concurrent_calls(lab, requests):
    """requests: list of (token, method, path, body)；屏障对齐后并发打网关。"""
    barrier = threading.Barrier(len(requests))
    results: list[tuple[int, dict]] = [None] * len(requests)

    def worker(idx, token, path, body):
        barrier.wait()
        results[idx] = lab.json("POST", path, body, token=token)

    threads = []
    for i, (token, path, body) in enumerate(requests):
        t = threading.Thread(target=worker, args=(i, token, path, body))
        threads.append(t)
        t.start()
    for t in threads:
        t.join(timeout=30)
    return results


def test_same_cert_two_sessions_concurrent_promote_only_one_wins(lab):
    cert = lab.create_draft_cert(cert_no="DRAFT-CERT-R1", batch="BATCH-RACE-1")
    lab.seed_chain("BATCH-RACE-1", frame_no="FRAM-R1", el_no="EL-R1")
    body = lab.promote_body(cert, chamber_no="CHAMBER-R1", el_code="EL-R1-1")

    tok_a = lab.login("dispatcher", "pvlamin")
    tok_b = lab.login("dispatcher", "pvlamin")
    results = _concurrent_calls(lab, [
        (tok_a, "/api/certs/promote", dict(body)),
        (tok_b, "/api/certs/promote", dict(body)),
    ])

    statuses = sorted(st for st, _ in results)
    assert statuses.count(200) == 1, results
    assert statuses.count(409) == 1, results
    # 胜方返回正式视图
    win = next(data for st, data in results if st == 200)
    assert win["item"]["status"] == "正式"

    row = lab.sql_one("SELECT status FROM lamin_cert WHERE id=?", (cert["id"],))
    assert row["status"] == "正式"
    assert lab.sql_one("SELECT COUNT(*) c FROM cert_promotion WHERE cert_no='DRAFT-CERT-R1'")["c"] == 1
    # 血缘边不得因并发双写翻倍
    assert lab.sql_one(
        "SELECT COUNT(*) c FROM cert_edge_ledger WHERE cert_id=? AND source='main'", (cert["id"],)
    )["c"] == 2
    assert lab.json("GET", "/api/certs/summary")[1]["formal_count"] == 1


def test_same_batch_two_draft_certs_concurrent_only_one_formal(lab):
    c1 = lab.create_draft_cert(cert_no="DRAFT-CERT-R2A", batch="BATCH-RACE-2")
    c2 = lab.create_draft_cert(cert_no="DRAFT-CERT-R2B", batch="BATCH-RACE-2")
    lab.seed_chain("BATCH-RACE-2", frame_no="FRAM-R2", el_no="EL-R2")
    b1 = lab.promote_body(c1, chamber_no="CH-R2A", el_code="EL-R2A")
    b2 = lab.promote_body(c2, chamber_no="CH-R2B", el_code="EL-R2B")

    tok_a = lab.login("dispatcher", "pvlamin")
    tok_b = lab.login("dispatcher", "pvlamin")
    results = _concurrent_calls(lab, [
        (tok_a, "/api/certs/promote", b1),
        (tok_b, "/api/certs/promote", b2),
    ])
    statuses = [st for st, _ in results]
    assert sorted(statuses) == [200, 409], results
    loser_err = next(data.get("error", "") for st, data in results if st == 409)
    assert "并发" in loser_err or "已" in loser_err or "一笔" in loser_err

    # 同批只有一笔正式签
    formal = lab.sql_all("SELECT cert_no, status FROM lamin_cert WHERE batch_no='BATCH-RACE-2' AND status='正式'")
    assert len(formal) == 1
    promo_n = lab.sql_one("SELECT COUNT(*) c FROM cert_promotion WHERE batch_no='BATCH-RACE-2'")["c"]
    assert promo_n == 1

    # 负方整笔回滚：仍是草稿且边槽为空、无血缘边
    winner_no = formal[0]["cert_no"]
    loser_no = "DRAFT-CERT-R2B" if winner_no == "DRAFT-CERT-R2A" else "DRAFT-CERT-R2A"
    loser = lab.sql_one("SELECT * FROM lamin_cert WHERE cert_no=?", (loser_no,))
    assert loser["status"] == "草稿"
    assert (loser["chamber_hash"] or "") == "" and (loser["el_code"] or "") == ""
    assert lab.sql_one("SELECT COUNT(*) c FROM cert_edge_ledger WHERE cert_no=(SELECT id FROM lamin_cert WHERE cert_no=?)",
                        (loser_no,))["c"] == 0

    # 物流闸同批只亮一盏绿灯、只有一条主读引用
    board = lab.json("GET", "/api/gate/logistics")[1]
    green = [i for i in board["items"] if i["batch_no"] == "BATCH-RACE-2" and i["lamp"] == "green"]
    assert len(green) == 1
    refs = [r for r in board["read_refs"] if "BATCH-RACE-2" or "DRAFT-CERT-R2" in r]
    assert len([r for r in refs if r.startswith("main:")]) == 1


def test_sequential_duplicate_attempts_also_serialize_cleanly(lab):
    cert = lab.create_draft_cert(cert_no="DRAFT-CERT-R3", batch="BATCH-RACE-3")
    lab.seed_chain("BATCH-RACE-3", frame_no="FRAM-R3", el_no="EL-R3")
    body = lab.promote_body(cert, chamber_no="CH-R3", el_code="EL-R3")
    assert lab.json("POST", "/api/certs/promote", body)[0] == 200
    for _ in range(3):
        st, data = lab.json("POST", "/api/certs/promote", body)
        assert st == 409, data
    assert lab.sql_one("SELECT COUNT(*) c FROM cert_promotion WHERE cert_no='DRAFT-CERT-R3'")["c"] == 1


def test_dual_request_script_artifact_exists_and_is_concurrent_http():
    script = ROOT / "scripts" / "promote_dual_request.py"
    assert script.is_file(), "缺少抬证并发双请求脚本 scripts/promote_dual_request.py"
    text = script.read_text(encoding="utf-8")
    for marker in ["threading", "login", "promote", "14507", "409"]:
        assert marker in text, f"并发脚本缺少 {marker}"
    # 语法必须可编译
    compile(text, str(script), "exec")


def test_thread_pool_fire_and_forget_against_gateway_in_process(lab):
    """用线程池再打一轮，确认网关句柄在多线程下无串库/无异常逃逸。"""
    certs = []
    for i in range(4):
        c = lab.create_draft_cert(cert_no=f"DRAFT-CERT-TP{i}", batch=f"BATCH-TP-{i}")
        lab.seed_chain(f"BATCH-TP-{i}", frame_no=f"FRAM-TP{i}", el_no=f"EL-TP{i}")
        certs.append(c)

    def fire(c):
        body = lab.promote_body(c, chamber_no=f"CH-TP-{c['id']}", el_code=f"EL-TP-{c['id']}")
        return lab.json("POST", "/api/certs/promote", body)[0]

    with ThreadPoolExecutor(max_workers=4) as pool:
        statuses = list(pool.map(fire, certs))
    assert statuses == [200] * 4
    assert lab.sql_one("SELECT COUNT(*) c FROM cert_promotion")["c"] == 4
