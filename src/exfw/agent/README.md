# Agent 循环与模型配置

`AgentLoop` 执行一个目标。调用方传入工具、提示词、初始观察和可选上下文。每轮追加模型工具调用与真实执行结果。模型服务复用的 token 数从服务响应提取。

手机操作和探索的用法见 [设备 AI](../aw/ai/README.md)。

## 模型配置

首次使用时，将 [agent_model.ini.example](agent_model.ini.example) 复制为同目录的 `agent_model.ini`，在副本中填写 `api_key`。默认从本模块目录读取配置，也可通过 `EXFW_AI_CONFIG` 指定其他配置文件。

`base_url` 接受 OpenAI 兼容的 API 基址或完整 `/chat/completions` 地址。网关要求员工号时，用 `employee_no_env` 指定存放员工号的环境变量名。通过 `EXFW_AI_MODEL` 或调用时的 `model="别名"` 选择模型。`extra_body` 可传模型相关的 JSON 对象。网关需要支持多轮工具调用，向模型发送截图还需要支持多模态消息。

`api_key_env` 填环境变量名，例如 `DEEPSEEK_API_KEY`。也可以在本地 `agent_model.ini` 中用 `api_key` 填写实际 Key。两项同时配置时优先读取 `api_key_env` 指定的环境变量。

