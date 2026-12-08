#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pv08 抬证并发双请求脚本 · 同批双人并发抬证只允一笔。

对运行中的 cc-pvlamin-lab（默认 http://127.0.0.1:14507）发起两个会话，
在屏障对齐后同时 POST /api/certs/promote：

- same-cert（默认）：两个会话抬同一张缺边已补齐的草稿证；
- same-batch：两个会话各抬同批的两张不同草稿证。

期望：恰好一笔 200，另一笔 409（并发争用/重复抬证），且正式证计数只 +1、
血缘边不翻倍。脚本用纯标准库，可直接：
    python3 scripts/promote_dual_request.py --base http://127.0.0.1:14507
退出码 0 表示争用仲裁符合预期。
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
import time
import urllib.error
import urllib.request


def http(method: str, url: str, *, token: str | None = None,
         cookie: str | None = None, body: dict | None = None, timeout: int = 20):
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json; charset=utf-8")
    if token:
        req.add_header("X-Pvlamin-Token", token)
    if cookie:
        req.add_header("Cookie", cookie)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            try:
                payload = json.loads(raw) if raw else {}
            except json.JSONDecodeError:
                payload = {"_raw": raw}
            return resp.status, payload, resp.headers
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        try:
            payload = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            payload = {"error": raw}
        return exc.code, payload, exc.headers


def login(base: str, user: str, password: str) -> tuple[str, str]:
    st, data, headers = http("POST", base + "/api/login",
                              body={"username": user, "password": password})
    if st != 200 or not data.get("token"):
        raise SystemExit(f"登录失败 {user}: HTTP {st} {data}")
    token = data["token"]
    set_cookie = headers.get("Set-Cookie", "") if headers else ""
    cookie = set_cookie.split(";", 1)[0] if set_cookie else f"pvlamin_session={token}"
    return token, cookie


def create_draft(base: str, sess: tuple[str, str], cert_no: str, batch_no: str) -> dict:
    st, data, _ = http("POST", base + "/api/certs", token=sess[0], cookie=sess[1], body={
        "cert_no": cert_no, "batch_no": batch_no, "power_w": 320.0,
        "status": "草稿", "note": "promote_dual_request 并发夹具",
    })
    if st != 200:
        raise SystemExit(f"创建草稿证失败 {cert_no}: HTTP {st} {data}")
    return data["item"]


def hash_slot(base: str, sess: tuple[str, str], batch_no: str, chamber_no: str, cert_no: str) -> str:
    st, data, _ = http("POST", base + "/api/certs/chamber-hash", token=sess[0], cookie=sess[1],
                       body={"batch_no": batch_no, "chamber_no": chamber_no, "cert_no": cert_no})
    if st != 200:
        raise SystemExit(f"生成腔号哈希失败: HTTP {st} {data}")
    return data["chamber_hash"]


def fire_concurrent(base: str, sessions: list[tuple[str, str]], bodies: list[dict]):
    barrier = threading.Barrier(len(sessions))
    results: list[tuple[int, dict]] = [None] * len(sessions)  # type: ignore

    def worker(idx: int, sess: tuple[str, str], body: dict):
        barrier.wait()  # 两请求尽量同一瞬间打出
        st, data, _ = http("POST", base + "/api/certs/promote",
                           token=sess[0], cookie=sess[1], body=body)
        results[idx] = (st, data)

    threads = [threading.Thread(target=worker, args=(i, s, b))
               for i, (s, b) in enumerate(zip(sessions, bodies))]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    return results


