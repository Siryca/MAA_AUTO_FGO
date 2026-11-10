# CI 说明

`install.yml.disabled` 来自 MaaPracticeBoilerplate 模板，用于编译 C++ 模板工程并发布产物，
与本项目（Python + MaaFW Agent）不匹配，**已停用**。

推送后它会因缺少 CMakeLists / 模板目录结构而直接失败，故重命名为 `.disabled`。

需要 CI 时，建议另写两条流水线：

1. **静态检查 + 单测**：`python -m unittest discover -s tests`（178 例）
   + `python tools/validate_pipeline.py --strict`
2. **发布**：`python tools/build_exe.py` 产出 Agent/exe（见 `docs/06`）

许可证已确定：**AGPL-3.0**（见 `LICENSE` 与 `THIRD_PARTY.md`）。
模板自带的 MIT LICENSE 未被采纳，原因见 `THIRD_PARTY.md` 第一节。
