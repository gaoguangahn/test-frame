# 根据运行结果诊断失败

拿到失败产物后或准备修复脚本前查阅。产物目录、采集时机和设备交接见[执行指南](execution.md)。

## 只提取目标节点

从指定会话目录定位 `session_result.json`，使用本 Skill 的[只读筛选脚本](../scripts/case_result.py)。命令中的 `<Skill目录>` 替换为当前宿主的 `generate-case` 目录，保留 nodeid 的路径和参数化编号。

```powershell
python -X utf8 "<Skill目录>/scripts/case_result.py" "<会话目录>/session_result.json" --nodeid "tests/example.py::TestExample::test_case[param]" --round 2
```

没有轮次或未知轮次时省略 `--round`。出现多个候选时根据请求和运行证据确定轮次，不能默认取最后一条。只有收集错误、没有目标记录或报告未写完时查对应终端输出，别借用旧报告。脚本退出成功仅表示找到记录。动态用例用 `action_stats` 核对当前节点的动作，用会话的 `capture_enabled` 确认采集开关，`capture_errors` 记录当前用例的采集异常。缺失字段不能当作零次或已停采。按 `outcome`、`session_finished` 和 `session_exitstatus` 核对结果，清理错误为空不能单独证明清理成功。

- 核对测试床和完整 nodeid。动态结果按 `rounds[].cases[]` 读取，通用结果按 `cases[]` 读取，按需核对 `round` 和 `repeat`。从 `failure` 读 phase、type、message、file、line、code。若有多个异常，用同一节点的 `longrepr` 分节核对清理错误，先报告首个失败。
- 对照 `steps` 与同次 `execution.log` 的相关片段，最后一个业务步骤不一定是出错操作。需要现场时按[产物目录](execution.md#现场在哪里)定位对应角色。动态模型还可查 `extensions.dynamic_model.failure_scene` 的 package、activity、screenshot，截图路径相对本次产物根目录。
- 只基于失败当时的证据定位。先说明失败在哪一步，再区分已知原因和需要补查的假设。证据指向产品行为时保留原验证，不改预期来迁就结果。

## 从症状确定下一步

| 看到的现象 | 先核对 |
| --- | --- |
| 收集或 `setup` 失败 | 检查测试节点、fixture、配置和设备连接。先定位首个异常，区别后续清理错误。 |
| 控件找不到、定位重复或操作落点偏离 | 对照失败时的包名、Activity、控件树与脚本定位，按需读[控件定位与稳定性](locators.md)。 |
| 动作已执行但状态或落点异常 | 比对实际起点、脚本速度下的必要等待、探索中未出现的干扰和结束状态。有现场缺口时查[导航方法](navigation.md)。 |
| 参数、返回值或能力与脚本假设不符 | 用 `get_api` 带当前模型核对调用对象、参数名和单位。仍有疑问再查具体实现，区分用法问题与框架行为。 |

失败截图已经是桌面或其他页面时，先对照异常行、步骤时间和用例内的 `finally`、上下文管理器退出动作。它们可能在 pytest 生成 call 报告前改变现场。仅凭桌面截图无法判定目标页面没有打开。按需核对[清理时机](coding.md#保留失败现场)，需要复现时从明确的初始状态回放目标节点。
