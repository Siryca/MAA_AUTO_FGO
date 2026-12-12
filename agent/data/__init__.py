"""数据层：游戏知识（从者/职阶/稀有度）索引，与视觉识别解耦。"""

from agent.data.servant_index import (
    CLASS_ALIASES,
    CLASS_ID_TO_NAME,
    CLASS_ORDER,
    INDEX_SCHEMA_VERSION,
    ServantEntry,
    ServantIndex,
    build_index,
    default_index_paths,
    load_index,
    normalize_class_name,
    save_index,
)

__all__ = [
    "CLASS_ALIASES",
    "CLASS_ID_TO_NAME",
    "CLASS_ORDER",
    "INDEX_SCHEMA_VERSION",
    "ServantEntry",
    "ServantIndex",
    "build_index",
    "default_index_paths",
    "load_index",
    "normalize_class_name",
    "save_index",
]
