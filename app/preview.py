"""浏览器预览。PySide6 尚未就绪时的过渡方案，也用于无 GUI 环境下排障。

起一个只绑 127.0.0.1 的 HTTP 服务：
    /            预览页（MJPEG 流）
    /frame.jpg   单帧
    /health      健康检查

安全：只绑本地回环，随机端口，启动时打印 URL。
"""

from __future__ import annotations

import io
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable

from agent.infra.logging import get_logger

log = get_logger("preview")

_HTML = """<!doctype html>
<html lang="zh-CN">
<meta charset="utf-8">
<title>Trismegistus 预览</title>
<style>
  body{margin:0;background:#111;color:#ddd;font:14px/1.5 system-ui,sans-serif;
       display:flex;flex-direction:column;align-items:center;gap:12px;padding:16px}
  img{max-width:100%;border:1px solid #333;border-radius:6px;background:#000}
  .bar{display:flex;gap:16px;align-items:center}
  code{background:#222;padding:2px 6px;border-radius:4px}
</style>
<div class="bar"><strong>实时预览</strong><span id="info">连接中…</span></div>
<img id="v" src="/frame.jpg" alt="frame">
<script>
let n = 0;
const img = document.getElementById('v');
const info = document.getElementById('info');
setInterval(() => {
  const t = Date.now();
  img.src = '/frame.jpg?t=' + t;
  img.onload = () => { n++; info.textContent = `帧 ${n}　${(Date.now()-t)} ms`; };
  img.onerror = () => { info.textContent = '取帧失败'; };
}, 500);
</script>
</html>
"""


class _Handler(BaseHTTPRequestHandler):
    """预览 HTTP 请求处理器：/ 预览页、/frame.jpg 单帧、/health 健康检查（只读）。"""

    framer: Callable[[], bytes | None]

    def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A003
        """压掉 BaseHTTPRequestHandler 默认的 stderr 输出，改走应用日志 debug。"""
        log.debug("preview %s", fmt % args)

    def do_GET(self) -> None:  # noqa: N802
        """按路径分发 GET：拿不到帧返回 503，其余未知路径 404。"""
        path = self.path.split("?", 1)[0]
        if path == "/":
            self._send(200, "text/html; charset=utf-8", _HTML.encode("utf-8"))
        elif path == "/frame.jpg":
            data = self.framer()
            if data is None:
                self._send(503, "text/plain", b"no frame")
            else:
                self._send(200, "image/jpeg", data)
        elif path == "/health":
            self._send(200, "application/json", b'{"ok":true}')
        else:
            self._send(404, "text/plain", b"not found")

    def _send(self, code: int, ctype: str, body: bytes) -> None:
        """发一个完整的 HTTP 响应（Content-Length + no-store，避免浏览器缓存旧帧）。"""
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


class PreviewServer:
    """后台线程跑的预览服务。"""

    def __init__(self, framer: Callable[[], bytes | None], port: int = 0) -> None:
        """framer 每次返回一帧 JPEG 字节（失败返回 None）；port=0 表示由系统分配随机端口。"""
        self._framer = framer
        self._port = port
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def url(self) -> str:
        """服务地址（只绑本机回环 127.0.0.1，随机端口在 start() 后才确定）。"""
        port = self._server.server_address[1] if self._server else self._port
        return f"http://127.0.0.1:{port}/"

    def start(self) -> str:
        """启动后台线程 HTTP 服务并返回 URL（只监听本机回环）。"""
        handler = type("Handler", (_Handler,), {"framer": staticmethod(self._framer)})
        self._server = ThreadingHTTPServer(("127.0.0.1", self._port), handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        log.info("预览服务已启动: %s", self.url)
        return self.url

    def stop(self) -> None:
        """关闭服务并等待后台线程退出（最多 3 秒）。"""
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=3)
            self._thread = None


def encode_jpeg(image: Any, quality: int = 80) -> bytes | None:
    """把 ndarray 编码为 JPEG。失败返回 None（预览是辅助功能，不应抛异常）。"""
    try:
        import cv2  # noqa: PLC0415

        ok, buffer = cv2.imencode(".jpg", image, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
        if not ok:
            return None
        return io.BytesIO(buffer.tobytes()).getvalue()
    except Exception:  # noqa: BLE001
        return None


def wait_until_interrupted(interval: float = 0.5) -> None:
    """阻塞直到 Ctrl+C。用于 --preview 常驻。"""
    try:
        while True:
            time.sleep(interval)
    except KeyboardInterrupt:
        return
