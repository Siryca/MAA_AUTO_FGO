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

from agent.infra.fileio import atomic_write_json

# 默认技能顺序：第 1 回合全开（1→2→3）。
DEFAULT_SKILL_ORDER: tuple[int, ...] = (1, 2, 3)
# 技能序号范围（FGO 每名从者固定 3 个主动技能）。
SKILL_INDEX_MIN, SKILL_INDEX_MAX = 1, 3

# ---- 宝具类型（2026-11-14 用户两次指出后定型）----
#
# 用户原话：「梅林的宝具是辅助型的没有伤害所以第三回合没有把怪清完」、
# 「3T 速刷是需要三个从者都是群体伤害宝具的」、
# 「狂阶武藏是群体宝具，关于宝具的信息，你可以从从者资料库里找找」。
#
# 三个取值，来自 `assets/resource/base/np_types.json` 的 `effectFlags`
# （**不是「种类」字段**——狂阶武藏和剑阶武藏都写「対人宝具」，但一个是全体一个是单体）：
#   - `aoe`：敌方全体伤害。3T 速刷要求**三人全是这个**。
#   - `single`：敌方单体伤害。有伤害但清不掉一波，3T 会在某一波卡住。
#   - `assist`：辅助宝具（梅林、孔明、玉藻前这类）。**单独放等于白费一回合**。
#
# 用户配置 > 数据表 > `unknown`。`unknown` 在决策层按「伤害宝具」对待：
# 误判成伤害只是「可能会放」，误判成辅助会让本该放的宝具一直不放——后者更糟。
NP_TYPE_AOE = "aoe"
NP_TYPE_SINGLE = "single"
NP_TYPE_ASSIST = "assist"
NP_TYPE_UNKNOWN = "unknown"
NP_TYPES: tuple[str, ...] = (NP_TYPE_AOE, NP_TYPE_SINGLE, NP_TYPE_ASSIST, NP_TYPE_UNKNOWN)
#: 旧版只有 attack/assist 两值，`attack` 语义模糊，统一归到 unknown
_LEGACY_NP_TYPES = {"attack": NP_TYPE_UNKNOWN}

# v2 起支持 np_type；v1 文件（只有 skill_order）仍然能读，缺字段按 attack。
SCHEMA_VERSION = 2


