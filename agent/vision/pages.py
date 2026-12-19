"""统一页面识别库（PageRecognizer）：一帧 → 「这是哪一页」。

**为什么要有它**（2026-12-19 用户提出）

以前没有一个地方统一回答「现在在哪一页」：`ensure_home`、`select_daily_quest`、
`select_fixed_quest`、`select_support`、`auto_battle` 各自只匹配自己关心的
一两块模板，默认自己就停在预期页面上。用户手动点走一步、游戏卡顿一下，
或者延迟弹出个弹窗，那一步就只能干等到超时失败。

现在把「页面」收敛成一个库：
    1. **页面 → 锚点模板**的映射只有一份来源：`templates.json` 里
       role ∈ {page_anchor, page_indicator, phase_indicator} 的 `host`，
       加上 `assets/safety/whitelist.json` 的补页（只有点击目标、没有页面
       锚点的页面）。和 `agent/safety/guard.py::build_whitelist` 同源，不手抄。
    2. 给一帧，返回最可能的规范页面名 + 命中模板/分数/框，以及全部候选；
       认不出就返回 None（**fail-closed**：调用方绝不能拿"认不出"去乱点）。
    3. 多个页面同时命中时按 `PAGE_PRIORITY` 取：**盖在别的页面上的弹窗优先**
       （终端居中弹窗 / 公告 / 体力弹窗……它们和底下的主界面会同时命中）。

⚠ 这里只做「当前是哪一页」的判断。**不拿整屏内容当模板**——公告、活动皮肤、
关卡列表内容天天变，整屏模板迟早过期（公告只认顶部「游戏公告」标题+×）。

已知边界（`test_pages.py` 锁了 26 张真实夹具）：
- 战后「关卡列表」夹具（`return-home/04_quest_list.png`）其实就是每日任务列表
  （标题「每日任务」，带底部主菜单条），归 daily 是对的；
- 战后好友申请弹窗归 battle_result（2026-12-19 把 battle_result 排到
  support_select 之前：两页会同时命中，弹窗里也有「从者」标签）；
- 迦勒底之门 ≠ 每日任务列表（2026-12-19 实机探针）：两页左上角是同一个
  「关闭」按钮，所以 whitelist.json 里 daily 的锚点只用难度行「中级」，
  不再用 chaldea_gate/daily_close_zh.png（否则 gate 页一帧同中两页，
  按分数 daily 可能抢赢）。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable

from agent.vision.matcher import TemplateLibrary

#: 同一页在不同来源里的别名 → 规范名（templates.json 的 host 与 whitelist.json
#: 的 page 是两套命名，历史遗留，这里合并成一套）。
PAGE_ALIASES: dict[str, str] = {
    "home_alt": "home",
    "daily_quest_list": "daily",
    "chaldea_gate": "quest_gate",
    "quest_gate_scrolled": "quest_gate",
    "login_announcement": "announcement",
}

#: 页面判定优先级（数值越小越优先）。
#: 顺序原则：**盖在其它页面上的弹窗最先**（它们和底下的页面会同时命中，
#: 例如终端居中弹窗 + 主界面 main_ui 0.993），然后才是主界面、导航页、战斗。
PAGE_PRIORITY: dict[str, int] = {
    # 盖在终端上的弹窗（体力合成弹窗 / 居中弹窗 / 公告 / 网页活动）
    "stamina_done": 10,
    "stamina_exchange": 11,
    "stamina_recover": 12,
    "center_popup": 20,
    "announcement": 30,
    "web_popup": 31,
    "dialog": 35,  # 断网重连（模板未标定，不会命中）
    # 登录流程
    "login_splash": 40,
    "login_title": 41,
    # 终端主界面
    "home": 50,
    # 导航页 / 编队 / 助战 / 日常子页面
    "quest_gate": 60,
    "daily": 60,
    "main_story_map": 60,
    "support_select": 65,
    "formation_edit": 65,
    "formation": 65,
    # 日常小页面（友情池/礼物盒/种树/召唤）
    "summon": 70,
    "friend_pool": 70,
    "gift_box": 70,
    "apple_tree": 70,
    # 战斗
    "battle_skill": 80,
    "battle_card": 80,
    # 结算链（结果标题 / 续关确认 / 好友申请 / 战利品）：
    # ⚠ 排在 support_select 之前（数值更小）：战后「是否向提供支援的玩家发送好友申请？」
    # 弹窗里同样有「从者」标签（support/label_servant.png 0.998），与
    # battle/friend_request_zh.png（1.000）同时命中——那是结算弹窗，不是助战选择页。
    # 实测真正的助战选择页不会命中 battle_result 的模板（见 test_pages）。
    "battle_result": 55,
    "battle_loot": 56,
}

#: 没登记的页面排在最后
DEFAULT_PAGE_PRIORITY = 90

#: 个别模板在「页面判定」里要比模板清单的阈值更严：
#: `login/请点击游戏界面.png` 在结算页（胜利标题 / 获得经验）也有 0.92~0.93 的
#: 第二次命中（清单 measured.second_hit 已记录），而真正的蓝色从者信息页 0.99+。
#: 页面判定用 0.95 把两者隔开，结算页由 `battle/scene_result.png`（1.000）认作
#: battle_result。
PAGE_THRESHOLD_OVERRIDES: dict[str, float] = {
    "login/请点击游戏界面.png": 0.95,
}


def canonical_page(name: str) -> str:
    """把 host / whitelist 里的页面名规范化（别名合并）。"""
    key = str(name or "").strip()
    return PAGE_ALIASES.get(key, key)


@dataclass(frozen=True)
class PageHit:
    """一次页面命中的证据。"""

    page: str
    template: str
    score: float
    box: tuple[int, int, int, int]
    threshold: float
    priority: int = DEFAULT_PAGE_PRIORITY

    def describe(self) -> str:
        return f"{self.page} ← {self.template} {self.score:.3f}"


@dataclass(frozen=True)
class PageResult:
    """一帧的页面判定结果。`page=None` 表示认不出（不是任何已知页面）。"""

    page: str | None = None
    hit: PageHit | None = None
    hits: tuple[PageHit, ...] = ()
    kind: str = "unknown"  # "page" | "unknown"

    def in_pages(self, expected: Iterable[str]) -> bool:
        """当前页面是否属于 expected（规范名集合；别名也会被规范化）。"""
        if self.page is None:
            return False
        wanted = {canonical_page(p) for p in expected}
        return self.page in wanted

    def describe(self) -> str:
        if self.page is None or self.hit is None:
            return "未识别页面"
        return f"当前页面={self.page}（{self.hit.template} {self.hit.score:.3f}）"


class PageRecognizer:
    """统一页面识别库：`recognize(frame) -> PageResult`。"""

    def __init__(
        self,
        library: TemplateLibrary,
        *,
        whitelist_path: Any | None = None,
    ) -> None:
        from agent.safety.guard import build_whitelist  # noqa: PLC0415

        self._library = library
        raw = build_whitelist(library, whitelist_path=whitelist_path)

        merged: dict[str, list[str]] = {}
        for page, templates in raw.items():
            canon = canonical_page(page)
            bucket = merged.setdefault(canon, [])
            for tpl in templates:
                if tpl not in bucket:
                    bucket.append(tpl)
        self._pages: dict[str, tuple[str, ...]] = {
            page: tuple(tpls) for page, tpls in merged.items() if tpls
        }

        #: 预排序的 (优先级, 页面, 模板, 阈值)。未标定（threshold<=0）的模板不参与
        #: 页面判定——它们永远不该「命中」。阈值用模板自己标定的值（phase_indicator
        #: 有 0.7/0.8 的），不走 guard 白名单那套 0.9 下限；个别模板用 override 收紧。
        entries: list[tuple[int, str, str, float]] = []
        for page, templates in self._pages.items():
            prio = PAGE_PRIORITY.get(page, DEFAULT_PAGE_PRIORITY)
            for tpl in templates:
                if tpl not in library or not library.decidable(tpl):
                    continue
                threshold = PAGE_THRESHOLD_OVERRIDES.get(
                    tpl, float(library.spec(tpl).threshold)
                )
                entries.append((prio, page, tpl, threshold))
        entries.sort(key=lambda item: (item[0], item[1], item[2]))
        self._entries = tuple(entries)

    # ---- 查询 ----

    def pages(self) -> tuple[str, ...]:
        """规范页面名（已合并别名）。"""
        return tuple(sorted(self._pages))

    def templates_of(self, page: str) -> tuple[str, ...]:
        return self._pages.get(canonical_page(page), ())

    def __len__(self) -> int:
        return len(self._entries)

    # ---- 识别 ----

    def recognize(self, frame: Any) -> PageResult:
        """一帧 → 页面判定。多页命中按 (优先级, 分数) 取第一。"""
        hits: list[PageHit] = []
        for prio, page, tpl, threshold in self._entries:
            try:
                hit = self._library.match(frame, tpl)
            except Exception:  # noqa: BLE001 - 单模板异常不能拖垮整次判定
                continue
            score = float(hit.score)
            if score >= threshold:
                hits.append(
                    PageHit(
                        page=page,
                        template=tpl,
                        score=score,
                        box=tuple(hit.box),
                        threshold=threshold,
                        priority=prio,
                    )
                )
        if not hits:
            return PageResult(page=None, hit=None, hits=(), kind="unknown")
        hits.sort(key=lambda h: (h.priority, -h.score, h.template))
        top = hits[0]
        return PageResult(page=top.page, hit=top, hits=tuple(hits), kind="page")

    def page_of(self, frame: Any) -> str | None:
        """便捷方法：只要页面名（认不出返回 None）。"""
        return self.recognize(frame).page


__all__ = [
    "DEFAULT_PAGE_PRIORITY",
    "PAGE_ALIASES",
    "PAGE_PRIORITY",
    "PAGE_THRESHOLD_OVERRIDES",
    "PageHit",
    "PageRecognizer",
    "PageResult",
    "canonical_page",
]