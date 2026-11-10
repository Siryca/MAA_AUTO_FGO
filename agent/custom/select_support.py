"""Custom Action：选助战（助战选择页触发）。

在「助战选择」页按候选链挑一条助战，**点它的从者名**完成选择。

**确认方式是点从者名**（用户实测确认）：点一下即把该助战填入编队页的助战位，
并自动返回队伍确认页。右侧那个「助战确认人」按钮是**查看该好友各职阶助战位
都放了哪些从者**的信息按钮，**不是确认键**——点它会弹出一个列表，反而选不中。

**助战位不是固定的第 N 格**（用户指出）：编队页 1~6 格都可以是助战位，
判据是**从者职阶图标右侧有「助战」二字标记**的那一格。所以本动作不假设格位，
只负责「选到哪一条」，填到哪个助战位由游戏自己决定。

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

import json

from maa.context import Context
from maa.custom_action import CustomAction

from agent.custom import context
from agent.infra.logging import get_logger

log = get_logger("select_support")

_DEFAULT_MAX_TURNS = 12


class SelectSupportAction(CustomAction):
    def run(self, context_: Context, argv: CustomAction.RunArg):
        import time  # noqa: PLC0415

        try:
            screencap, click = context.controller_adapters(context_)
            library = context.get_library()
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

            candidates = _parse_candidates(argv.custom_action_param)
            if not candidates:
                log.warning("未提供候选条件，退回「任意一条」")
                candidates = [SupportCandidate()]

            ocr = MaaFWOcr(context_)
            servant_vocab = load_servant_vocabulary()
            treasure_vocab = load_treasure_vocabulary()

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

                picked = pick_support(entries, candidates)
                if picked is None:
                    log.info(
                        "没有条目满足候选（读到 %d 条：%s）",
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
                # 点从者名即返回队伍确认页；再确认一次「确实离开助战页」
                after = screencap()
                if after is None:
                    return True
                still_support = library.match(after, "助战选择界面标记.png", roi=(980, 0, 320, 75))
                if not still_support.matched:
                    log.info("助战选择完成，已回到队伍确认页")
                    return True
                log.info("仍在助战页，重试 %d/%d", turn + 1, _DEFAULT_MAX_TURNS)
                time.sleep(1.2)

            log.warning("助战选择超过 %d 次未成功", _DEFAULT_MAX_TURNS)
            return False
        except Exception:  # noqa: BLE001
            log.exception("助战选择失败")
            return False


def _parse_candidates(param: str) -> list[SupportCandidate]:
    """解析 custom_action_param 里的候选链。

    格式（JSON）：
        {"candidates": [
            {"servant": "梅林", "treasure": "永世隔绝的理想乡"},
            {"servant": "伊什塔尔"},
            {"class_name": "Caster"},
            {"source": "guest"}
        ]}
    """
    from agent.flow.support_select import SupportCandidate  # noqa: PLC0415

    if not param:
        return []
    try:
        data = json.loads(param)
    except (json.JSONDecodeError, TypeError):
        log.warning("候选参数不是合法 JSON：%r", param)
        return []
    raw = data.get("candidates") if isinstance(data, dict) else data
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
                source=str(item.get("source", "any") or "any"),
                label=str(item.get("label", "") or ""),
            )
        )
    return out
