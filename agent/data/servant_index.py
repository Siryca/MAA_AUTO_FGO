"""从者索引：id → 职阶/稀有度，及候选集约束。

借鉴 MaaAssistantArknights 的「数据表反查」——识别层只负责读出
「职阶 + 星数」，其余全查表。本模块把 chaldea 游戏数据切出一个
极简索引：从者 id → (职阶英文名, 稀有度, collectionNo, 名字)。

数据来源：chaldea/userdata/game/servants.1~5.json（本地 chaldea 导出，
与 M4 数据管线规划同源）。这里只读「识别要用」的字段，不做全量切片。

classId → 职阶 映射是**实测校准**（从 servants 数据里按已知从者反推）：
    1=Saber  2=Archer  3=Lancer  4=Rider  5=Caster  6=Assassin
    7=Berserker  8=Shielder  9=Ruler  10=AlterEgo  11=Avenger
    23=MoonCancer  25=Foreigner  28=Pretender
    20/22/24/26/29/33/38/40 = Beast（兽阶多个人类恶共用）
其余（17/43/9001-4）是剧情专用或未实装，不进索引。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

# classId → 职阶英文名（与 battle/职阶 图标文件名 Class 对齐）
CLASS_ID_TO_NAME: dict[int, str] = {
    1: "Saber",
    2: "Archer",
    3: "Lancer",
    4: "Rider",
    5: "Caster",
    6: "Assassin",
    7: "Berserker",
    8: "Shielder",
    9: "Ruler",
    10: "AlterEgo",
    11: "Avenger",
    23: "MoonCancer",
    25: "Foreigner",
    28: "Pretender",
    # Beast：兽阶有多个 classId，统一归到 "Beast"
    20: "Beast",
    22: "Beast",
    24: "Beast",
    26: "Beast",
    29: "Beast",
    33: "Beast",
    38: "Beast",  # スペース・エレシュキガル（兽阶特殊形态）
    40: "Beast",  # U-オルガマリー
}


@dataclass(frozen=True)
class ServantEntry:
    """一个从者的索引条目。name_cn 放最后，保持位置参数向后兼容。"""

    servant_id: int
    collection_no: int
    name: str  # 日文原名（chaldea 原始数据）
    class_name: str  # 职阶英文名，见 CLASS_ID_TO_NAME
    rarity: int
    name_cn: str = ""  # 中文名（servant_names_cn.json，缺省时回退日文）

    @property
    def display_name(self) -> str:
        """显示名：优先中文名，回退日文原名。"""
        return self.name_cn or self.name


class ServantIndex:
    """从者 id → 职阶/稀有度 索引，以及候选集约束。"""

    def __init__(self, entries: dict[int, ServantEntry]) -> None:
        self._entries = entries

    def __len__(self) -> int:
        return len(self._entries)

    def get(self, servant_id: int) -> ServantEntry | None:
        return self._entries.get(servant_id)

    def classes(self) -> list[str]:
        return sorted({e.class_name for e in self._entries.values()})

    def all_entries(self) -> list[ServantEntry]:
        """全部从者条目（按 id 升序），供配置页面的从者列表/搜索用。"""
        return [self._entries[sid] for sid in sorted(self._entries)]

    def search(self, query: str, limit: int = 50) -> list[ServantEntry]:
        """按名字/职阶模糊搜索。空查询返回前 limit 个。"""
        q = query.strip().lower()
        if not q:
            return self.all_entries()[:limit]
        hits: list[ServantEntry] = []
        for e in self._entries.values():
            hay = f"{e.display_name} {e.name} {e.class_name} {e.servant_id}".lower()
            if q in hay:
                hits.append(e)
                if len(hits) >= limit:
                    break
        return hits

    def candidates(self, class_name: str, rarity: int | None = None) -> list[int]:
        """给定职阶（+可选稀有度），返回候选从者 id 列表。

        这就是 MAA「白名单约束」的 FGO 版本：识别层先读出职阶和星数，
        把候选从 472 缩到该职阶的几十个，立绘匹配只在子集内做。
        """
        ids = [
            sid
            for sid, e in self._entries.items()
            if e.class_name == class_name and (rarity is None or e.rarity == rarity)
        ]
        return sorted(ids)


def build_index(chaldea_dir: Path | str, name_cn_path: Path | str | None = None) -> ServantIndex:
    """从 chaldea 导出数据构建索引。servants.1~5.json 按 id 切分。

    name_cn_path 可选：servant_names_cn.json（id → 中文名），缺省时中文名为空。
    """
    import glob  # noqa: PLC0415

    root = Path(chaldea_dir)
    name_cn: dict[str, str] = {}
    if name_cn_path is not None and Path(name_cn_path).exists():
        name_cn = json.loads(Path(name_cn_path).read_text(encoding="utf-8"))

    entries: dict[int, ServantEntry] = {}
    for path in sorted(glob.glob(str(root / "servants.*.json"))):
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        for svt in data:
            class_id = int(svt.get("classId", 0))
            class_name = CLASS_ID_TO_NAME.get(class_id)
            if class_name is None:
                continue  # 剧情专用/未实装，不进识别索引
            sid = int(svt["id"])
            entries[sid] = ServantEntry(
                servant_id=sid,
                collection_no=int(svt.get("collectionNo", sid)),
                name=str(svt.get("name", "")),
                name_cn=name_cn.get(str(sid), ""),
                class_name=class_name,
                rarity=int(svt.get("rarity", 0)),
            )
    return ServantIndex(entries)
