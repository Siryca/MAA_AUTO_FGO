"""可判定验收层：语料库 + 零容忍回放（docs/qa/acceptance-criteria.md §3.1）。"""

from agent.qa.corpus import (
    MIN_BATTLE_FRAMES,
    MIN_NEGATIVE_RATIO,
    MIN_VERIFIED_FRAMES,
    Assertion,
    AssertionResult,
    AssertionRunner,
    Corpus,
    CorpusFrame,
    ReplayReport,
    load_corpus,
    replay,
    save_corpus,
)

__all__ = [
    "MIN_BATTLE_FRAMES",
    "MIN_NEGATIVE_RATIO",
    "MIN_VERIFIED_FRAMES",
    "Assertion",
    "AssertionResult",
    "AssertionRunner",
    "Corpus",
    "CorpusFrame",
    "ReplayReport",
    "load_corpus",
    "replay",
    "save_corpus",
]
