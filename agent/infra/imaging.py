"""图像基础操作。唯一允许 import cv2 / numpy 的 infra 模块。

规则见 ADR：agent/infra/** 禁止 import maa / PySide6 / onnx；
cv2 与 numpy 仅在本模块放开（它们是纯图像库，不是框架）。

这里只放**纯函数**，不持有设备、不读配置，方便单测与复用。
"""

from __future__ import annotations

from typing import Any


class ImageUnavailable(RuntimeError):
    """cv2/numpy 未安装或图片无法解析。"""


def _require_cv2():
    try:
        import cv2  # noqa: PLC0415  (延迟导入，保证 infra 其它模块零依赖)
        import numpy as np
    except ImportError as exc:  # pragma: no cover
        raise ImageUnavailable("需要 opencv-python 与 numpy 才能处理图像") from exc
    return cv2, np


def resize_to_short_side(image: Any, short_side: int) -> Any:
    """把图像等比缩放到短边等于 short_side。

    生产识别路径与测试 loader 都必须走这个函数 ——
    否则测试帧与实际识别帧的缩放方式不一致，阈值标定失去意义。
    """
    if short_side <= 0:
        raise ValueError("short_side 必须为正数")

    cv2, _ = _require_cv2()
    height, width = image.shape[:2]
    if height == 0 or width == 0:
        raise ImageUnavailable("输入图像尺寸为 0")

    current = min(height, width)
    if current == short_side:
        return image

    scale = short_side / current
    target = (max(1, int(round(width * scale))), max(1, int(round(height * scale))))
    return cv2.resize(image, target, interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR)


def decode_png(data: bytes) -> Any:
    """把 PNG 字节解码为图像。校验模板图可解码时也用它。"""
    cv2, np = _require_cv2()
    buffer = np.frombuffer(data, dtype=np.uint8)
    image = cv2.imdecode(buffer, cv2.IMREAD_COLOR)
    if image is None:
        raise ImageUnavailable("PNG 解码失败")
    return image


def load_image(path: str) -> Any:
    """读图，支持中文路径。

    cv2.imread 在 Windows 上无法处理非 ASCII 路径（返回 None，不报错）。
    模板图沿用 MaaFgo 的中文命名，所以必须走 np.fromfile + imdecode。
    """
    cv2, np = _require_cv2()
    try:
        buffer = np.fromfile(str(path), dtype=np.uint8)
    except OSError as exc:
        raise ImageUnavailable(f"读取失败: {path} ({exc})") from exc
    if buffer.size == 0:
        raise ImageUnavailable(f"文件为空: {path}")
    image = cv2.imdecode(buffer, cv2.IMREAD_COLOR)
    if image is None:
        raise ImageUnavailable(f"无法解码图像: {path}")
    return image


def save_image(path: str, image: Any) -> None:
    """写图，支持中文路径。cv2.imwrite 同样不支持非 ASCII 路径。"""
    cv2, _ = _require_cv2()
    from pathlib import Path  # noqa: PLC0415

    suffix = Path(path).suffix or ".png"
    ok, buffer = cv2.imencode(suffix, image)
    if not ok:
        raise ImageUnavailable(f"编码失败: {path}")
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    buffer.tofile(str(path))


def can_read(path: str) -> bool:
    """能否解码。静态校验模板可用性时用，不抛异常。"""
    try:
        load_image(path)
        return True
    except ImageUnavailable:
        return False


def aspect_ratio(image: Any) -> float:
    height, width = image.shape[:2]
    return width / height if height else 0.0
