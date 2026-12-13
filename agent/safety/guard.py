"""安全停止两档的页面判定（ADR-003）。

判定顺序**固定不可调**：

    1. 硬停：命中 forbidden.json 的危险模板 → SafetyStop（不提供继续）
    2. 白名单：命中已知页面锚点 → 正常，返回页面名
    3. 软停：两者都不是，且已停留超过 unknown_timeout → SoftStop（可继续）

顺序为什么不能反：危险模板和页面锚点会同时命中（「石头不足」弹窗就盖在
主界面上，左上角「通知」仍可见）。先判白名单会把付费按钮当成「页面正常」，
这就是 ADR-003 里「按页面放行」必须排在硬停之后的原因。

白名单的来源有两处，都不手抄第二份：
- templates.json 里 role=page_anchor / page_indicator / phase_indicator 的模板，
  按 host 自动并入（页面锚点本身就是「这一页是什么」的权威声明）；
- assets/safety/whitelist.json 只补「只有点击目标、没有页面锚点」的页面
  （编队页、每日难度列表、登录页等）。

**软停不抛给 pipeline**
EnsureHome 把 SoftStop 收敛成 `EnsureHomeResult(False, ...)`，因为 MaaFW
的 Custom Action 只认 True/False；异常穿透会让整条任务栈直接崩掉，用户
看不到「停在哪个画面、截图在哪」。
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Callable

from agent.infra.errors import SafetyStop, SoftStop
from agent.infra.logging import get_logger
from agent.infra.paths import paths as _get_paths
from agent.safety import load_forbidden

log = get_logger("safety.guard")

#: 软停阈值：认不出的画面持续这么久就停（ADR-003 的 runtime_unknown=25s）。
DEFAULT_UNKNOWN_TIMEOUT_S = 25.0

#: 归位（ensure_home）专用阈值。冷启动的白加载页实测 20~25s 全部落在
#: 「未识别」里，用 25s 会在冷启动中途软停，所以归位放宽到 40s。
ENSURE_HOME_UNKNOWN_TIMEOUT_S = 40.0

#: 危险模板的高召回阈值（forbidden.json 的 matching.threshold）。
DEFAULT_FORBIDDEN_THRESHOLD = 0.90

#: 白名单模板的阈值下限：页面锚点宁可不认（转软停），也不要认错页放行。
MIN_WHITELIST_THRESHOLD = 0.90

#: 哪些 role 的模板可以当「这一页存在」的证据。
PAGE_ANCHOR_ROLES = frozenset({"page_anchor", "page_indicator", "phase_indicator"})

_WHITELIST_SCHEMA = 1


class Verdict(str, Enum):
    """一帧的判定结论。"""

    OK = "ok"
    HARD_STOP = "hard_stop"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class SafetyDecision:
    """单帧判定结果（纯数据，不含状态）。"""

    verdict: Verdict
    page: str | None = None
    template: str | None = None
    score: float = 0.0
    reason: str = ""

    @property
    def ok(self) -> bool:
        return self.verdict is Verdict.OK

    @property
    def hard_stop(self) -> bool:
        return self.verdict is Verdict.HARD_STOP

    def describe(self) -> str:
        if self.verdict is Verdict.OK:
            return f"已知页面 {self.page}（{self.template} {self.score:.3f}）"
        if self.verdict is Verdict.HARD_STOP:
            return f"危险模板 {self.reason}（{self.template} {self.score:.3f}）"
        return "未识别画面"


def _whitelist_path() -> Path:
    return _get_paths().assets / "safety" / "whitelist.json"


def load_whitelist(path: Any | None = None) -> dict[str, Any]:
    data = json.loads(Path(path or _whitelist_path()).read_text(encoding="utf-8"))
    if data.get("schema_version") != _WHITELIST_SCHEMA:
        raise ValueError("whitelist.json schema_version 应为 1")
    return data


def build_whitelist(library: Any, *, whitelist_path: Any | None = None) -> dict[str, tuple[str, ...]]:
    """页面 → 代表模板。清单里的模板不存在于模板库时跳过（热更可能未装该图）。"""
    pages: dict[str, list[str]] = {}

    for name in library.names():
        spec = library.spec(name)
        if spec.role not in PAGE_ANCHOR_ROLES:
            continue
        for page in spec.host:
            pages.setdefault(str(page), []).append(name)

    for item in load_whitelist(whitelist_path).get("pages", ()):
        page = str(item["page"])
        for tpl in item.get("templates", ()):
            tpl = str(tpl)
            if tpl in library and tpl not in pages.setdefault(page, []):
                pages[page].append(tpl)

    return {page: tuple(tpls) for page, tpls in pages.items() if tpls}


def build_thresholds(library: Any) -> dict[str, float]:
    """模板 → 阈值。白名单用不低于 0.90 的值，避免低阈值锚点认错页。"""
    out: dict[str, float] = {}
    for name in library.names():
        spec = library.spec(name)
        out[name] = max(float(spec.threshold), MIN_WHITELIST_THRESHOLD)
    return out


def _forbidden_entries(path: Any | None = None) -> list[dict[str, Any]]:
    data = load_forbidden(path)
    return [dict(item) for item in data.get("templates", ())]


def _forbidden_threshold(path: Any | None = None) -> float:
    data = load_forbidden(path)
    value = (data.get("matching") or {}).get("threshold", DEFAULT_FORBIDDEN_THRESHOLD)
    try:
        return float(value)
    except (TypeError, ValueError):
        return DEFAULT_FORBIDDEN_THRESHOLD


def hard_stop_check(
    frame: Any,
    library: Any,
    *,
    forbidden: list[dict[str, Any]] | None = None,
    threshold: float | None = None,
) -> SafetyDecision:
    """只做第 1 步（硬停）。开跑前的 preflight 用这个，不必付白名单匹配的开销。"""
    entries = forbidden if forbidden is not None else _forbidden_entries()
    limit = threshold if threshold is not None else _forbidden_threshold()

    for item in entries:
        name = str(item.get("path") or "")
        if not name or name not in library:
            continue
        hit = library.match(frame, name)
        if float(hit.score) >= limit:
            return SafetyDecision(
                verdict=Verdict.HARD_STOP,
                template=name,
                score=float(hit.score),
                reason=str(item.get("content") or name),
            )
    return SafetyDecision(verdict=Verdict.OK)


def classify(
    frame: Any,
    library: Any,
    *,
    whitelist: dict[str, tuple[str, ...]] | None = None,
    thresholds: dict[str, float] | None = None,
    forbidden: list[dict[str, Any]] | None = None,
    forbidden_threshold: float | None = None,
) -> SafetyDecision:
    """一帧的完整判定：硬停 → 白名单 → 未知（未知由 SafetyGuard 转成软停）。"""
    decision = hard_stop_check(
        frame, library, forbidden=forbidden, threshold=forbidden_threshold
    )
    if decision.hard_stop:
        return decision

    pages = whitelist if whitelist is not None else build_whitelist(library)
    limits = thresholds if thresholds is not None else build_thresholds(library)

    best: SafetyDecision | None = None
    for page, templates in pages.items():
        for name in templates:
            if name not in library:
                continue
            hit = library.match(frame, name)
            score = float(hit.score)
            if score < limits.get(name, MIN_WHITELIST_THRESHOLD):
                continue
            if best is None or score > best.score:
                best = SafetyDecision(
                    verdict=Verdict.OK,
                    page=page,
                    template=name,
                    score=score,
                )
    return best or SafetyDecision(verdict=Verdict.UNKNOWN)


def snapshot(frame: Any, kind: str, *, directory: Any | None = None, label: str = "") -> Path | None:
    """把当前帧存成 PNG（软停/硬停的现场证据）。失败只记日志，不影响停止本身。"""
    try:
        from agent.infra.imaging import save_image  # noqa: PLC0415

        folder = Path(directory or (_get_paths().logs / "safety"))
        folder.mkdir(parents=True, exist_ok=True)
        safe_label = "".join(c for c in label if c.isalnum() or c in "-_")[:24]
        stem = time.strftime("%Y%m%d-%H%M%S")
        suffix = f"-{safe_label}" if safe_label else ""
        path = folder / f"{stem}-{kind}{suffix}.png"
        index = 1
        while path.exists():
            path = folder / f"{stem}-{kind}{suffix}-{index}.png"
            index += 1
        save_image(str(path), frame)
        return path
    except Exception as exc:  # noqa: BLE001 - 存证失败不能升级成停止失败
        log.warning("保存安全停止截图失败: %s", exc)
        return None


class SafetyGuard:
    """有状态的守卫：逐帧喂画面，未知超时转软停、危险模板立即硬停。"""

    def __init__(
        self,
        library: Any,
        *,
        whitelist: dict[str, tuple[str, ...]] | None = None,
        thresholds: dict[str, float] | None = None,
        forbidden: list[dict[str, Any]] | None = None,
        forbidden_threshold: float | None = None,
        unknown_timeout_s: float | None = DEFAULT_UNKNOWN_TIMEOUT_S,
        clock: Callable[[], float] = time.monotonic,
        snapshot_dir: Any | None = None,
        label: str = "",
    ) -> None:
        self._library = library
        self._whitelist = whitelist
        self._thresholds = thresholds
        self._forbidden = forbidden
        self._forbidden_threshold = forbidden_threshold
        self._timeout = unknown_timeout_s
        self._clock = clock
        self._snapshot_dir = snapshot_dir
        self._label = label

        self._unknown_since: float | None = None
        self._unknown_frames = 0
        self._last_frame: Any = None
        self.last: SafetyDecision | None = None

    # ---- 状态查询 ----

    @property
    def unknown_frames(self) -> int:
        return self._unknown_frames

    @property
    def unknown_seconds(self) -> float:
        if self._unknown_since is None:
            return 0.0
        return max(0.0, self._clock() - self._unknown_since)

    # ---- 判定 ----

    def evaluate(self, frame: Any) -> SafetyDecision:
        """只判定，不改状态。"""
        return classify(
            frame,
            self._library,
            whitelist=self._whitelist,
            thresholds=self._thresholds,
            forbidden=self._forbidden,
            forbidden_threshold=self._forbidden_threshold,
        )

    def observe(self, frame: Any) -> SafetyDecision:
        """判定并更新停留计时；危险/超时直接抛两档异常。"""
        decision = self.evaluate(frame)
        self.last = decision

        if decision.hard_stop:
            self._unknown_since = None
            self._unknown_frames = 0
            self._last_frame = None
            raise SafetyStop(decision.reason or "命中危险模板", template=decision.template)

        if decision.verdict is Verdict.UNKNOWN:
            self._unknown_frames += 1
            self._last_frame = frame
            if self._unknown_since is None:
                self._unknown_since = self._clock()
            elapsed = self.unknown_seconds
            if self._timeout is not None and elapsed >= float(self._timeout):
                shot = snapshot(
                    frame, "soft-stop", directory=self._snapshot_dir, label=self._label
                )
                frames = self._unknown_frames
                # 抛停前清计时：调用方看到的是「已停」，不是「仍在计时」。
                self._unknown_since = None
                self._unknown_frames = 0
                self._last_frame = None
                raise SoftStop(
                    f"画面连续 {elapsed:.0f}s 未识别（{frames} 帧）",
                    screenshot=str(shot) if shot else None,
                )
        else:
            self._unknown_since = None
            self._unknown_frames = 0
            self._last_frame = None

        return decision

    def resume(self) -> None:
        """用户处理完画面后调用：清空停留计时。

        ADR-003 要求「继续」后**重新感知**，而不是接着上一次的判断往下走；
        所以这里只清状态，调用方必须重新跑一遍当前流程（归位/选关）。
        """
        self._unknown_since = None
        self._unknown_frames = 0
        self._last_frame = None
        self.last = None


def build_guard(library: Any, *, unknown_timeout_s: float | None = DEFAULT_UNKNOWN_TIMEOUT_S, label: str = "", **kwargs: Any) -> SafetyGuard:
    """生产入口：白名单/阈值按当前模板库现算。"""
    return SafetyGuard(
        library,
        whitelist=build_whitelist(library),
        thresholds=build_thresholds(library),
        unknown_timeout_s=unknown_timeout_s,
        label=label,
        **kwargs,
    )


def preflight(frame: Any, library: Any, *, snapshot_dir: Any | None = None) -> SafetyDecision:
    """任务开跑前的一帧检查：只拦硬停，并把现场截图存下来。

    软停要看「停留多久」，开机前没有时长可判，所以这里不判软停。
    """
    decision = hard_stop_check(frame, library)
    if decision.hard_stop:
        path = snapshot(frame, "hard-stop", directory=snapshot_dir, label="preflight")
        if path is not None:
            log.error("硬停现场已保存: %s", path)
    return decision


__all__ = [
    "DEFAULT_FORBIDDEN_THRESHOLD",
    "DEFAULT_UNKNOWN_TIMEOUT_S",
    "ENSURE_HOME_UNKNOWN_TIMEOUT_S",
    "MIN_WHITELIST_THRESHOLD",
    "PAGE_ANCHOR_ROLES",
    "SafetyDecision",
    "SafetyGuard",
    "Verdict",
    "build_guard",
    "build_thresholds",
    "build_whitelist",
    "classify",
    "hard_stop_check",
    "load_whitelist",
    "preflight",
    "snapshot",
]
