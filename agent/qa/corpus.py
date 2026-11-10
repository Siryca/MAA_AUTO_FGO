"""可判定验收语料库：帧 + 期望断言 + 零容忍回放。

对应 docs/qa/acceptance-criteria.md §3.1 的门：
    verified ≥ 40 帧（battle 域 ≥ 25）、含负样本帧占比 ≥ 30%、
    零容忍（任一帧断言失败即 FAIL）、计数下限防「删帧通过」。

设计要点：
- 断言是**可执行的**（kind + expect），不是文字描述。回放时真的跑识别器比对。
- 每帧区分 `verified`（专家/实测确认，计入 §3.1 计数）与 `baseline`
  （自动生成的当前行为快照，只作回归基线，不计入计数）。这样自动建库不会
  虚报「已验收」——差多少帧一目了然。
- `negative=True` 的断言是负样本（期望「不该命中」），用于统计负样本占比。
- 识别器统一在 AssertionRunner 里延迟加载并缓存，避免逐帧重建。

真源：assets/qa/corpus.json（随仓库走，截图路径相对项目根）。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

SCHEMA_VERSION = 1

DOMAINS = ("home", "login", "battle", "formation", "quest", "result", "daily", "other")
ASSERTION_KINDS = ("phase", "hand", "skills", "numeric", "class_icons", "template")

# §3.1 门
MIN_VERIFIED_FRAMES = 40
MIN_BATTLE_FRAMES = 25
MIN_NEGATIVE_RATIO = 0.30


@dataclass(frozen=True)
class Assertion:
    """一条可执行断言。"""

    kind: str  # phase / hand / skills / numeric / class_icons / template
    expect: Any
    target: str = ""  # kind=template 时的模板名
    negative: bool = False  # 负样本：期望 actual != expect

    def describe(self) -> str:
        sign = "≠" if self.negative else "="
        tail = f" [{self.target}]" if self.target else ""
        return f"{self.kind}{tail} {sign} {self.expect}"


@dataclass(frozen=True)
class CorpusFrame:
    """一帧语料。"""

    path: str  # 相对项目根
    domain: str
    assertions: tuple[Assertion, ...] = ()
    verified: bool = False  # 计入 §3.1 计数
    origin: str = "auto_baseline"  # auto_baseline / measured / expert
    note: str = ""

    @property
    def has_negative(self) -> bool:
        return any(a.negative for a in self.assertions)


@dataclass
class Corpus:
    schema_version: int = SCHEMA_VERSION
    frames: list[CorpusFrame] = field(default_factory=list)

    def stats(self) -> dict[str, Any]:
        verified = [f for f in self.frames if f.verified]
        battle = [f for f in verified if f.domain == "battle"]
        negative = [f for f in self.frames if f.has_negative]
        ratio = len(negative) / len(self.frames) if self.frames else 0.0
        return {
            "total_frames": len(self.frames),
            "verified_frames": len(verified),
            "battle_frames": len(battle),
            "negative_frames": len(negative),
            "negative_ratio": round(ratio, 4),
        }

    def gate(self) -> dict[str, bool]:
        """§3.1 的计数门（不含零容忍，零容忍由回放结果判定）。"""
        s = self.stats()
        return {
            "verified_min": s["verified_frames"] >= MIN_VERIFIED_FRAMES,
            "battle_min": s["battle_frames"] >= MIN_BATTLE_FRAMES,
            "negative_ratio": s["negative_ratio"] >= MIN_NEGATIVE_RATIO,
        }


def load_corpus(path: Any) -> Corpus:
    import json  # noqa: PLC0415

    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema_version") != SCHEMA_VERSION:
        raise ValueError(f"corpus schema_version 应为 {SCHEMA_VERSION}")
    frames = []
    for f in data.get("frames", []):
        assertions = tuple(
            Assertion(
                kind=a["kind"],
                expect=a.get("expect"),
                target=a.get("target", ""),
                negative=bool(a.get("negative", False)),
            )
            for a in f.get("assertions", [])
        )
        frames.append(
            CorpusFrame(
                path=f["path"],
                domain=f.get("domain", "other"),
                assertions=assertions,
                verified=bool(f.get("verified", False)),
                origin=f.get("origin", "auto_baseline"),
                note=f.get("note", ""),
            )
        )
    return Corpus(frames=frames)


def save_corpus(corpus: Corpus, path: Any) -> None:
    import json  # noqa: PLC0415

    payload = {
        "schema_version": SCHEMA_VERSION,
        "frames": [
            {
                "path": f.path,
                "domain": f.domain,
                "verified": f.verified,
                "origin": f.origin,
                "note": f.note,
                "assertions": [
                    {
                        "kind": a.kind,
                        "expect": a.expect,
                        "target": a.target,
                        "negative": a.negative,
                    }
                    for a in f.assertions
                ],
            }
            for f in corpus.frames
        ],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


@dataclass(frozen=True)
class AssertionResult:
    frame: str
    assertion: Assertion
    actual: Any
    passed: bool
    error: str = ""


class AssertionRunner:
    """执行断言。识别器延迟加载并缓存。"""

    def __init__(self, image_root: Any, templates_json: Any, resource_root: Any) -> None:
        self._image_root = image_root
        self._templates_json = templates_json
        self._resource_root = resource_root
        self._lib = None
        self._class_lib = None
        self._status_reader = None

    @property
    def lib(self):
        if self._lib is None:
            from agent.vision.matcher import TemplateLibrary  # noqa: PLC0415

            self._lib = TemplateLibrary(self._templates_json, self._resource_root)
        return self._lib

    @property
    def class_lib(self):
        if self._class_lib is None:
            from agent.vision.class_icon import ClassIconLibrary  # noqa: PLC0415

            self._class_lib = ClassIconLibrary(self._image_root)
        return self._class_lib

    @property
    def status_reader(self):
        if self._status_reader is None:
            from agent.state.status import StatusReader  # noqa: PLC0415

            numeric_json = self._resource_root / "base" / "numeric.json"
            digits = self._image_root / "digits"
            self._status_reader = StatusReader(numeric_json, self.lib, digits)
        return self._status_reader

    def actual(self, frame: Any, assertion: Assertion) -> Any:
        """跑出断言对应的实际值。"""
        kind = assertion.kind
        if kind == "phase":
            from agent.battle.perception import perceive_phase  # noqa: PLC0415

            return perceive_phase(frame, self.lib).phase.value
        if kind == "hand":
            from agent.battle.hand import CardColor, read_hand  # noqa: PLC0415

            m = {CardColor.BUSTER: "R", CardColor.ARTS: "B", CardColor.QUICK: "G", CardColor.UNKNOWN: "?"}
            return "".join(m[c.color] for c in read_hand(frame).cards)
        if kind == "skills":
            from agent.battle.skills import read_skills  # noqa: PLC0415

            return sum(1 for s in read_skills(frame, self.lib) if s.available)
        if kind == "numeric":
            snap = self.status_reader.read(frame)
            return snap.describe() if snap.ok() else "unreadable"
        if kind == "class_icons":
            return len(self.class_lib.detect(frame))
        if kind == "template":
            return bool(self.lib.match(frame, assertion.target).matched)
        raise ValueError(f"未知断言类型: {kind}")

    def run_one(self, frame_path: str, frame: Any, assertion: Assertion) -> AssertionResult:
        try:
            actual = self.actual(frame, assertion)
        except Exception as exc:  # noqa: BLE001
            return AssertionResult(frame_path, assertion, None, False, f"识别异常: {exc}")
        matched = actual == assertion.expect
        passed = (not matched) if assertion.negative else matched
        return AssertionResult(frame_path, assertion, actual, passed)


@dataclass
class ReplayReport:
    """一次回放的结果。"""

    results: list[AssertionResult] = field(default_factory=list)
    stats: dict[str, Any] = field(default_factory=dict)
    gate: dict[str, bool] = field(default_factory=dict)
    missing_frames: list[str] = field(default_factory=list)

    @property
    def failures(self) -> list[AssertionResult]:
        return [r for r in self.results if not r.passed]

    @property
    def ok(self) -> bool:
        return not self.failures and not self.missing_frames and all(self.gate.values())

    def describe(self) -> str:
        s = self.stats
        return (
            f"帧 {s.get('total_frames', 0)}（verified {s.get('verified_frames', 0)} / "
            f"battle {s.get('battle_frames', 0)} / 负样本 {s.get('negative_ratio', 0):.0%}）· "
            f"断言 {len(self.results)} 失败 {len(self.failures)} · "
            f"计数门 {sum(self.gate.values())}/{len(self.gate)} → "
            f"{'PASS' if self.ok else 'FAIL'}"
        )


def replay(corpus: Corpus, runner: AssertionRunner, load_image: Any, root: Any) -> ReplayReport:
    """零容忍回放：逐帧逐断言执行，收集全部失败（不提前退出）。"""
    report = ReplayReport(stats=corpus.stats(), gate=corpus.gate())
    for f in corpus.frames:
        path = root / f.path
        if not path.exists():
            report.missing_frames.append(f.path)
            continue
        frame = load_image(str(path))
        for a in f.assertions:
            report.results.append(runner.run_one(f.path, frame, a))
    return report
