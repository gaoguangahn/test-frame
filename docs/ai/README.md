# 在 EXFW 工作区生成和调试用例

[generate-case](../../.agents/skills/generate-case/SKILL.md) 包含生成、探索、检查、回放、诊断和修复。专题与离线结果筛选脚本都随这个目录分发。已有用例可直接使用 [debug-case](../../.agents/skills/debug-case/SKILL.md) 快捷入口，复用同一套资源。

在 `.agents/skills/` 维护两个入口和配套文件。运行 `python tools/sync_skills.py` 同步至 `.claude/skills/`，使用 `python tools/sync_skills.py --check` 核对差异。提交时包含两端资源，团队拉取后无需创建符号链接。模型规范随框架版本维护，脚本 API 在查询时从源码读取。经验通过 [Hindsight](../../tools/hindsight/README.md) 按需召回，未启用时照常生成和调试。

## 首次使用

1. 在包含 `pyproject.toml` 的仓库根目录打开项目。Codex 需信任工作区，Claude Code 按提示启用项目 MCP。
2. 确认本机安装了 `uv`。真机探索需要 ADB、手机 USB 调试和本机授权。首次同步较慢时，在项目根目录执行 `uv sync --extra mcp --no-dev --inexact`，再重新加载项目。
3. 新用例使用 Codex 的 `$generate-case` 或 Claude Code 的 `/generate-case`。调试脚本使用 `$debug-case` 或 `/debug-case`。如需真机回放，先按[仓库说明](../../README.md#配置测试床)配置测试床，并核对[测试套入口](../../README.md#运行第一条设备用例)及目标模型的插件要求。

两端的 `.codex/config.toml` 与 `.mcp.json` 都会通过 uv 在本地启动 `exfw-device`。按需查阅[设备探索](../../.agents/skills/generate-case/references/exploration.md)和[执行及调试产物](../../.agents/skills/generate-case/references/execution.md)。

例如「用动态模型生成从桌面打开设置、进入蓝牙页面、验证开关存在并返回桌面的用例。需要时可在授权手机上找控件，保持蓝牙状态，这次只生成脚本。」

同一 MCP 服务可同时连接多台 Android 设备，单机调用方式不变。主从机协作时按[多设备协作](../../.agents/skills/generate-case/references/multi-device.md)管理各端的观察与连接。

## 按需查询脚本 API

在源码工作区用 `exfw-device` 查询，无需连接手机。更新服务代码后重启 MCP。可直接让助手查“动态模型的桌面滑动怎么写”。

1. `list_models()` 返回模型用途、基类和指南路径。只阅读目标模型需要的部分。
2. `search_api(query="桌面滑动", model="dynamic")` 返回候选和摘要，默认 5 条。短词用空格分隔。多机查询辅助机时两个查询都传 `role="aux"`，将返回的角色名占位符换成测试床中的名称。
3. `get_api(names=["DynamicScenarioMixin.home_slide", "AdbDriver.lock"], model="dynamic")` 一次最多查 8 项，返回 Python 签名、说明与源码位置。同名时用返回的类名限定。模型包装覆盖主机同名驱动方法。省略模型可查看原始目录。

动态主机查 `collect` 会直接得到 `self.tracer.collect`。查 `slide` 会得到 `alternatives`，按摘要选择场景，再用对应的 `name` 查询参数。辅助机仍使用公共 AW 方法。

### 生成脚本预检

`generate-case` 和 `debug-case` 对本次新写或修改的脚本共用预检入口，覆盖收集、回放和修复后复验。预检读取当前源码的公开签名、模型绑定和替代关系，不导入用例、不连接手机。失败时报告行号和相关入口，退出码为 2，pytest 不会启动。原样运行已有用例仍可直接用 pytest。

```powershell
# 只检查语法和脚本 API
uv run python -m exfw.mcp.case_preflight "<脚本路径>"
# 通过后只收集指定用例。回放参数见执行指南
uv run python -m exfw.mcp.case_preflight "<完整 nodeid>" --pytest --collect-only -q
```

基类无法识别时在 `--pytest` 前传 `--model <模型名>`。一次传入一个文件或节点，`--pytest` 后的选项和 pytest 退出码原样传递。指定节点时跳过其他测试类和同类的其他测试方法，仍检查该类的辅助方法。

预检按已识别的基类、设备角色和方法签名判断。例如动态主机的 `self.device.slide` 和 `devices["main"].slide` 都会列出替代入口，辅助机仍可用 AW 的 `slide`。运行时决定的角色、展开参数、坐标单位和页面结果仍需结合[执行指南](../../.agents/skills/generate-case/references/execution.md)核实。

### 维护脚本入口

- 在 AW 类内用 `__case_api__ = "self.device"` 这样的字符串常量声明实际访问路径，参见 [AdbDriver](../../src/exfw/aw/device/android/driver.py)。未声明的类不会被自动发布。已有公开类直接添加方法或属性并写好 Docstring，首行概括用途，正文说明单位、限制和用法。每次查询静态读取源码，继承、代理和动态生成的成员不自动展开。
- 新模型参考 [通用模型](../../src/exfw/models/generic/GUIDE.md)，在 `src/exfw/models/<名称>/GUIDE.md` 文件头声明目录同名的 `name`、`description`、`base_class` 和 `bindings`。显式列出要公开的模型基类、混入类及调用路径。可选 `aux_device` 指定辅助机路径。
- 同名设备包装会自动覆盖主机驱动入口。异名或多场景替代在 [动态模型指南](../../src/exfw/models/dynamic/GUIDE.md) 的 `replace` 中用完整的 `类名.方法名` 映射到目标列表，直接指向最终入口。一个目标直接返回详情，多个目标按声明顺序提供选择。
- `python tools/api/check.py` 核对说明、绑定及替代关系。加 `--unbound` 可在本地列出有公开方法但未独立开放的 AW 类，供维护者核对。该列表不会加入 MCP 结果。

在项目虚拟环境中运行 `python -m pytest -q tools/api` 可离线验证查询、角色、新模型发现和生成脚本预检。

## 扩展 MCP 动作

参数可直接传给 AW 的方法加入[注册清单](../../src/exfw/mcp/registry.py)。只读方法放 `QUERIES`，改变设备状态的动作放 `ACTIONS`。工具签名和默认值取自 AW，动作自动校验观察编号并刷新回执。

需要转换坐标、处理定位或隐藏输入时，在[设备工具](../../src/exfw/mcp/device_tools.py)中适配并在[服务入口](../../src/exfw/mcp/server.py)注册。模型专属方法留给[脚本编码](../../.agents/skills/generate-case/references/coding.md)。更新后重启 MCP，核对参数、执行与回执。

## 生成与调试的自动记忆

需要跨会话复用经验时，在本机按[Hindsight 接入说明](../../tools/hindsight/README.md)配置一次试点库并审核项目 Hook。仅为获准的脱敏测试材料启用。当前本机服务使用外部模型，敏感项目请保持关闭。

提交生成或调试需求时按具体场景召回经验，最多三条、总长 640 字符。结束时有纠正、特殊发现或排错线索才向 Hindsight 异步提交脱敏片段，由库侧提取和归纳。普通操作和成功回执无需保存。是否通过不决定是否记忆，服务不可用时继续工作。

不再需要 Dreaming 或手动提交。旧版历史保持私有，不扫描或导入。如果用户级 Hook 也在自动采集，请避免两端重复写入。长期工程规范经审查后更新 Skill 或模型指南。

[记忆使用边界](../../.agents/skills/generate-case/references/hindsight.md) · [验收记录](../../tools/hindsight/validation.md) · [系统状态专题](../../.agents/skills/generate-case/references/system.md)
