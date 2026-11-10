"""数据层：游戏知识（从者/职阶/稀有度）索引，与视觉识别解耦。"""

from agent.data.servant_index import CLASS_ID_TO_NAME, ServantEntry, ServantIndex, build_index

__all__ = ["CLASS_ID_TO_NAME", "ServantEntry", "ServantIndex", "build_index"]
