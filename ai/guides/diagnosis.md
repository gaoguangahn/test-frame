# 根据运行结果诊断失败

拿到失败产物后或准备修复脚本前查阅。产物目录、采集时机和设备交接见[执行指南](execution.md)。

| 排查问题 | 现有入口 | 使用方式 |
|---|---|---|
| 哪次执行失败 | [插件入口](../../src/exfw/pytest_framework/plugin.py) 和 [会话结果](../../src/exfw/pytest_framework/result/models.py) | 在本次输出目录的 `session_result.json` 中按测试床、轮次和完整 nodeid 查找 `rounds[].cases[]`，保留参数化编号 |
| 失败在哪里 | [异常提取](../../src/exfw/pytest_framework/core/failure.py) 和 [阶段合并](../../src/exfw/pytest_framework/hooks/case_results.py) | 先读 `failure` 的 phase、type、message、file、line、code，再读 `longrepr` 的各阶段错误。首个失败优先，清理错误也要报告 |
| 失败前做了什么 | [框架日志和步骤](../../src/exfw/pytest_framework/README.md) | 结合 `steps` 与同次 `execution.log` 查看操作。最后一个业务步骤不一定是出错操作 |
| 失败时屏幕是什么 | [动态模型钩子](../../src/exfw/models/dynamic/dynamic_pytest/plugin.py) 和 [动态基类](../../src/exfw/models/dynamic/base_case.py) | call 失败时在 pytest 清理前采集。读取 `extensions.dynamic_model.failure_scene` 的 package、activity、screenshot。截图路径相对本次产物根目录，字段可能缺失 |

## 从症状确定下一步

| 看到的现象 | 先核对 |
| --- | --- |
| 收集或 `setup` 失败 | 检查测试节点、fixture、配置和设备连接。先定位首个异常，区别后续清理错误。 |
| 控件找不到、定位重复或操作落点偏离 | 对照失败时的包名、Activity、控件树与脚本定位，按需读[控件定位与稳定性](locators.md)。 |
| 动作已执行但状态或落点异常 | 比对实际起点、脚本速度下的必要等待、探索中未出现的干扰和结束状态。有现场缺口时查[对应场景](../knowledge/INDEX.md)或[导航方法](exploration/navigation.md)。 |
| 参数、返回值或能力与脚本假设不符 | 对照[模型指南与框架接口](../coding/INDEX.md)核对调用对象、参数名和单位。仍有疑问再查具体实现，区分用法问题与框架行为。 |

怀疑设备清理改变了现场时，先比较失败采集和当前观察。需要复现时从明确的初始状态回放目标节点。
