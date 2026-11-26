# 设备 AI 配置

`AgentLoop` 执行一个目标。调用方传入工具、提示词、初始观察和可选上下文。每轮追加模型工具调用与真实执行结果。模型服务复用的 token 数从服务响应提取。

手机操作和探索的用法见 [设备 AI](README.md)。

## 配置文件

首次使用时，将 [ai.ini.example](ai.ini.example) 复制为同目录的 `ai.ini`，在副本中填写 `api_key`。默认从本模块目录读取配置，也可通过 `EXFW_AI_CONFIG` 指定其他配置文件。

## 实时执行

```ini
[execution]
summary_interval = 8
```

`act` 和 `explore` 共用这个间隔，每次任务开始时读取。默认每执行 8 轮设备工具调用一次摘要，设为 0 可关闭。摘要占用一次模型调用预算，最后一轮留给模型操作或结束任务。动作回放命中时直接返回。

每段内只追加消息。压缩后保留原任务、上下文、累计摘要和最新观察。`act` 记录已完成步骤、次数和待确认的动作结果，`explore` 记录已覆盖的界面、抽样数量和受阻情况。

## 模型连接

`base_url` 接受 OpenAI 兼容的 API 基址或完整 `/chat/completions` 地址。网关要求员工号时，用 `employee_no_env` 指定存放员工号的环境变量名。通过 `EXFW_AI_MODEL` 或调用时的 `model="别名"` 选择模型。`extra_body` 可传模型相关的 JSON 对象。网关需要支持多轮工具调用，向模型发送截图还需要支持多模态消息。

`api_key_env` 填环境变量名，例如 `DEEPSEEK_API_KEY`。也可以在本地 `ai.ini` 中用 `api_key` 填写实际 Key。两项同时配置时优先读取 `api_key_env` 指定的环境变量。
