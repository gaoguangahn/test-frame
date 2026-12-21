---
name: debug-case
description: 在 exfw 项目中分析 Android pytest 用例失败，按授权运行指定用例、检查现场、修复脚本并复跑。仅生成用例时使用 generate-case。
---

# 调试 exfw 用例

先确定用户要分析、试跑还是修复。只分析时读取已有结果，不改文件、不操作手机。用户要求生成并调试时先按 [generate-case](../generate-case/SKILL.md) 完成脚本，再进入本流程。始终保留用户的业务路径、操作限制和验证预期。

## 运行指定用例

1. 从用例、上级 conftest.py 和项目配置确认模型、测试床、设备和可能的副作用。读取 `src/exfw/models/<模型>/CASE_GUIDE.md`。设备不明确时先确认。核实动态模型的采集、上传配置，未经授权不触发上传或超出范围的操作。
2. 项目虚拟环境下用 `python -m pytest --collect-only -q <文件>` 取得完整 nodeid，包括参数化编号。已有精确节点可跳过。交接 pytest 前释放 MCP 连接。
3. 用 `python -m pytest -p exfw.debug.plugin "<完整 nodeid>" --testbed <名称>` 运行单个目标。按项目需要补 `--project-config`。不要直接启动批量 runner。每次使用终端打印的本次输出目录。

## 用证据定位

- 查本次 `session_result.json` 的轮次、nodeid、outcome、failure、longrepr、steps，再看 `execution.log` 和失败行。最后一个 step 不一定是出错动作。若配置、导入或收集失败，先看终端输出。
- 在 `artifacts.case_dir` 下查 `debug/scene.json`，多机按角色分目录。按需查询同目录的 hierarchy.xml、screenshot.png。先查目标文字、描述、资源 ID 和邻近控件。避免把完整树、截图或敏感文字贴入报告。详情见[调试说明](../../docs/ai/debug-case.md)。
- 需要继续试探时，先按[设备查询指南](../generate-case/references/exploration.md)连接同一台手机，比对前台包名、Activity 和页面特征。先利用保留的现场，别一上来重启应用。若页面已变化，明确区分两次观察。
- 例如上滑两次后没找到入口，先核对页面与实际控件。若在正确列表但目标不可见，按授权小幅滚动，比较首尾项目和目标位置，判断滑过头、距离不足还是定位有误。不要盲目增加滑动次数。现场不足时再复现必要路径。

## 修复和复跑

只修有证据的脚本问题，如等待、参数、定位或错误路径。环境问题、疑似产品缺陷和预期不明确时说明依据，不删除断言、不吞异常、不把实测值改成预期。框架改动需在用户任务范围内。

修改后按授权恢复用例所需初始状态，断开 MCP，重跑同一节点。若清理失败、会重复不可逆操作、缺少新证据或连续相同失败，停止重试并说明原因。核对退出码和最终结果，跳过、未收集或仅静态检查均不算通过。交付时说明原始失败、证据、实际改动、复跑结果与产物路径。
