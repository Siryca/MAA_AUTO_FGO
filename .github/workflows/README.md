# CI 说明

当前**没有任何启用的 workflow**。

## 已移除（2026-11-10）

- `install.yml`：来自 MaaPracticeBoilerplate 模板，用于下载各平台 MaaFramework 二进制、
  跑 `install.py` 组装产物并上传 artifact。它面向 C++ 模板工程，与本项目
  （Python + MaaFW Agent）不匹配，且依赖 `assets/interface.json`——本项目的 PI 配置在
  仓库根目录。保留只会让每次 push 产生失败记录。
- `install.py` / `configure.py` / `.gitmodules` / `assets/MaaCommonAssets` 空子模块链接：
  同属上述模板的组装脚本，无任何代码或测试引用，也不参与本项目打包。

## 待补（建议两条流水线）

**1. 检查线**（每次 push / PR）

```bash
python -m unittest discover -s tests        # 178 例
python tools/validate_pipeline.py --strict  # 0 error / 0 warning
```

**2. 发布线**（打 `v*` tag 时）

```bash
python tools/build_exe.py    # PyInstaller onedir，见 docs/06
```

打包不依赖 MaaFramework 的安装脚本：DLL 由 PyPI 的 `maa` 包提供，`tools/build_exe.py`
负责收集 VC++ 运行库与静态资源。

## 许可证

**AGPL-3.0**（见 `LICENSE` 与 `THIRD_PARTY.md`）。模板自带的 MIT LICENSE 未被采纳，
原因见 `THIRD_PARTY.md` 第一节。
