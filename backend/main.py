# -*- coding: utf-8 -*-
from __future__ import annotations
import json
import os
import falcon
from waitress import serve
from http_core import boot, handle

PORT = int(os.environ.get("PVLAMIN_PORT") or "14500")


def _dispatch(req, resp):
    full = req.path or "/"
    if req.query_string:
        full += "?" + req.query_string
    body = None
    if req.method == "POST":
        try:
            raw = req.bounded_stream.read() if req.content_length else b"{}"
            body = json.loads(raw.decode() or "{}")
        except Exception:
            body = {}
    cookies = {k: v for k, v in (req.cookies or {}).items()}
    headers = {k: v for k, v in req.headers.items()}
    st, b, ct, set_c, del_c, redir = handle(req.method, full, body, cookies, headers)
    if redir:
        resp.status = falcon.HTTP_302
        resp.set_header("Location", redir)
        return
    resp.status = getattr(falcon, f"HTTP_{st}", str(st))
    resp.content_type = ct
    resp.data = b
    if set_c:
        resp.set_cookie(set_c[0], set_c[1], http_only=True, path="/", max_age=12 * 3600)
    if del_c:
        resp.unset_cookie(del_c, path="/")


def create_app():
    boot()
    app = falcon.App()
    # 本实验台以明文 HTTP 暴露（宿主 14507 -> 容器 14500，无 TLS）。
    # Falcon 3 默认给 Cookie 加 Secure，会使 cookiejar/浏览器在 http:// 下
    # 不回传会话 Cookie；显式关闭，保证 pvlamin_session 通道在实验环境可用。
    app.resp_options.secure_cookies_by_default = False
    app.add_sink(_dispatch)
    return app


def main() -> None:
    serve(create_app(), host="0.0.0.0", port=PORT, threads=8)


if __name__ == "__main__":
    main()
