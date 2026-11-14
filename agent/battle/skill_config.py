"""从者技能使用顺序配置（用户级，可热改）。

语义（与用户确认）：
- 每个从者配一份「技能释放顺序」`skill_order`，如 [1, 3, 2] 表示先放技能 1、
  再技能 3、最后技能 2。
- 从者上场后的第 1 回合，按 `skill_order` 顺序释放（技能可用的话）；
- 之后每回合检查技能 CD，冷却完毕就按同一顺序释放。
- **未配置的从者**：默认 `(1, 2, 3)`——第 1 回合全开，之后 CD 好就放。
- **启用开关 `enabled`**（用户确认，见 docs/adr/ADR-005）：
  - 关掉开关（`enabled=False`）= **走默认全开**，即所有从者都按 `(1,2,3)`；
  - 打开开关（`enabled=True`，默认）= 查询用户配置，未配置的从者仍默认 `(1,2,3)`。
  开关的语义是「是否启用我的自定义技能顺序」，不是「是否放技能」——关掉不会
  让从者不放技能，而是回到默认自动行为。

数据是纯配置（只描述「顺序」，不描述「何时放」——那个节奏由 decider 决定），
存成 JSON 到 `config/servant_skills.json`（写入用户数据目录，安装目录只读）。

字段命名：从者 id 用字符串键（JSON 键必须是字符串），内部与 chaldea 的
id 对齐（见 agent/data/servant_index.py）。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

# 默认技能顺序：第 1 回合全开（1→2→3）。
DEFAULT_SKILL_ORDER: tuple[int, ...] = (1, 2, 3)
# 技能序号范围（FGO 每名从者固定 3 个主动技能）。
SKILL_INDEX_MIN, SKILL_INDEX_MAX = 1, 3

# ---- 宝具类型（2026-11-14 用户指出后新增）----
#
# 用户原话：「梅林的宝具是辅助型的没有伤害所以第三回合没有把怪清完」、
# 「3T 速刷是需要三个从者都是群体伤害宝具的」。
#
# 这条对打法有硬约束，程序必须知道：
#   - `attack`（默认）：伤害宝具。3T 速刷要求**三人全是群体(全体)伤害宝具**，
#     否则一波清不掉、T 数就上去了。
#   - `assist`：辅助宝具（梅林、孔明、玉藻前这类）。**单独放等于白费一回合**——
#     不放伤害、还占掉一次出卡机会。所以 decider 会把「本回合只轮到辅助宝具」
#     的情况改成用普通卡。
#
# 没配的从者一律按 `attack` 处理：误判成攻击型只是「可能会放」，误判成辅助型
# 会让本该放的宝具一直不放——后者更糟。
NP_TYPE_ATTACK = "attack"
NP_TYPE_ASSIST = "assist"
NP_TYPES: tuple[str, ...] = (NP_TYPE_ATTACK, NP_TYPE_ASSIST)

# v2 起支持 np_type；v1 文件（只有 skill_order）仍然能读，缺字段按 attack。
SCHEMA_VERSION = 2


@dataclass(frozen=True)
class ServantSkillConfig:
    """单个从者的技能顺序 + 宝具类型。"""

    servant_id: str
    skill_order: tuple[int, ...] = DEFAULT_SKILL_ORDER
    #: "attack"（伤害，默认）或 "assist"（辅助，单独放没意义）
    np_type: str = NP_TYPE_ATTACK

    @property
    def is_assist_np(self) -> bool:
        return self.np_type == NP_TYPE_ASSIST

    def describe(self) -> str:
        np_note = "（辅助宝具）" if self.is_assist_np else ""
        return f"{self.servant_id}: 技能顺序 {'→'.join(map(str, self.skill_order))}{np_note}"


def _default_path() -> Path:
    """配置文件的默认位置：用户数据目录 config/servant_skills.json。"""
    from agent.infra.paths import paths  # noqa: PLC0415

    return paths().config / "servant_skills.json"


class SkillConfigStore:
    """从者技能顺序配置的读写与查询。"""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path or _default_path()
        self._servants: dict[str, ServantSkillConfig] = {}
        self._enabled = True
        if self._path.exists():
            self.load()

    @property
    def path(self) -> Path:
        return self._path

    @property
    def enabled(self) -> bool:
        """启用开关：True = 启用自定义技能顺序，False = 走默认全开。"""
        return self._enabled

    def set_enabled(self, value: bool) -> None:
        """设置启用开关。关掉 = 走默认全开（不是不放技能）。"""
        self._enabled = bool(value)

    def load(self) -> None:
        import json

        raw = json.loads(self._path.read_text(encoding="utf-8"))
        version = raw.get("schema_version")
        if version not in (1, SCHEMA_VERSION):
            raise ValueError(
                f"servant_skills.json schema_version 应为 1 或 {SCHEMA_VERSION}，实际 {version}"
            )
        self._enabled = bool(raw.get("enabled", True))
        self._servants = {
            sid: ServantSkillConfig(
                servant_id=sid,
                skill_order=tuple(spec.get("skill_order", DEFAULT_SKILL_ORDER)),
                np_type=_normalize_np_type(spec.get("np_type")),
            )
            for sid, spec in raw.get("servants", {}).items()
        }

    def save(self) -> None:
        import json

        self._path.parent.mkdir(parents=True, exist_ok=True)
        payload: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "enabled": self._enabled,
            "servants": {
                sid: {"skill_order": list(cfg.skill_order), "np_type": cfg.np_type}
                for sid, cfg in self._servants.items()
            },
        }
        self._path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def set_order(self, servant_id: str | int, skill_order: tuple[int, ...]) -> None:
        """设置（或覆盖）某从者的技能顺序。空元组表示「清空为默认」。"""
        sid = str(servant_id)
        order = tuple(skill_order) or DEFAULT_SKILL_ORDER
        _validate_order(order)
        old = self._servants.get(sid)
        self._servants[sid] = ServantSkillConfig(
            servant_id=sid,
            skill_order=order,
            np_type=old.np_type if old else NP_TYPE_ATTACK,
        )

    def remove(self, servant_id: str | int) -> None:
        """移除某从者的显式配置（回到默认行为）。"""
        self._servants.pop(str(servant_id), None)

    def order_for(self, servant_id: str | int) -> tuple[int, ...]:
        """查某从者的技能顺序；开关关闭或未配置返回默认 (1,2,3)。"""
        if not self._enabled:
            return DEFAULT_SKILL_ORDER
        cfg = self._servants.get(str(servant_id))
        return cfg.skill_order if cfg else DEFAULT_SKILL_ORDER

    def np_type_of(self, servant_id: str | int) -> str:
        """查某从者的宝具类型（attack / assist）。未配置按 attack。

        ⚠ **不受 `enabled` 开关影响**：`enabled` 管的是「用不用我的技能顺序」，
        而宝具是不是辅助型是客观事实——关掉开关也不该把梅林的宝具当伤害宝具放。
        """
        cfg = self._servants.get(str(servant_id))
        return cfg.np_type if cfg else NP_TYPE_ATTACK

    def is_assist_np(self, servant_id: str | int) -> bool:
        return self.np_type_of(servant_id) == NP_TYPE_ASSIST

    def set_np_type(self, servant_id: str | int, np_type: str) -> None:
        """设置某从者的宝具类型。未知值抛 ValueError（不静默降级）。"""
        if np_type not in NP_TYPES:
            raise ValueError(f"np_type 只能是 {NP_TYPES}，实际 {np_type!r}")
        sid = str(servant_id)
        old = self._servants.get(sid)
        self._servants[sid] = ServantSkillConfig(
            servant_id=sid,
            skill_order=old.skill_order if old else DEFAULT_SKILL_ORDER,
            np_type=np_type,
        )

    def configured_ids(self) -> list[str]:
        """返回所有已显式配置的从者 id。"""
        return sorted(self._servants)

    def __len__(self) -> int:
        return len(self._servants)


def _normalize_np_type(value: Any) -> str:
    """把配置里的 np_type 归一化；缺失/非法一律按 attack。"""
    text = str(value or "").strip().lower()
    return text if text in NP_TYPES else NP_TYPE_ATTACK


def _validate_order(order: tuple[int, ...]) -> None:
    if len(order) != len(set(order)):
        raise ValueError(f"技能顺序不能重复: {order}")
    for i in order:
        if not (SKILL_INDEX_MIN <= i <= SKILL_INDEX_MAX):
            raise ValueError(f"技能序号越界: {i}（应为 {SKILL_INDEX_MIN}~{SKILL_INDEX_MAX}）")
