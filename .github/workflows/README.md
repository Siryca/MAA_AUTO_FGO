# CI 说明

当前启用一条自动发布流水线：

## `publish-update.yml` — 数据管线与热更发布

触发：

- 每天 04:17 UTC（北京时间 12:17）定时运行；
- 手动 `workflow_dispatch`，可输入 stable 灰度比例（0~100）和发布说明。

流程：

1. 克隆 `chaldea-center/chaldea-data` 的 `dist/`；
2. `build_index.py --strict --allow-field-changes` 重建从者索引和 OCR 词表；
3. `build_atlas.py --strict` 重建六类图鉴；
4. `build_ce_face_index.py --skip-if-unchanged` 重建礼装卡面索引（未变则跳过）；
5. 跑 `test_update / test_atlas / test_servant_index`；
6. 生成 `publish/stable` 与 `publish/canary` 两套 manifest；
7. 推到 `update` 分支，客户端从 raw / jsDelivr 拉取；
8. 数据索引有变化时提交回 `main`。

## 发布通道

| 通道 | 路径 | 灰度 |
|---|---|---|
| stable | `update` 分支 `stable/manifest.json` | manifest 的 `rollout` 百分比 |
| canary | `update` 分支 `canary/manifest.json` | 100% |

stable 与 canary 各自持有完整文件副本，避免一个通道更新后把另一个通道的
旧 manifest 指到新文件上。

## 本地等价命令

```bash
python tools/build_index.py --chaldea .chaldea-data/dist --strict --allow-field-changes
python tools/build_atlas.py --chaldea .chaldea-data/dist --strict
python tools/build_ce_face_index.py --skip-if-unchanged
python tools/build_update_manifest.py --channel canary --out publish/canary --rollout 100
python tools/build_update_manifest.py --channel stable --out publish/stable --rollout 20
```

## 打包线

打 `v*` tag 时仍走 `python tools/build_exe.py`（PyInstaller onedir），见 docs/06。
打包不依赖 MaaFramework 的安装脚本：DLL 由 PyPI 的 `maa` 包提供，
`tools/build_exe.py` 负责收集 VC++ 运行库与静态资源。

## 许可证

**AGPL-3.0**（见 `LICENSE` 与 `THIRD_PARTY.md`）。模板自带的 MIT LICENSE 未被采纳，
原因见 `THIRD_PARTY.md` 第一节。
