"""Custom Action 的进程级上下文：重依赖缓存 + 出战从者映射单例。

MaaFW 的 Custom Action 每次触发都会 new 一个实例（run 里拿不到上次的状态），
所以跨节点共享的数据必须走进程级单例。这里缓存两类：

1. 重依赖（构建慢）：ServantLibrary（立绘库，1566 张）、ServantIndex（从者索引）、
   SkillConfigStore（技能配置）——每次 auto_battle 都要用，构建一次缓存；
2. 出战从者映射（servant_map）：由 identify_formation 节点识别后写入，
   auto_battle 节点读取。识别不到的从者不在表里，战斗引擎回退默认全开。

注意：servant_map 是「本场战斗」的临时状态，任务开始时应 clear，避免跨场串用。
"""

from __future__ import annotations

from pathlib import Path

from agent.infra.paths import paths as _get_paths

_library = None
_index = None
_skill_config = None
_servant_map: dict[int, str] = {}


def _chaldea_dir() -> Path:
    """chaldea 数据目录。开发环境硬编码，M4 数据管线就绪后切换。"""
    return Path("G:/FGO_Auto/chaldea/userdata/game")


def get_library():
    """ServantLibrary 单例（立绘库，构建慢，缓存）。"""
    global _library
    if _library is None:
        from agent.vision.servant import ServantLibrary  # noqa: PLC0415

        app = _get_paths()
        _library = ServantLibrary(app.resource / "base" / "image", cache_dir=app.index)
    return _library


def get_index():
    """ServantIndex 单例。"""
    global _index
    if _index is None:
        from agent.data.servant_index import build_index  # noqa: PLC0415

        app = _get_paths()
        _index = build_index(_chaldea_dir(), app.resource / "base" / "servant_names_cn.json")
    return _index


def get_skill_config():
    """SkillConfigStore 单例。"""
    global _skill_config
    if _skill_config is None:
        from agent.battle.skill_config import SkillConfigStore  # noqa: PLC0415

        _skill_config = SkillConfigStore()
    return _skill_config


def set_servant_map(servant_map: dict[int, str]) -> None:
    """写入本场战斗的出战从者映射（slot 1..3 → servant_id）。"""
    global _servant_map
    _servant_map = dict(servant_map)


def get_servant_map() -> dict[int, str]:
    """读取出战从者映射（副本，避免被调用方误改）。"""
    return dict(_servant_map)


def clear_servant_map() -> None:
    global _servant_map
    _servant_map = {}


def controller_adapters(context):
    """把 MaaFW 原生 controller 包装成 screencap/click 函数。

    返回 (screencap, click)，供 identify_formation 与 BattleRuntime 复用。
    """
    controller = context.tasker.controller

    def screencap():
        job = controller.post_screencap().wait()
        if not getattr(job.status, "succeeded", False):
            return None
        return job.get()

    def click(x: int, y: int) -> bool:
        job = controller.post_click(int(x), int(y)).wait()
        return bool(getattr(job.status, "succeeded", False))

    return screencap, click
