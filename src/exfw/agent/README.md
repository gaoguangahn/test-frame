# Agent 循环与模型配置

`AgentLoop` 执行一个目标。调用方传入工具、提示词、初始观察和可选上下文。每轮追加模型工具调用与真实执行结果。模型服务复用的 token 数从服务响应提取。

手机操作和探索的用法见 [设备 AI](../aw/ai/README.md)。

## 模型配置

默认读取本模块下的 `agent_model.ini`，从任意工作目录启动都使用同一个文件。也可以通过 `EXFW_AI_CONFIG` 指定其他配置文件。本地配置已加入 Git 忽略规则，格式参考 `ai_test` 的模型别名。

```ini
[models]
default = company_model

[company_model]
base_url = https://your-model-gateway.example/v1
model = gpt-5.5-saas
api_key_env = EXFW_AI_API_KEY
employee_no_env = EXFW_AI_EMPLOYEE_NO
supports_tool_calling = true
supports_vision = true
```

`base_url` 接受 OpenAI 兼容的 API 基址或完整 `/chat/completions` 地址。员工号仅在网关需要时配置。通过 `EXFW_AI_MODEL` 或调用时的 `model="别名"` 选择模型。`extra_body` 可传模型相关的 JSON 对象。网关需要支持多轮工具调用，向模型发送截图还需要支持多模态消息。

`api_key_env` 填环境变量名，例如 `DEEPSEEK_API_KEY`。也可以在本地 `agent_model.ini` 中用 `api_key` 填写实际 Key。两项同时配置时优先读取 `api_key_env` 指定的环境变量。

