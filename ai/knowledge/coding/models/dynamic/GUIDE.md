# 性能动态模型用例指南

用例继承 `DynamicCase`，测试床需要 `main` 设备。测试套加载 `exfw.pytest_framework.plugin`，动态模型子目录加载 `exfw.models.dynamic.dynamic_pytest.plugin`。安装和配置见[动态模型使用指南](../../../../../src/exfw/models/dynamic/README.md)。


## 探索前需要确认的信息

- 按桌面图标启动时，确认实际图标文字或描述。
- 对保留在业务路径中的点击，确认目标属性、操作前后的 Activity 和实际落点。若首次返回的 Activity 未稳定，继续确认最终落点。
- 记录偶发遮挡的识别特征和关闭动作。需要验证返回桌面时，确认目标设备可用于断言的 Launcher Activity。

## 编写用例

| 读取条件 | 规范 |
| --- | --- |
| 编写或修改动态模型用例时必读 | [Trace 与动作等待](trace.md) |
| 涉及模型场景手势、页面验证或偶发遮挡 | [模型方法与 watcher](methods.md) |
| 需要参考脚本结构 | [启动与偶发登录](examples/reader_shelf.py) · [循环滑动](examples/scroll_loop.py) |


- 按要求组织业务步骤、循环、断言及收尾。文件、类和方法名体现应用与场景。在有意义的动作前单独调用 `self.step()`，用短句说明业务目的。相邻业务阶段之间留空行。
- 普通应用内滑动使用 `self.device.swipe`。桌面和负一屏使用对应的场景方法。按桌面图标启动时用 `self.device.start_app(app_name=...)`。测试要求按包启动或测图标点击本身时，保留指定方式。手势 `home(method="swipe")` 计入退出统计，普通按键 Home 不计入。
- 在用户要求的时机写断言。验证开关时可查找控件并先确认对象存在，再读取 `obj.info["checked"]`。只能观察 UI 特征时，选足以区分状态的特征。遇到偶发遮挡时按 watcher 规则处理，保留需要验证的业务弹窗。

## 交付自查

检查运行路径、断言时机和清理。按[Trace 规则](trace.md)从最终脚本逐个核对设备动作，包含采集块外的点击。对照探索前后 Activity 和实际落点，补齐漏采，再核对等待、编号与终态。即使 UI 回放通过也要检查采集范围。用例要求的最终页面优先于默认的桌面终态。
