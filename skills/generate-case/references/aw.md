# 框架通用能力索引

源码根目录为 src/exfw/aw。先确认模型是否已有同等场景封装。按需查看相关方法，检查关键字参数、返回值、超时和异常。AW 中存在某能力不代表 self 已注入对应对象。

选择方法时分开处理用户数据和设备信息。输入内容取自用户，输入框定位和焦点从界面确认。滑动次数取自用例，指定控件的滑动范围从实际界面获取。直接修改系统设置前确认用户允许且未指定 UI 路径。

| 需求 | 源码入口 | 注意事项 |
| --- | --- | --- |
| 设备操作、导航、应用、系统状态 | device/android/driver.py 的 AdbDriver | 常用 self.device.click、find_element、slide、start_pkg。替换聚焦框用 replace_focused_text，指定输入框时用 set_text(text, obj=...)。stop_app 要求包名。 |
| 滑动及坐标 | device/android/capabilities/gestures.py，device/types.py | Direction 表示手指移动方向。连续滑动传 times，interval 为秒。 |
| UI、模板等待 | verify/common_verify.py 的 CommonWaiter | 可按需构造 CommonWaiter(self.device)，等待返回布尔值，需要验证时写 assert。 |
| 遮挡识别 | popup/，cv/ | 识别与处理是不同动作，先查看模型策略。 |
| 日志 | logcat/ 的 CmdRunner、ContinuousCollector | 检查模型是否已经采集。只读取本次触发后的数据，区分采集失败和未匹配，不随意清空系统日志。 |
| 采集、键盘 | trace/，keyboard/ | 先检查模型插件、资源和注入对象。 |
| 运行期 AI | ai/ | 仅用户明确需要在脚本运行中使用 AI 时考虑。与开发时的 MCP 探索相互独立。 |
