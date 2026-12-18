"""每日任务副本设置：副本类型（经验本 / 材料本 / 量子本）+ 难度（初级…极级）。

**为什么要这个**

「刷每日任务」（entry `主线调度`）以前的选关逻辑是「在中级→初级→上级→超级里
挑第一个没打过的」，于是默认落在每日任务列表排在最上面的**经验本**（搜集种火）。
2026-12-18 用户要求：每日任务要能选**打哪一类副本**，还要能选**难度**。

实机核对（2026-12-18，国服每日任务页，1280×720）：

- 列表顺序固定为 经验本 → 材料本 → 量子本（共 15 行，每类 5 档）；
- 三类副本的难度与 AP 完全一致：初级 10 / 中级 20 / 上级 30 / 超级 40 / 极级 40；
- 标题写法：
  - 经验本：`每日替换 搜集种火<剑·骑篇> 初级`（<剑·骑篇> 每天轮换）；
  - 材料本：`每日替换 术之修炼场 初级`（每天只出现当天职阶的 5 档）；
  - 量子本：`打开宝物库之门 初级`。

**材料本是每日轮换本**：每天一个职阶的修炼场。具体周几开哪个职阶还没记录，
`TRAINING_GROUND_ROTATION` 先留空（用户 2026-12-18 明确要求）。留空时材料本
只按「修炼场」+ 难度匹配（当天列表里只有当天职阶的修炼场，不会点错）；之后
把「周几 → 职阶字」逐日补进表里，选关时会额外要求标题包含该职阶字做校验。

**每日任务的指定助战**：再提供三项可选的助战偏好——从者 / 礼装 / 好友，
三项都可以为空（空 = 按「设置 → 助战选择」的全局设置）。填了的话由
`select_daily_quest` 写进进程级提示，`select_support` 把它们插到候选链最前，
找不到仍逐级回退（去礼装 → 全局助战设置 → 客将 → 任意）。

存到用户数据目录 ``config/daily.json``，安装目录保持只读。
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path

#: 副本类型（写成英文键，GUI 显示中文）。
CATEGORY_EXP = "exp"  # 经验本：每日替换 搜集种火
CATEGORY_CLASS = "class"  # 材料本：每日替换 X之修炼场（职阶每日轮换）
CATEGORY_QP = "qp"  # 量子本：打开宝物库之门
CATEGORY_CHOICES: tuple[str, ...] = (CATEGORY_EXP, CATEGORY_CLASS, CATEGORY_QP)
CATEGORY_SHORT_LABELS = {
    CATEGORY_EXP: "经验本",
    CATEGORY_CLASS: "材料本",
    CATEGORY_QP: "量子本",
}
CATEGORY_LABELS = {
    CATEGORY_EXP: "经验本（每日替换 搜集种火）",
    CATEGORY_CLASS: "材料本（每日替换 修炼场）",
    CATEGORY_QP: "量子本（打开宝物库之门）",
}

#: 每日任务列表里三类副本标题的固定关键字（不含难度）。
CATEGORY_KEYWORDS = {
    CATEGORY_EXP: "搜集种火",
    CATEGORY_CLASS: "修炼场",
    CATEGORY_QP: "宝物库",
}

#: 难度档位（与每日任务列表里的五档一致，顺序固定）。
DIFFICULTIES: tuple[str, ...] = ("初级", "中级", "上级", "超级", "极级")

#: 各难度 AP 消耗（2026-12-18 实机逐行核对：三类副本一致）。
AP_COST_BY_DIFFICULTY = {
    "初级": 10,
    "中级": 20,
    "上级": 30,
    "超级": 40,
    "极级": 40,
}

DEFAULT_CATEGORY = CATEGORY_EXP
DEFAULT_DIFFICULTY = "中级"
SCHEMA_VERSION = 1

WEEKDAY_LABELS: tuple[str, ...] = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")

#: 修炼场每日轮换表：weekday（0=周一 … 6=周日）→ 当天开放的职阶（取关卡标题里的
#: 那个字，如 "术" 对应「术之修炼场」）。
#:
#: ⚠ 暂时留空（2026-12-18 用户：具体周几开启哪个职阶还需要记录）。
#: 留空时材料本只按「修炼场 + 难度」匹配；补全后会在关键词里追加职阶字，
#: 当列表里找不到该职阶的修炼场时直接失败，不会误打别的职阶。
TRAINING_GROUND_ROTATION: dict[int, str] = {}


def normalize_category(value: str) -> str:
    return value if value in CATEGORY_CHOICES else DEFAULT_CATEGORY


def today_weekday() -> int:
    """本地日期的 weekday（0=周一 … 6=周日）。单独成函数便于测试打桩。"""
    return date.today().weekday()


def normalize_difficulty(value: str) -> str:
    return value if value in DIFFICULTIES else DEFAULT_DIFFICULTY


def training_ground_class(weekday: int | None) -> str | None:
    """当天（0=周一 … 6=周日）开放的修炼场职阶；轮换表留空或未记录时返回 None。"""
    if weekday is None:
        return None
    return TRAINING_GROUND_ROTATION.get(int(weekday))


def quest_keywords(
    category: str,
    difficulty: str,
    weekday: int | None = None,
) -> tuple[str, ...]:
    """把（副本类型, 难度）翻译成每日任务列表 OCR 行的匹配关键词。

    - 经验本 → ("搜集种火", 难度)：<剑·骑篇> 等副标题每天变，不能用它；
    - 材料本 → ("修炼场", 难度)，轮换表填了当天职阶时追加职阶字；
    - 量子本 → ("宝物库", 难度)：「打开宝物库之门 极级」。
    """
    cat = normalize_category(category)
    diff = normalize_difficulty(difficulty)
    base = CATEGORY_KEYWORDS[cat]
    if cat == CATEGORY_CLASS:
        class_name = training_ground_class(weekday)
        if class_name:
            return (base, class_name, diff)
    return (base, diff)


def ap_cost_for(difficulty: str) -> int:
    """该难度的 AP 消耗；非法难度按默认难度处理。"""
    diff = normalize_difficulty(difficulty)
    return AP_COST_BY_DIFFICULTY[diff]


def _default_path() -> Path:
    from agent.infra.paths import paths  # noqa: PLC0415

    return paths().config / "daily.json"


@dataclass
class DailyQuestConfig:
    """每日任务设置：副本类型 + 难度 + 可选「指定助战」（从者/礼装/好友，均可为空）。

    指定助战为空时完全走「设置 → 助战选择」的全局偏好；填了的话由
    ``select_daily_quest`` 放进进程级提示，``select_support`` 会把这几条候选
    插到全局候选之前（找不到仍逐级回退到全局/默认兜底）。
    """

    category: str = DEFAULT_CATEGORY
    difficulty: str = DEFAULT_DIFFICULTY
    support_servant: str = ""
    support_servant_ids: tuple[str, ...] = ()
    support_ce: str = ""
    support_ce_ids: tuple[str, ...] = ()
    support_friend: str = ""
    schema_version: int = SCHEMA_VERSION

    def normalized(self) -> "DailyQuestConfig":
        raw_ids = (
            (self.support_servant_ids,)
            if isinstance(self.support_servant_ids, str)
            else (self.support_servant_ids or ())
        )
        servant_ids = tuple(
            dict.fromkeys(
                str(x).strip() for x in raw_ids if str(x).strip().isdigit()
            )
        )
        raw_ce_ids = (
            (self.support_ce_ids,)
            if isinstance(self.support_ce_ids, str)
            else (self.support_ce_ids or ())
        )
        ce_ids = tuple(
            dict.fromkeys(
                str(x).strip() for x in raw_ce_ids if str(x).strip().isdigit()
            )
        )
        return DailyQuestConfig(
            category=normalize_category(self.category),
            difficulty=normalize_difficulty(self.difficulty),
            support_servant=(self.support_servant or "").strip(),
            support_servant_ids=servant_ids,
            support_ce=(self.support_ce or "").strip(),
            support_ce_ids=ce_ids,
            support_friend=(self.support_friend or "").strip(),
            schema_version=SCHEMA_VERSION,
        )

    def keywords(self, weekday: int | None = None) -> tuple[str, ...]:
        return quest_keywords(self.category, self.difficulty, weekday)

    def ap_cost(self) -> int:
        return ap_cost_for(self.difficulty)

    def has_support(self) -> bool:
        """是否填了任意一项「指定助战」。"""
        cfg = self.normalized()
        return bool(
            cfg.support_servant
            or cfg.support_servant_ids
            or cfg.support_ce
            or cfg.support_ce_ids
            or cfg.support_friend
        )

    def support_candidates(self) -> list[dict[str, object]]:
        """把「指定助战」展开成 select_support 的候选字典列表（保持顺序）。

        三项都可以为空：全空返回 []（走全局助战设置）。只填部分也允许：
        从者 / 好友名 / 礼装组合成一个候选；带礼装时再追加一条「去掉礼装」
        的降级候选（助战页礼装缩略条识别是 fail-closed，认不出时退回只按
        从者/好友名选，和全局 SupportConfig 同一套思路）。
        """
        cfg = self.normalized()
        base: dict[str, object] = {}
        if cfg.support_servant:
            base["servant"] = cfg.support_servant
        if cfg.support_servant_ids:
            base["servant_ids"] = list(cfg.support_servant_ids)
        if cfg.support_friend:
            base["player"] = cfg.support_friend
        out: list[dict[str, object]] = []
        if cfg.support_ce or cfg.support_ce_ids:
            with_ce = dict(base)
            if cfg.support_ce:
                with_ce["ce"] = cfg.support_ce
            if cfg.support_ce_ids:
                with_ce["ce_ids"] = list(cfg.support_ce_ids)
            out.append(with_ce)
            if base:
                out.append(base)
        elif base:
            out.append(base)
        return out

    def describe_support(self) -> str:
        """指定助战的一段人读文本（日志 / GUI）。"""
        cfg = self.normalized()
        parts: list[str] = []
        if cfg.support_servant:
            parts.append(f"从者={cfg.support_servant}")
        if cfg.support_ce:
            parts.append(f"礼装={cfg.support_ce}")
        if cfg.support_friend:
            parts.append(f"好友={cfg.support_friend}")
        if not parts:
            return "指定助战：未指定（按「助战选择」页的全局设置）"
        return "指定助战：" + "、".join(parts)

    def describe(self, weekday: int | None = None) -> str:
        """给人看的一句话（日志 / GUI 预览）。"""
        cfg = self.normalized()
        kw = "」「".join(cfg.keywords(weekday))
        text = (
            f"{CATEGORY_SHORT_LABELS[cfg.category]} · {cfg.difficulty}"
            f"（匹配含「{kw}」的行，AP {cfg.ap_cost()}）"
        )
        if cfg.category == CATEGORY_CLASS:
            class_name = training_ground_class(weekday)
            if class_name:
                text += f"；今日修炼场职阶：{class_name}"
            else:
                text += "；修炼场职阶轮换表暂留空，不限定职阶"
        return text


class DailyQuestConfigStore:
    """读写 ``config/daily.json``；文件不存在时使用默认值（经验本 · 中级）。"""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path or _default_path()

    @property
    def path(self) -> Path:
        return self._path

    def load(self) -> DailyQuestConfig:
        if not self._path.exists():
            return DailyQuestConfig()
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return DailyQuestConfig()
        if not isinstance(raw, dict):
            return DailyQuestConfig()

        def _ids(key: str) -> tuple[str, ...]:
            value = raw.get(key) or ()
            if isinstance(value, str):
                value = (value,)
            try:
                return tuple(str(x) for x in value if str(x).strip())
            except TypeError:
                return ()

        return DailyQuestConfig(
            category=str(raw.get("category", DEFAULT_CATEGORY) or DEFAULT_CATEGORY),
            difficulty=str(raw.get("difficulty", DEFAULT_DIFFICULTY) or DEFAULT_DIFFICULTY),
            support_servant=str(raw.get("support_servant", "") or ""),
            support_servant_ids=_ids("support_servant_ids"),
            support_ce=str(raw.get("support_ce", "") or ""),
            support_ce_ids=_ids("support_ce_ids"),
            support_friend=str(raw.get("support_friend", "") or ""),
        ).normalized()

    def save(self, config: DailyQuestConfig) -> None:
        config = config.normalized()
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(
            json.dumps(asdict(config), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def set(self, config: DailyQuestConfig) -> DailyQuestConfig:
        self.save(config)
        return config.normalized()


__all__ = [
    "AP_COST_BY_DIFFICULTY",
    "CATEGORY_CHOICES",
    "CATEGORY_CLASS",
    "CATEGORY_EXP",
    "CATEGORY_KEYWORDS",
    "CATEGORY_LABELS",
    "CATEGORY_QP",
    "CATEGORY_SHORT_LABELS",
    "DEFAULT_CATEGORY",
    "DEFAULT_DIFFICULTY",
    "DIFFICULTIES",
    "DailyQuestConfig",
    "DailyQuestConfigStore",
    "TRAINING_GROUND_ROTATION",
    "WEEKDAY_LABELS",
    "ap_cost_for",
    "normalize_category",
    "normalize_difficulty",
    "quest_keywords",
    "today_weekday",
    "training_ground_class",
]