# 第三方来源与许可

本仓库整体以 **AGPL-3.0** 发布（见 `LICENSE`）。选择它的原因很实际：仓库内含有
AGPL-3.0 的衍生识别素材，而 AGPL 要求组合作品整体以 AGPL 发布。

> 本文件记录**事实来源**，供使用者与后续维护者核查；不是法律意见。

## 一、代码

| 范围 | 来源 | 许可 |
|---|---|---|
| `agent/`、`tools/`、`tests/`、`app/` | 本项目原创 | AGPL-3.0 |
| 运行时依赖 MaaFramework | https://github.com/MaaXYZ/MaaFramework | LGPL-3.0（通过 Python 包 `MaaFw` 引入，仓库内不捆绑其二进制） |
| 命名与目录分类方法论 | MaaFgo（https://github.com/xlxyvergil/MaaFgo） | 仅参考分类与命名，**未复制其代码或图片**（见 `assets/resource/base/image/README.md` 的约定） |

## 二、识别素材

| 路径 | 来源 | 许可 / 处理 |
|---|---|---|
| `assets/resource/base/image/battle/card_state/` | hgjazhgj/FGO-py @ `7b0cb32`，`FGO-py/fgoImage` | **AGPL-3.0**，Copyright (C) 2019-2026 hgjazhgj；本项目仅做透明像素转绿幕掩码的修改（见该目录 `SOURCE.txt`） |
| `assets/resource/base/image/CommandCards/_composition/`、`assets/resource/cn/image/CommandCards/_composition/` | FGO 客户端 `Battle/Common CommandAtlas` 图集合成 | 游戏素材，版权属原权利方；**实验性、未启用**；不随仓库分发游戏包体、解密工具、字体或 Unity 运行时 |
| `assets/resource/base/image/{ServantStatus,servant_face,NarrowFigures,EquipFaces,map,digits,lizhuang,CitLostbelt,errorcode}` | 游戏内素材 / 本项目自截图裁剪 | 版权属原权利方，仅用于本地图像识别 |
| `assets/resource/base/image/{home,login,daily,battle,chaldea_gate}/` 等模板 | 本项目从自己的模拟器截图裁剪 | 同上 |

## 三、游戏素材声明

《Fate/Grand Order》的游戏画面、角色立绘、卡面、图标等素材版权归
TYPE-MOON / FGO PROJECT 及其关联方所有。本仓库：

- **不包含**游戏本体、资源包体、解密/解包工具、字体文件；
- 所含图像仅用于本地图像识别（自动化操作），不作再分发或商业用途；
- 素材的版权归属不因本仓库的 AGPL 声明而改变。

## 四、免责

本项目为个人技术研究与自动化实践，与 TYPE-MOON / FGO PROJECT、
MaaFramework、MaaFgo、FGO-py 均无隶属关系。使用自动化工具可能违反游戏的
用户协议，风险由使用者自行承担；作者不对账号处罚、数据损失等后果负责。

## 五、如果你要改用以 MIT/Apache 等宽松许可

需要先完成「净化」：

1. 删除或重制 `assets/resource/base/image/battle/card_state/`（AGPL-3.0 衍生）；
2. 删除或重制 `CommandCards/` 两个 `_composition` 目录（游戏图集合成）；
3. 确认没有其他 AGPL 来源后，替换 `LICENSE` 并同步 `interface.json` 的 `license` 字段。

在此之前直接改成 MIT 是不合规的。

## PP-OCR 模型（`assets/resource/base/model/ocr/`）

| 文件 | 大小 | 来源 |
| --- | --- | --- |
| `det.onnx` | 4.7 MB | 百度 PaddleOCR PP-OCR 检测模型 |
| `rec.onnx` | 16.5 MB | 百度 PaddleOCR PP-OCR 识别模型 |
| `keys.txt` | 74 KB | PP-OCR 字典 |

**许可**：PaddleOCR 以 Apache-2.0 发布，模型可随应用分发。
本项目的这三份文件取自 `MaaFGO/resource/model/ocr/`（其内容即 PP-OCR 原模型）。

**为什么必须随仓库分发**：项目继承的 `assets/resource/base/model/.gitignore` 里写着 `ocr`，
导致模型目录一直为空，所有 OCR 调用返回空串（助战名字、战斗 HUD 全部读不出）。
详见 `docs/adr/ADR-018`。