@dataclass(frozen=True)
class ServantSkillConfig:
    """单个从者的技能顺序 + 宝具类型。"""

    servant_id: str
    skill_order: tuple[int, ...] = DEFAULT_SKILL_ORDER
    #: aoe / single / assist / unknown（默认 unknown = 查数据表）
    np_type: str = NP_TYPE_UNKNOWN
    #: 技能目标：`((技能序号, 目标), ...)`，目标是 `"self"`（默认）或 `"slotN"`。
    #:
    #: 为什么需要：FGO 里有大量**给队友**的技能（摩根的 2 技能「湖之加護」给单体充能、
    #: 梅林的 1 技能给单体加攻……）。不指定目标时，游戏会弹「请选择对象」遮罩，
    #: 而 runtime 只会点回**施法者自己**——等于把给队友的 buff 全砸在自己身上。
    #: 3T 编排里这直接决定能不能三人满 NP。
    targets: tuple[tuple[int, str], ...] = ()

    @property
    def is_assist_np(self) -> bool:
        return self.np_type == NP_TYPE_ASSIST

    def target_for(self, skill_index: int) -> str | None:
        """查某技能的指定目标；没配返回 None（= 交给 runtime 的默认行为）。"""
        for index, target in self.targets:
            if index == skill_index:
                return target
        return None

    def describe(self) -> str:
        np_note = "（辅助宝具）" if self.is_assist_np else ""
        tgt = "".join(f" #{i}→{t}" for i, t in self.targets)
        return f"{self.servant_id}: 技能顺序 {'→'.join(map(str, self.skill_order))}{np_note}{tgt}"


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
                targets=_parse_targets(spec.get("skill_targets")),
            )
            for sid, spec in raw.get("servants", {}).items()
        }

    def save(self) -> None:
        """把当前配置原子写入 config/servant_skills.json（写一半崩溃不会留下半截 JSON）。"""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        payload: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "enabled": self._enabled,
            "servants": {
                sid: {
                    "skill_order": list(cfg.skill_order),
                    "np_type": cfg.np_type,
                    **(
                        {"skill_targets": {str(i): t for i, t in cfg.targets}}
                        if cfg.targets
                        else {}
                    ),
                }
                for sid, cfg in self._servants.items()
            },
        }
        atomic_write_json(self._path, payload)

    def set_order(self, servant_id: str | int, skill_order: tuple[int, ...]) -> None:
        """设置（或覆盖）某从者的技能顺序。空元组表示「清空为默认」。"""
        sid = str(servant_id)
        order = tuple(skill_order) or DEFAULT_SKILL_ORDER
        _validate_order(order)
        old = self._servants.get(sid)
        self._servants[sid] = ServantSkillConfig(
            servant_id=sid,
            skill_order=order,
            np_type=old.np_type if old else NP_TYPE_UNKNOWN,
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
        """查某从者的宝具类型：**用户配置 > 数据表 > unknown**。

        ⚠ **不受 `enabled` 开关影响**：`enabled` 管的是「用不用我的技能顺序」，
        而宝具范围是客观事实——关掉开关也不该把梅林的宝具当伤害宝具放。
        """
        cfg = self._servants.get(str(servant_id))
        if cfg is not None and cfg.np_type != NP_TYPE_UNKNOWN:
            return cfg.np_type
        from agent.battle.np_types import get_np_type_table  # noqa: PLC0415

        return get_np_type_table().np_type(servant_id)

    def is_assist_np(self, servant_id: str | int) -> bool:
        return self.np_type_of(servant_id) == NP_TYPE_ASSIST

    def set_np_type(self, servant_id: str | int, np_type: str) -> None:
        """设置某从者的宝具类型（覆盖数据表）。未知值抛 ValueError。"""
        np_type = _LEGACY_NP_TYPES.get(np_type, np_type)
        if np_type not in NP_TYPES:
            raise ValueError(f"np_type 只能是 {NP_TYPES}，实际 {np_type!r}")
        sid = str(servant_id)
        old = self._servants.get(sid)
        self._servants[sid] = ServantSkillConfig(
            servant_id=sid,
            skill_order=old.skill_order if old else DEFAULT_SKILL_ORDER,
            np_type=np_type,
        )

    def target_for(self, servant_id: str | int, skill_index: int) -> str | None:
        """查某从者某个技能的指定目标（None = 不指定）。"""
        cfg = self._servants.get(str(servant_id))
        return cfg.target_for(skill_index) if cfg else None

    def set_target(self, servant_id: str | int, skill_index: int, target: str) -> None:
        """设置技能目标（`"self"` / `"slotN"`）。未知值抛 ValueError。"""
        if target != "self" and not _is_slot_target(target):
            raise ValueError(f"target 只能是 'self' 或 'slotN'，实际 {target!r}")
        if not (SKILL_INDEX_MIN <= int(skill_index) <= SKILL_INDEX_MAX):
            raise ValueError(f"技能序号应为 {SKILL_INDEX_MIN}~{SKILL_INDEX_MAX}")
        sid = str(servant_id)
        old = self._servants.get(sid) or ServantSkillConfig(servant_id=sid)
        merged = {i: t for i, t in old.targets}
        merged[int(skill_index)] = target
        self._servants[sid] = ServantSkillConfig(
            servant_id=sid,
            skill_order=old.skill_order,
            np_type=old.np_type,
            targets=tuple(sorted(merged.items())),
        )

    def configured_ids(self) -> list[str]:
        """返回所有已显式配置的从者 id。"""
        return sorted(self._servants)

    def __len__(self) -> int:
        return len(self._servants)


def _parse_targets(raw: Any) -> tuple[tuple[int, str], ...]:
    """解析 `skill_targets`（`{"2": "slot2"}`）。

    非法项**跳过而不是抛错**：技能目标配错不该让整场战斗起不来，
    退化成「不指定目标」比崩掉安全。
    """
    if not isinstance(raw, dict):
        return ()
    out: list[tuple[int, str]] = []
    for key, value in raw.items():
        try:
            index = int(key)
        except (TypeError, ValueError):
            continue
        if not (SKILL_INDEX_MIN <= index <= SKILL_INDEX_MAX):
            continue
        target = str(value or "").strip()
        if target == "self" or _is_slot_target(target):
            out.append((index, target))
    return tuple(sorted(out))


def _is_slot_target(text: str) -> bool:
    """`"slot1"` / `"slot2"` / `"slot3"`。"""
    if not text.startswith("slot"):
        return False
    try:
        return int(text[4:]) in (1, 2, 3)
    except (TypeError, ValueError):
        return False


def _normalize_np_type(value: Any) -> str:
    """把配置里的 np_type 归一化；缺失/非法/旧值一律归到 unknown（= 查数据表）。"""
    text = str(value or "").strip().lower()
    text = _LEGACY_NP_TYPES.get(text, text)
    return text if text in NP_TYPES else NP_TYPE_UNKNOWN


def _validate_order(order: tuple[int, ...]) -> None:
    if len(order) != len(set(order)):
        raise ValueError(f"技能顺序不能重复: {order}")
    for i in order:
        if not (SKILL_INDEX_MIN <= i <= SKILL_INDEX_MAX):
            raise ValueError(f"技能序号越界: {i}（应为 {SKILL_INDEX_MIN}~{SKILL_INDEX_MAX}）")
