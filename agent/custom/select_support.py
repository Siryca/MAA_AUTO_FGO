"""Custom Action：选助战（助战选择页触发）。

在「助战选择」页按候选链挑一条助战，**点它的从者名**完成选择。

**确认方式是点从者名**（用户实测确认）：点一下即把该助战填入编队页的助战位，
并自动返回队伍确认页。右侧那个「助战确认人」按钮是**查看该好友各职阶助战位
都放了哪些从者**的信息按钮，**不是确认键**——点它会弹出一个列表，反而选不中。

**助战位不是固定的第 N 格**（用户指出）：编队页 1~6 格都可以是助战位，
判据是**从者职阶图标右侧有「助战」二字标记**的那一格。所以本动作不假设格位，
只负责「选到哪一条」，填到哪个助战位由游戏自己决定。

**落点校验**（ADR-017 补强）：点完从者名之后**不能只判「离开助战页」**——
落到别的页面上也算「离开了助战页」。必须三重确认：

1. 不在助战页（`助战选择界面标记` 不命中）；
2. **在编队页**（右下角「开始任务」按钮命中，实测 0.9995 / 噪声底 0.6118）；
3. **助战位还在**（`support/btn_add_support.png` 命中，实测 1.000 / 噪声 0.353），
   并把它认成第几格记进日志。

另外做一次**职阶交叉核对**：助战位的职阶徽章应该等于所选从者的职阶
（从 `ServantIndex` 查表，100% 准确）。只在识别置信度够高（≥0.95）时才判，
置信度低只记日志不判失败——宁可放过，不可误杀。

pipeline 用法：
    "action": {
      "type": "Custom",
      "param": {
        "custom_action": "select_support",
        "custom_action_param": "{\\"candidates\\": [{\\"servant\\": \\"梅林\\"}]}"
      }
    }

候选链按顺序逐级放宽（用户要求：只能用客将从者时用客将从者，不能卡住）：
    L1 从者 + 宝具 → L2 只要从者 → L3 职阶 → L4 客将从者 → L5 任意一条
"""

from __future__ import annotations

from maa.context import Context
from maa.custom_action import CustomAction

from agent.custom import context
from agent.infra.logging import get_logger

log = get_logger("select_support")

_DEFAULT_MAX_TURNS = 12

#: 助战列表向下滚一屏（手指上移）。x 取列表中部、y 从下往上，
#: 起点避开发呆/按钮区，避免被当成点击。
_SUPPORT_SWIPE = (640, 600, 640, 350)
#: 最多滚几屏。助战列表一屏约 2 条，10 屏≈20 条，够覆盖 30 个好友。
_MAX_SCROLLS = 12
_SCROLL_WAIT_S = 1.1

#: 职阶徽章的置信门槛：低于它就不拿徽章的职阶去否定「选对了」。
#:
#: 实测 `04_formation.png` 第 3 格的徽章只有 0.886（读成 Berserker，实际不是），
#: 而 `05_guest_filled.png` 是 0.998（Caster=梅林，正确）。
#: 低置信时**只记日志不判失败**——把「读不准」当成「选错了」是更糟的错。
_CLASS_CONFIDENCE = 0.95


def _is_strict_candidate(cand) -> bool:
    """这条候选带不带具体条件（player / 从者 / 宝具 / 职阶 / 等级）。

    **为什么要分严格与兜底**：候选链末尾通常挂着「客将」「任意一条」这类兜底，
    它们在任何一屏都能命中。如果直接在首屏用完整候选链匹配，兜底会立刻抢中
    （实机踩到：目标在第 2 屏，结果第一屏就选了客将）。
    所以先只拿严格条件**滚完整列**去找，穷尽了才启用兜底。
    """
    return bool(
        cand.player
        or cand.servant
        or cand.treasure
        or cand.servant_ids
        or cand.treasure_ids
        or cand.class_name
        or cand.min_level is not None
    )


def _same_frame(a, b) -> bool:
    """两帧是否几乎一样——用来判断助战列表有没有滚到底。

    阈值与流程层的滚动判据保持一致（静止时帧差 <0.5，滚一屏是几十）。
    """
    from agent.flow.enter_quest import _SAME_FRAME_DIFF, _mean_abs_diff  # noqa: PLC0415

    return _mean_abs_diff(a, b) < _SAME_FRAME_DIFF


