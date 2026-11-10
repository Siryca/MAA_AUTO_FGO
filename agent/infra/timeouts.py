"""超时阶梯。全部超时只在这里定义，禁止散落在业务代码里。

见 docs/adr/ADR-002-资源根与超时阶梯.md
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Timeouts:
    """按场景分档，各级不互相覆盖。单位：秒。

    设计要点：取消墙钟看门狗。宝具连携可以合法超过 60s 无点击，
    所以"卡死"的判据是**心跳停止**，不是"没有动作"。
    """

    startup_unknown: float = 120.0
    """冷启动时的未知界面（游戏加载慢）。"""

    runtime_unknown: float = 25.0
    """运行中的未知界面。超过即软停。"""

    battle_animation: float = 180.0
    """战斗动画（宝具连携）。"""

    story: float = 90.0
    """剧情过场。"""

    action_ack: float = 3.0
    """单次点击等待反馈确认。"""

    heartbeat_gap: float = 30.0
    """心跳间隔超过此值判定卡死。Custom Action 必须每轮 ctx.heartbeat()。"""

    reconnect_total: float = 90.0
    """设备重连总超时。"""

    frame_max_age: float = 0.5
    """FrameSource 缓存帧的可用时长，超过视为 stale。"""

    frame_stale_seq: float = 3.0
    """seq 在此时长内未增长，判定截图卡死。"""


DEFAULT_TIMEOUTS = Timeouts()
