# 动态模型报告上传

pytest 和 runner 均从 YAML 的 `test_models.dynamic_model` 读取 `upload.enabled` 和 `analysis.enabled`。默认开启解析，关闭上传。两个开关独立，关闭解析后仍可上传执行信息和采集清单。

在 `server_config.py` 的 `REPORT_SERVER_URL` 设置服务根地址，默认 http://127.0.0.1:8000，客户端追加 /api/v3。任务名取 `execution.name`。

独立 pytest 省略 --task-id 时生成 UUID，开启上传后自动结束任务。外部平台可对同一型号的各设备传相同的 `--task-id 10086` 和任务名。指定 ID 后各进程只结束自身设备，调度方须在全部设备结束后调用 `PUT /api/v3/tasks/10086/completion`，提交 status 和 finished_at。runner 会统一发送该请求。

## 数据流程

1. runner 生成批次 ID，通过 --task-id 注入各个 pytest 进程。各设备保留独立的 local_run_id。
2. 主设备信息落盘后注册任务和设备。执行结果以 teardown 为准。关闭解析时，直接发送用例执行信息和采集文件清单，轮次结束后上传日志清单。开启解析时等待后台解析结束再上传，解析失败也上传已有信息。设备结束时排空队列、补传遗漏并提交设备汇总。
3. 关闭解析时不创建 parsed_results.json，不因缺少解析结果把设备标成 partial。解析开启时仍保留原始本地数据、顺序和生成 Excel 的方式。
4. 先升级报告平台，再更新测试端。上传仅发送清单和可选指标，不复制原始文件。

## 任务目录

在 project.yaml 的 execution 下可选配置 path_mapping（下面的路径仅为示例）。

~~~yaml
execution:
  output_dir: 'D:\outputs\BVL-AN00'
  name: 启动测试
  path_mapping:
    local: 'D:\outputs'
    remote: '\\10.163.5.3\outputs'
~~~

本地仍写入 D:\outputs\BVL-AN00\启动测试，登记的 result_dir 为 \\10.163.5.3\outputs\BVL-AN00\启动测试。省略映射时登记本地绝对路径。上传时本地目录必须处于 local 下，多个测试床使用同一任务目录。测试机不探测共享目录，请确保读取端有权限。用例文件位于 result_dir/testbed/round_001/case_id/traces 或 logs，轮次文件位于 result_dir/testbed/round_001/logs。

## 排查

批次查看 task_result.json 的 report_task 和 report，设备查看 session_result.json 的 extensions.dynamic_model.processing.report。网络错误会重试幂等 PUT，失败保留本地数据，未全部提交的任务不冻结。测试退出码与上传状态独立。需要重新导入完整批次时，可在报告平台使用 backend/tools/upload_report.py --directory 指定批次目录和新的任务 ID。

设备完成时的 result_order 记录测试床、轮次与本地解析用例顺序，供平台按本地工作簿顺序排版。网页可在上传期间查看和生成 Excel，任务完成通知只用于关闭写入。