def _class_mismatch(entry, slot) -> bool:
    """助战位的职阶与所选从者的职阶是否**明确**不符。

    两边都得有值、且徽章识别置信度够高，才算「不符」。
    """
    if not entry.class_name or not slot.class_name:
        return False
    if slot.class_score < _CLASS_CONFIDENCE:
        return False
    return slot.class_name != entry.class_name


class SelectSupportAction(CustomAction):
    def run(self, context_: Context, argv: CustomAction.RunArg):
        import time  # noqa: PLC0415

        try:
            screencap, click = context.controller_adapters(context_)
            library = context.get_templates()
            index = context.get_index()

            from agent.flow.support_select import (  # noqa: PLC0415
                SupportCandidate,
                load_servant_vocabulary,
                load_treasure_vocabulary,
                pick_support,
                read_entries,
                servant_name_point,
            )
            from agent.vision.ocr import MaaFWOcr  # noqa: PLC0415
            from agent.vision.support_slot import (  # noqa: PLC0415
                find_support_slot,
                is_formation_page,
            )

            candidates = _parse_candidates(argv.custom_action_param)
            if not candidates:
                log.warning("未提供候选条件，退回「任意一条」")
                candidates = [SupportCandidate()]

            ocr = MaaFWOcr(context_)
            servant_vocab = load_servant_vocabulary()
            treasure_vocab = load_treasure_vocabulary()

            swipe = context.swipe_adapter(context_)
            # **只为首要条件滚动**，其余条件都算兜底。
            #
            # 为什么不做「每级都滚一遍」：3 级候选 × 10 屏 × 每次 1.5s 要几十秒，
            # 而且用户配的候选链本来就是「主目标 → 退化目标」。
            # 但也不能像最早那样「首屏用完整链匹配」——实测会直接选中首屏的
            # 「任意好友的摩根」，把用户点名的「伊兰迪斯的摩根」跳过。
            #
            # 所以：先拿第一级条件滚完整列找；找不到才用剩下的在当前屏兜底。
            strict = [c for c in candidates if _is_strict_candidate(c)]
            loose = [c for c in candidates if not _is_strict_candidate(c)]
            primary = strict[0] if strict else None
            fallback = strict[1:] + loose
            scrolled = 0
            exhausted = primary is None
            # 「滚到底」的主要判据：**本屏条目是否都见过**。
            # 不用帧差——实测在 custom action 里滚动后的帧差判据会误报
            # （第 2 屏就判到底，实际还有 10 屏），而条目重复是确定性的。
            seen_keys: set[tuple[str, str, str]] = set()

            for turn in range(_DEFAULT_MAX_TURNS):
                frame = screencap()
                if frame is None:
                    log.warning("截图失败")
                    return False
                entries = read_entries(
                    frame, ocr, library,
                    servant_vocab=servant_vocab,
                    treasure_vocab=treasure_vocab,
                    servant_index=index,
                )
                if not entries:
                    log.info("助战列表为空或未识别到条目，重试 %d/%d", turn + 1, _DEFAULT_MAX_TURNS)
                    time.sleep(1.2)
                    continue

                keys = {(e.player_name, e.servant_name, e.treasure_name) for e in entries}
                repeated = bool(keys) and keys <= seen_keys
                seen_keys |= keys

                picked = pick_support(entries, [primary]) if not exhausted else None
                if picked is None and not exhausted:
                    # 主目标可能在下几屏（实测「伊兰迪斯的摩根」在第 2 屏）。
                    log.info(
                        "第 %d 屏没有「%s」（读到 %d 条：%s），下滚",
                        scrolled + 1,
                        primary.describe(),
                        len(entries),
                        "；".join(e.describe() for e in entries),
                    )
                    if repeated:
                        log.info("助战列表已滚到底（%d 屏，条目开始重复），转用兜底候选", scrolled)
                        exhausted = True
                        continue
                    if scrolled >= _MAX_SCROLLS:
                        log.warning("已滚动 %d 屏仍未找到，转用兜底候选", scrolled)
                        exhausted = True
                        continue
                    before = frame
                    swipe(*_SUPPORT_SWIPE, 400)
                    time.sleep(_SCROLL_WAIT_S)
                    after_scroll = screencap()
                    scrolled += 1
                    # 帧差只作为兜底：条目读不出来时（keys 为空）才用它
                    if not keys and after_scroll is not None and _same_frame(before, after_scroll):
                        log.info("助战列表已滚到底（%d 屏，画面不再变化），转用兜底候选", scrolled)
                        exhausted = True
                    continue

                if picked is None:
                    picked = pick_support(entries, fallback) if fallback else None
                if picked is None:
                    log.warning(
                        "整列都没有满足候选的助战（最后一屏 %d 条：%s）",
                        len(entries),
                        "；".join(e.describe() for e in entries),
                    )
                    return False

                entry, cand = picked
                point = servant_name_point(frame, entry)
                if point is None:
                    log.info("定位不到「从者名」，重试")
                    time.sleep(1.0)
                    continue

                log.info("选定助战：%s（命中条件 %s）→ 点 %s", entry.describe(), cand.describe(), point)
                click(*point)
                time.sleep(1.8)
                # 点从者名即返回队伍确认页。⚠ 光判「离开助战页」不够——
                # 落到别的页面也算「离开了助战页」。必须三重确认（ADR-017）。
                after = screencap()
                if after is None:
                    return True
                still_support = library.match(after, "助战选择界面标记.png", roi=(980, 0, 320, 75))
                if still_support.matched:
                    log.info("仍在助战页，重试 %d/%d", turn + 1, _DEFAULT_MAX_TURNS)
                    time.sleep(1.2)
                    continue
                if not is_formation_page(after, library):
                    log.warning("点完既不在助战页、也不在编队页，放弃（不盲点）")
                    return False
                slot = find_support_slot(after, library)
                if slot is None:
                    log.warning("已回编队页，但认不出助战位标记，放弃（不盲点）")
                    return False
                log.info("助战已填入：%s", slot.describe())
                if _class_mismatch(entry, slot):
                    log.warning(
                        "助战位职阶=%s 与所选从者职阶=%s 不符，重试 %d/%d",
                        slot.class_name, entry.class_name, turn + 1, _DEFAULT_MAX_TURNS,
                    )
                    time.sleep(1.0)
                    continue
                log.info("助战选择完成，已回到队伍确认页")
                return True

            log.warning("助战选择超过 %d 次未成功", _DEFAULT_MAX_TURNS)
            return False
        except Exception:  # noqa: BLE001
            log.exception("助战选择失败")
            return False