def main() -> int:
    ap = argparse.ArgumentParser(description="pv08 抬证并发双请求验证（端口 14507）")
    ap.add_argument("--base", default="http://127.0.0.1:14507",
                    help="实验室地址，默认 http://127.0.0.1:14507")
    ap.add_argument("--user", default="dispatcher")
    ap.add_argument("--password", default="pvlamin")
    ap.add_argument("--scenario", choices=["same-cert", "same-batch"], default="same-cert")
    args = ap.parse_args()
    base = args.base.rstrip("/")
    stamp = time.strftime("%m%d%H%M%S") + f"-{threading.get_ident() % 1000:03d}"

    print(f"[pv08-race] base={base} scenario={args.scenario} stamp={stamp}")
    sess_a = login(base, args.user, args.password)
    sess_b = login(base, args.user, args.password)
    print(f"[pv08-race] 两个会话登录完成：tokenA={sess_a[0][:8]}… tokenB={sess_b[0][:8]}…")

    if args.scenario == "same-cert":
        cert_no = f"RACE-CERT-{stamp}"
        batch_no = f"RACE-BATCH-{stamp}"
        cert = create_draft(base, sess_a, cert_no, batch_no)
        chamber_no = f"CHAMBER-RACE-{stamp}"
        chash = hash_slot(base, sess_a, batch_no, chamber_no, cert_no)
        body = {
            "cert_id": cert["id"], "cert_no": cert_no,
            "chamber_no": chamber_no, "chamber_hash": chash,
            "el_code": f"EL-RACE-{stamp}", "qc_checked": True,
        }
        bodies = [dict(body), dict(body)]
        sessions = [sess_a, sess_b]
    else:
        batch_no = f"RACE-BATCH2-{stamp}"
        c1 = create_draft(base, sess_a, f"RACE-CERT-{stamp}-A", batch_no)
        c2 = create_draft(base, sess_b, f"RACE-CERT-{stamp}-B", batch_no)
        h1 = hash_slot(base, sess_a, batch_no, f"CH-RACE-{stamp}-A", c1["cert_no"])
        h2 = hash_slot(base, sess_b, batch_no, f"CH-RACE-{stamp}-B", c2["cert_no"])
        bodies = [
            {"cert_id": c1["id"], "cert_no": c1["cert_no"], "chamber_no": f"CH-RACE-{stamp}-A",
             "chamber_hash": h1, "el_code": f"EL-RACE-{stamp}-A", "qc_checked": True},
            {"cert_id": c2["id"], "cert_no": c2["cert_no"], "chamber_no": f"CH-RACE-{stamp}-B",
             "chamber_hash": h2, "el_code": f"EL-RACE-{stamp}-B", "qc_checked": True},
        ]
        sessions = [sess_a, sess_b]

    print("[pv08-race] 屏障对齐，并发发起两笔抬证…")
    results = fire_concurrent(base, sessions, bodies)

    ok_count = conflict_count = 0
    for i, (st, data) in enumerate(results):
        tag = "A" if i == 0 else "B"
        if st == 200:
            ok_count += 1
            item = data.get("item", {})
            print(f"[pv08-race] 请求{tag}: HTTP 200 抬正成功 -> {item.get('cert_no')} "
                  f"badge={item.get('badge_state')} joint_consistent="
                  f"{(data.get('joint') or {}).get('consistent')}")
        elif st == 409:
            conflict_count += 1
            print(f"[pv08-race] 请求{tag}: HTTP 409 争用拒绝 -> {data.get('error')}")
        else:
            print(f"[pv08-race] 请求{tag}: HTTP {st} 意外响应 -> {data}")

    st_sum, summary, _ = http("GET", base + "/api/certs/summary", token=sess_a[0], cookie=sess_a[1])
    print(f"[pv08-race] 汇总 HTTP {st_sum}: total={summary.get('total')} "
          f"formal_count={summary.get('formal_count')} by_status={summary.get('by_status')}")
    st_board, board, _ = http("GET", base + "/api/gate/logistics", token=sess_a[0], cookie=sess_a[1])
    print(f"[pv08-race] 物流闸 HTTP {st_board}: counts={board.get('counts')} "
          f"main_read_refs={len(board.get('read_refs') or [])}")

    verdict = ok_count == 1 and conflict_count == 1
    print("[pv08-race] 判定：" + ("PASS ✅ 恰好一笔 200、一笔 409，同批只允一笔" if verdict
                                  else "FAIL ❌ 并发仲裁不符合预期（应 1×200 + 1×409）"))
    return 0 if verdict else 1


if __name__ == "__main__":
    sys.exit(main())
