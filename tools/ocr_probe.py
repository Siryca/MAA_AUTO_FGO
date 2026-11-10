"""对指定图片的指定区域做一次 OCR，用于验证从者名等文字识别。

为什么不直接用设备截图：
    测试时游戏未必停在目标页面。这里用「自定义识别器拿到 Context，
    再调 run_recognition_direct 对任意图片识别」的方式，做到离线可测。

用法：
    python tools/ocr_probe.py --image .probe/detail_1280.png --roi 500,0,780,55
    python tools/ocr_probe.py --image shot.png --roi 500,0,780,55 --repeat 5
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

OCR_MODEL = Path(r"G:/FGO_Auto/MaaFGO/resource/model/ocr")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", required=True, help="要识别的图片")
    parser.add_argument(
        "--roi",
        default="0,0,0,0",
        help="识别区域 x,y,w,h（0,0,0,0 表示整图）",
    )
    parser.add_argument("--repeat", type=int, default=1, help="重复次数，用来看耗时")
    parser.add_argument("--ocr-model", default=str(OCR_MODEL))
    args = parser.parse_args()

    from agent.infra.imaging import load_image
    from agent.device.probe import probe_default_device
    from agent.device.controller import MaaDevice

    image = load_image(args.image)
    height, width = image.shape[:2]
    x, y, w, h = (int(v) for v in args.roi.split(","))
    roi = (0, 0, 0, 0) if (x, y, w, h) == (0, 0, 0, 0) else (x, y, w, h)
    print(f"图片 {width}x{height}  ROI={roi}")

    from maa.custom_recognition import CustomRecognition
    from maa.pipeline import JOCR, JRecognitionType
    from maa.resource import Resource
    from maa.tasker import Tasker

    results: list[tuple[bool, str, float]] = []

    class Probe(CustomRecognition):
        def analyze(self, context, argv):  # noqa: ANN001
            started = time.perf_counter()
            detail = context.run_recognition_direct(
                JRecognitionType.OCR, JOCR(roi=roi, only_rec=True), image
            )
            cost = (time.perf_counter() - started) * 1000
            if detail is None:
                results.append((False, "", cost))
                return None

            texts: list[str] = []
            for item in detail.all_results:
                text = getattr(item, "text", None)
                if text:
                    texts.append(str(text))
            joined = " | ".join(texts)
            results.append((bool(detail.hit), joined, cost))
            box = detail.box
            return self.AnalyzeResult(box=box, detail={"text": joined})

    resource = Resource()
    if not resource.post_bundle(str(ROOT / "assets" / "resource" / "base")).wait().succeeded:
        print("资源包加载失败")
        return 3

    model_dir = Path(args.ocr_model)
    if not model_dir.is_dir():
        print(f"OCR 模型目录不存在: {model_dir}")
        return 3
    if not resource.post_ocr_model(str(model_dir)).wait().succeeded:
        print("OCR 模型加载失败")
        return 3
    print(f"OCR 模型已加载: {model_dir}")

    info = probe_default_device()
    if info is None:
        print("未发现可用设备")
        return 6
    device = MaaDevice(info)
    device.connect()

    tasker = Tasker()
    if not tasker.bind(resource, device.controller):
        print("Tasker 绑定失败")
        return 5

    resource.register_custom_recognition("ocr_probe", Probe())
    override = {
        "ocr_probe": {
            "recognition": {"type": "Custom", "param": {"custom_recognition": "ocr_probe"}},
            "action": {"type": "DoNothing"},
        }
    }

    for i in range(max(1, args.repeat)):
        job = tasker.post_task("ocr_probe", override).wait()
        if not getattr(job.status, "succeeded", False):
            print(f"[{i}] 任务失败: {job.status}")
            return 1

    device.disconnect()

    print("\n== 结果 ==")
    for i, (hit, text, cost) in enumerate(results):
        print(f"  [{i}] hit={hit}  {cost:.0f} ms  文本: {text!r}")
    if results:
        avg = sum(c for _, _, c in results) / len(results)
        print(f"\n平均耗时 {avg:.0f} ms")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
