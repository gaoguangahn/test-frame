---
name: display
description: 测试亮度、显示模式、环境光和显示配置。
base_class: DisplayCase
aux_device: 'self.devices["角色名"]'
bindings:
  DeviceCase: self
  DisplayCase: self
  DisplayConfig: self.display_config
---

# 显示模型用例

亮度、显示模式、环境光和显示参数测试使用 [DisplayCase](base_case.py)。上级 conftest.py 加载 exfw.pytest_framework.plugin。测试床按 main 或唯一设备选取。

## 编写用例

- 页面操作和系统亮度按 `search_api` / `get_api` 查方法。验证滑轨交互时操作真实控件。系统档位、滑轨比例、算法日志和实测亮度分别判断。
- 按需用 [AW](../../aw/README.md#页面等待与遮挡) 的 `PageWaiter(device)` 或 `PopupHandler(device)`，按设备分别创建。`get_api` 返回导入和构造示例，辅助机查询加 `role="aux"`。
- 显示配置文件操作通过 `search_api` / `get_api` 查询 `DisplayConfig`。环境模拟见[使用示例](environment.md)。验证算法生效时以目标日志或实测为准。

只为找控件时保持亮度原值。fixture 收尾会关闭配置管理器并恢复备份文件。其他设备设置由用例按需恢复。不要套用动态模型的 Trace、桌面断言或运行期 AI 入口。

## 组织用例

有 Feature 编号时，按 Feature_Number 组织文件和测试类，文件开头写 Feature_Name。每个 TestCase_Number 对应一个测试方法，文档字符串写 TestCase_Name。

准备和恢复使用普通函数级 fixture，由测试方法显式请求。类内的 `case_setup(self, request)` 直接用 `self.device`。多文件共享时放在最近的 `conftest.py`，通过 `request.instance` 访问当前用例，无需依赖框架私有 fixture。需要逐条传入准备参数时使用 `indirect=True`。

参考[亮度示例](examples/brightness.py)，在 fixture 的 `ExitStack` 内登记恢复并 `yield`，让恢复发生在 call 报告之后。修改前读取原值，先登记自动亮度、再登记档位，执行时先恢复档位再恢复自动亮度。不要在测试方法里重复恢复。检查默认状态时保留原始现场。单文件复用的辅助逻辑可留在文件内。

枚举设置项或临时修改配置时，按需查[示例](examples.md)。已有设备日志可用 [parse_display_line](analyse/logs.py) 逐行解析。

## 交付自查

- 只读场景不点选项或开关。要求枚举时检查是否会因按预期值过滤而漏项。
- 写入设置时核对档位、滑轨比例和日志单位。要求恢复时确认异常路径也会恢复本次原值。
