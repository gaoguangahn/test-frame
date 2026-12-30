---
name: debug-case
description: 诊断已有 EXFW Android pytest 节点的失败，按授权回放、修复和复验。只分析现有产物时不连接手机。
---

# 调试已有 EXFW 用例

这是完整用例流程的调试入口。沿用原用例、用户指定的测试床和负载。仅打开当前需要的专题。调试默认执行一遍，跨轮复现追加 `--exfw-rounds N`，无需改 YAML。动态模型调试只跑业务流程，保留动作统计和失败现场。仅在用户要求性能测试时才按执行指南走正式采集流程。

自动注入的历史经验只作线索，先核对本次产物和当前 API。记忆不可用时继续诊断，不手动补查或提交。

- **只问失败原因**。从用户给出的运行目录、完整 nodeid 和轮次开始，按[失败诊断](../generate-case/references/diagnosis.md)筛选结果。只读现有产物，核对首个异常、业务步骤和清理错误。说明依据和缺口，不连接手机或改写脚本。
- **授权回放**。先看[执行指南](../generate-case/references/execution.md#授权后回放)，核对测试床、设备角色、起点、负载与采集状态。动态多机调试时确认主机动作使用 `self.device`，辅助机动作不计入主机统计。交给 pytest 前释放本次 MCP 连接。对照实际运行节点、轮次、退出码、断言和清理判定。需要补查现场且获准时只用 [exfw-device](../generate-case/references/exploration.md)。
- **授权修复**。先确认首个失败和原有编辑。沿用原模型、业务路径、负载和断言。从[编写与修改](../generate-case/SKILL.md#3-编写与修改)核对模型必读项，依次预检、收集，按[调试命令](../generate-case/references/execution.md#授权后回放)同条件复验。

按[交付要求](../generate-case/SKILL.md#交付)说明结论、证据和实际覆盖。