def _parse_candidates(param: str) -> list[SupportCandidate]:
    """解析 custom_action_param 里的候选链。

    格式（JSON）：
        {"candidates": [
            {"player": "伊兰迪斯", "servant": "摩根", "source": "friend"},
            {"servant": "梅林", "treasure": "永世隔绝的理想乡"},
            {"class_name": "Caster"},
            {"source": "guest"}
        ]}

    `player` 是**好友（玩家）名**，子串匹配、忽略装饰符号。
    列表里有两只同名从者时（不同好友各挂一只），靠它区分。
    """
    from agent.custom.params import parse_param  # noqa: PLC0415
    from agent.flow.support_select import SupportCandidate  # noqa: PLC0415

    data = parse_param(param)
    if not data:
        return []
    raw = data.get("candidates")
    if not isinstance(raw, list):
        return []

    out: list[SupportCandidate] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        out.append(
            SupportCandidate(
                servant=str(item.get("servant", "") or ""),
                treasure=str(item.get("treasure", "") or ""),
                servant_ids=tuple(str(x) for x in (item.get("servant_ids") or ())),
                treasure_ids=tuple(str(x) for x in (item.get("treasure_ids") or ())),
                class_name=item.get("class_name") or None,
                min_level=item.get("min_level"),
                player=str(item.get("player", "") or ""),
                source=str(item.get("source", "any") or "any"),
                label=str(item.get("label", "") or ""),
            )
        )
    return out
