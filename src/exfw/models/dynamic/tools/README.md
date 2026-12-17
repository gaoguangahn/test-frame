# dynamic tools 使用说明

本目录用于放置 dynamic 模型相关的离线维护工具。目前主要包含：

- `reparse_case_results.py`：历史测试结果重解析工具。

## reparse_case_results.py

### 用途

当已经有一套旧的 dynamic 测试结果目录，但后续更新了解析包、解析策略或 dispatcher 配置时，可以使用该工具对旧的 `logs` / `traces` 重新解析，结果仅保存在本地。

它不会重新执行测试用例，只会基于历史产物重新生成：

- `log_result`
- `trace_result`

### 数据来源

工具输入的是 dynamic runner 输出目录，例如：

```text
outputs/dynamic2
```

目录中需要存在：

```text
task_result.json
<serial-or-task-dir>/session_result.json
<case artifact_dir>/logs
<case artifact_dir>/traces
```

工具会复用项目已有的数据发现逻辑读取：

- `task_result.json`
- `session_result.json`
- 每个 case 的 `artifact_dir`
- 每个 case 的 `logs` 和 `traces` 目录

### 使用的解析逻辑

工具会复用当前代码中的解析器：

```python
LogParserDispatcher
TraceParserDispatcher
```

因此它使用的是你当前工作区安装/引用的最新解析包和最新 dispatcher 配置。

如果 dispatcher 里已经注释掉某些指标，那么重解析后的结果也不会再包含那些指标。

---

## 常用命令

### 1. 查看帮助

```powershell
.\.venv\Scripts\python.exe -m exfw.models.dynamic.tools.reparse_case_results --help
```

### 2. 只做本地重解析，不访问服务端

这是默认安全模式，不会更新数据库。

```powershell
.\.venv\Scripts\python.exe -m exfw.models.dynamic.tools.reparse_case_results `
  --runner-output-dir outputs\dynamic2 `
  --mode all
```

默认会在 runner 输出目录下生成备份目录：

```text
outputs/dynamic2/reparse_outputs/<timestamp>/
```

其中包含：

```text
summary.json
<case>/after_payload.json
```

### 3. 只重解析 trace

```powershell
.\.venv\Scripts\python.exe -m exfw.models.dynamic.tools.reparse_case_results `
  --runner-output-dir outputs\dynamic2 `
  --mode trace
```

### 4. 只重解析 log

```powershell
.\.venv\Scripts\python.exe -m exfw.models.dynamic.tools.reparse_case_results `
  --runner-output-dir outputs\dynamic2 `
  --mode log
```

### 5. 只处理某个设备、某轮、某个 case

可先小范围验证解析结果。

```powershell
.\.venv\Scripts\python.exe -m exfw.models.dynamic.tools.reparse_case_results `
  --runner-output-dir outputs\dynamic2 `
  --serial ASPS015928000498 `
  --round 1 `
  --case test_camera `
  --mode all
```
