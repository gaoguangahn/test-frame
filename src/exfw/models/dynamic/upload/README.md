# 动态模型报告上传

pytest 和 runner 均从 YAML 的 `test_models.dynamic_model` 读取 `upload.enabled` 和 `analysis.enabled`。默认开启解析，关闭上传。上传要求同时开启解析。

在 `server_config.py` 的 `REPORT_SERVER_URL` 设置服务根地址，默认 http://127.0.0.1:8000，客户端追加 /api/v3。任务名取 `execution.name`。

独立 pytest 省略 --task-id 时生成 UUID，开启上传后自动结束任务。外部平台可对同一型号的各设备传相同的 `--task-id 10086` 和任务名。指定 ID 后各进程只结束自身设备，调度方须在全部设备结束后调用 `PUT /api/v3/tasks/10086/completion`，提交 status 和 finished_at。runner 会统一发送该请求。

## 数据流程

1. runner 生成批次 ID，通过 --task-id 注入各个 pytest 进程。各设备保留独立的 local_run_id。
2. 解析线程先将场景与文件名写入每条 Trace 结果。主设备信息落盘后，后台注册任务和设备。每轮每个用例独立等待 teardown 最终结果和解析落盘，后到的信号触发异步上传。轮次日志解析后独立提交，空日志传空数组。设备结束时排空队列，补传未确认项，最后提交设备汇总。
3. 各设备完成后，runner 统一提交任务完成请求。失败用例也会入库，缺解析结果时标为 partial。

## 排查

批次查看 task_result.json 的 report_task 和 report，设备查看 session_result.json 的 extensions.dynamic_model.processing.report。网络错误会重试幂等 PUT，失败保留本地数据，未全部提交的任务不冻结。测试退出码与上传状态独立。需要重新导入完整批次时，可在报告平台使用 backend/tools/upload_report.py --directory 指定批次目录和新的任务 ID。

设备完成时的 result_order 记录测试床、轮次与本地解析用例顺序，供平台按本地工作簿顺序排版。网页可在上传期间查看和生成 Excel，任务完成通知只用于关闭写入。
