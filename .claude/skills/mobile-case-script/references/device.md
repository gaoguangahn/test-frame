# 真机探索

已有可用的探索轨迹时直接复用。需要补现场证据且用户要求探索时，将确认的描述按 [用例整理](prepare.md) 写成 UTF-8 JSON。

如果当前 Agent 已连接探索服务，调用 `explore_case` 并传入 `steps`。若有多个已连接的手机，选定目标后传入对应的 `session_id`。

也可以在连接手机的 Windows x64 电脑上使用含桥接的 Skill 发布包。从解压后的 Skill 目录运行以下命令，手机上需确认 USB 调试授权。

```powershell
.\bin\atest-bridge\atest-bridge.exe explore --steps-file "D:\path\confirmed-case.json" --output "D:\path\exploration.json"
```

桥接 EXE 由 `ai_test` 的含桥接发布包提供，需要可访问的探索服务。服务根地址依次取自 `--server`、`ATEST_SERVICE_URL`、EXE 同目录的 `server.txt`，默认 `http://127.0.0.1:9091`。服务启用鉴权时由运行环境提供 `ATEST_BRIDGE_TOKEN`。

只有一台在线手机时直接使用，多台时指定 `--serial`。返回的 JSON 用于 [轨迹分析](generate.md)。再次探索会操作设备，失败或中断后先确认手机当前状态，再决定是否重试。
