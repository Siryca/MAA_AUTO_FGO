"""识别层：模板匹配 + 短间隔识别循环。

与 pipeline 的分工：pipeline 负责「页面跳转与兜底」，本层负责「读状态」。
两者共用同一份 templates.json 与同一套阈值，不允许各写一份。
"""

from agent.vision.class_icon import CLASS_LABELS, ClassHit, ClassIconLibrary
from agent.vision.classify import (
    PAGE,
    TRANSITION,
    UNIDENTIFIED,
    Snapshot,
    snapshot,
    wait_until_page,
)
from agent.vision.formation import SlotInfo, candidates_for, read_slots
from agent.vision.ce_face import CEHit, CraftEssenceLibrary
from agent.vision.servant_face import FaceHit, ServantFaceLibrary
from agent.vision.matcher import (
    GREEN_MIN_RATIO,
    GREEN_TOLERANCE,
    Hit,
    TemplateLibrary,
    TemplateSpec,
    green_mask_of,
)
from agent.vision.rarity import count_stars
from agent.vision.scan import ScanResult, scan_list
from agent.vision.servant import MIN_MARGIN, MIN_SCORE, ServantHit, ServantLibrary
from agent.vision.watcher import WatchResult, wait_freeze, watch

__all__ = [
    "CLASS_LABELS",
    "CEHit",
    "ClassHit",
    "ClassIconLibrary",
    "CraftEssenceLibrary",
    "FaceHit",
    "GREEN_MIN_RATIO",
    "GREEN_TOLERANCE",
    "Hit",
    "MIN_MARGIN",
    "MIN_SCORE",
    "PAGE",
    "TRANSITION",
    "UNIDENTIFIED",
    "ServantHit",
    "ServantLibrary",
    "ServantFaceLibrary",
    "SlotInfo",
    "Snapshot",
    "TemplateLibrary",
    "TemplateSpec",
    "ScanResult",
    "WatchResult",
    "candidates_for",
    "count_stars",
    "green_mask_of",
    "read_slots",
    "scan_list",
    "snapshot",
    "wait_freeze",
    "wait_until_page",
    "watch",
]
