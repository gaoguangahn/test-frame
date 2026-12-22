# 脚本编写知识

生成或调试用例时，先从现有基类、目录和 `conftest.py` 确认测试模型。新用例优先采用用户指定的模型。只出现「滑动」或「查看日志」不足以判定要采集性能 Trace。只有模型选择会改变交付内容且无法从需求确定时，才需要澄清。

| 当前用例 | 模型指南 | 基类 |
| --- | --- | --- |
| 普通设备操作、UI 或日志检查 | [通用模型](models/generic/GUIDE.md) | `GenericCase` |
| 启动、切换和滑动等性能采集 | [性能动态模型](models/dynamic/GUIDE.md) | `DynamicCase` |
| 亮度、环境光、显示日志和配置 | [显示模型](models/display/GUIDE.md) | `DisplayCase` |

探索前只看目标模型的「探索前需要确认的信息」。编写或修复时读取目标模型的编码规则，再按需跟进方法、Trace、watcher 和示例。

需要确认公共接口、pytest 插件、运行时资源清理或如何使用操作回执时，读[框架通用知识](framework/GUIDE.md)。参数与实际行为以当前源码为准。团队约定随适用的框架或模型指南维护。存在 `ai/knowledge/preferences.local.md` 时可读取其中的个人偏好，只用于用户未指定且团队允许选择的写法。
