# -*- coding: utf-8 -*-
"""pv08 网关适配层回归：真实 Falcon WSGI 栈下会话双通道必须都可用。

背景：Falcon 3.1 把 ``req.headers`` 的键归一化为大写（如 ``X-PVLAMIN-TOKEN``），
而 ``session_util`` 原先按契约混合大小写 ``X-Pvlamin-Token`` 精确取键，
导致真实 HTTP 的令牌头通道 401。直接调 ``http_core.handle`` 的 Lab 测试
自行注入混合大小写键，覆盖不到 Falcon 适配边界，故在此用 falcon.testing
走完整 WSGI 栈复现并锁死。
"""
import falcon.testing

import main as main_mod


def _login(client):
    resp = client.simulate_post(
        "/api/login",
        json={"username": "dispatcher", "password": "pvlamin"},
    )
    assert resp.status_code == 200, resp.text
    return resp.json["token"]


def test_falcon_adapter_token_header_channel_works(lab):
    client = falcon.testing.TestClient(main_mod.create_app())
    token = _login(client)

    # 仅走 X-Pvlamin-Token 头通道（不带 Cookie），头名按前端契约书写
    resp = client.simulate_get("/api/me", headers={"X-Pvlamin-Token": token})
    assert resp.status_code == 200, f"头通道应认证通过，实际 {resp.status_code}: {resp.text}"
    assert resp.json["user"]["username"] == "dispatcher"
    assert resp.json["user"]["role"] == "dispatcher"


def test_falcon_adapter_cookie_channel_works(lab):
    client = falcon.testing.TestClient(main_mod.create_app())
    token = _login(client)

    # 浏览器同源流程实际携带的会话 Cookie 通道
    resp = client.simulate_get(
        "/api/me",
        headers={"Cookie": f"pvlamin_session={token}"},
    )
    assert resp.status_code == 200, f"Cookie 通道应认证通过，实际 {resp.status_code}: {resp.text}"
    assert resp.json["user"]["username"] == "dispatcher"


def test_falcon_adapter_uppercase_header_key_from_wsgi(lab):
    """模拟 WSGI 经 Falcon 大写化后的头键也必须能识别（缺陷精确复现）。"""
    client = falcon.testing.TestClient(main_mod.create_app())
    token = _login(client)

    # 直接构造 Falcon 视角的大写键：经 main._dispatch 字典推导后即此形态
    resp = client.simulate_get("/api/me", headers={"X-PVLAMIN-TOKEN": token})
    assert resp.status_code == 200, f"大写头键也应识别，实际 {resp.status_code}: {resp.text}"


def test_falcon_login_cookie_has_no_secure_attribute_on_plain_http_lab(lab):
    """14507 实验台是明文 HTTP（docker 端口映射，无 TLS）。

    Falcon 3 默认 secure_cookies_by_default=True 会给会话 Cookie 加 Secure，
    导致 Python cookiejar / 严格浏览器在 http:// 下不回传 Cookie。
    网关适配层必须显式关闭该默认，保证 Cookie 通道在明文实验环境可用。
    """
    client = falcon.testing.TestClient(main_mod.create_app())
    resp = client.simulate_post(
        "/api/login",
        json={"username": "dispatcher", "password": "pvlamin"},
    )
    assert resp.status_code == 200, resp.text
    set_cookie = resp.headers.get("Set-Cookie", "")
    assert "pvlamin_session=" in set_cookie, set_cookie
    assert "Secure" not in set_cookie, f"明文 HTTP 实验台不应下发 Secure Cookie: {set_cookie}"
    assert "HttpOnly" in set_cookie, set_cookie
