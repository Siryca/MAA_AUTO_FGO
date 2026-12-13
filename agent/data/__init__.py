"""数据层：游戏知识（从者/职阶/稀有度/图鉴）索引，与视觉识别解耦。"""

from agent.data.atlas_index import (
    ATLAS_KINDS,
    ATLAS_KIND_LABELS,
    ATLAS_SCHEMA_VERSION,
    AtlasEntry,
    AtlasIndex,
    build_atlas,
    load_atlas,
    save_atlas,
)
from agent.data.ce_face_index import load_ce_face_index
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
    "ATLAS_KINDS",
    "ATLAS_KIND_LABELS",
    "ATLAS_SCHEMA_VERSION",
    "AtlasEntry",
    "AtlasIndex",
    "CLASS_ALIASES",
    "CLASS_ID_TO_NAME",
    "CLASS_ORDER",
    "INDEX_SCHEMA_VERSION",
    "ServantEntry",
    "ServantIndex",
    "build_atlas",
    "build_index",
    "default_index_paths",
    "load_atlas",
    "load_ce_face_index",
    "load_index",
    "normalize_class_name",
    "save_atlas",
    "save_index",
]
