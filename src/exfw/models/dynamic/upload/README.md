# 动态模型报告上传

pytest 和 runner 均从 YAML 的 `test_models.dynamic_model` 读取 `upload.enabled` 和 `analysis.enabled`。默认开启解析，关闭上传。关闭采集时也会跳过解析，上传独立控制。关闭解析后仍可上传执行信息和已有的采集清单。加载 `-p exfw.debug.plugin` 时强制关闭采集、解析和上传。

在 [server.ini](server.ini) 的 `[server]` 下填写服务根地址，默认 `url = http://127.0.0.1:8000`。仅启用上传时，上传模块才在启动前读取并校验此文件。客户端自动追加 `/api/v3`。正式批次的任务名取 `execution.name`。

独立 pytest 省略 --task-id 时生成 UUID，开启上传后自动结束任务。外部平台可对同一型号的各设备传相同的 `--task-id 10086` 和任务名。指定 ID 后各进程只结束自身设备，调度方须在全部设备结束后调用 `PUT /api/v3/tasks/10086/completion`，提交 status 和 finished_at。runner 会统一发送该请求。

## 数据流程

1. runner 生成批次 ID，通过 --task-id 注入各个 pytest 进程。各设备保留独立的 local_run_id。
2. 主设备信息落盘后注册任务和设备。执行结果以 teardown 为准。关闭解析时，直接发送用例执行信息和采集文件清单，轮次结束后上传日志清单。开启解析时等待后台解析结束再上传，解析失败也上传已有信息。设备结束时先排空队列，待本地会话的退出状态保存成功后，才补传遗漏并提交设备汇总。保存失败时，pytest 报出原始错误并释放连接，已发送的增量数据保持不变。
3. 关闭解析时不创建 parsed_results.json，不因缺少解析结果把设备标成 partial。解析开启时仍保留原始本地数据、顺序和生成 Excel 的方式。
4. 先升级报告平台，再更新测试端。上传仅发送清单和可选指标，不复制原始文件。

本地[采集清单](../capture/README.md#采集清单与交接)分别保存可用文件和具体异常。[上传客户端](service.py)在组装 v3 请求时根据采集开关、用例执行记录、文件及错误生成 `capture_status`，仅给交付的文件添加 `available=true`。协议字段不写回本地清单。

## 任务目录

将以下片段合入 `project.yaml`。本地输出目录由 `execution.output_dir` 指定，报告端可选的共享目录由 `test_models.dynamic_model.upload.remote_output_dir` 指定。旧配置需从 `execution` 中移除此字段。

~~~yaml
execution:
  output_dir: outputs
  name: 启动测试
test_models:
  dynamic_model:
    upload:
      enabled: true
      remote_output_dir: '\\10.163.5.3\outputs'
~~~

output_dir 支持绝对路径或相对于配置文件所在目录的路径，默认 outputs。配置文件位于 D:\project 时，本例写入 D:\project\outputs\启动测试。省略 remote_output_dir 时，result_dir 登记这个本地绝对路径。

配置 `remote_output_dir` 后，本例登记 `\\10.163.5.3\outputs\启动测试`。共享目录使用不含 `..` 的 Windows 绝对路径，直接对应 `output_dir`。若本地输出根目录包含型号子目录，共享路径也应指向对应子目录。测试机不探测共享目录，读取端需要访问权限。

多个测试床共用任务目录，用例文件位于 result_dir/testbed/round_001/case_id/traces 或 logs，轮次文件位于 result_dir/testbed/round_001/logs。

## 排查

批次查看 task_result.json 的 report_task 和 report，设备查看 session_result.json 的 extensions.dynamic_model.processing.report。网络错误会重试幂等 PUT，失败保留本地数据，未全部提交的任务不冻结。测试退出码与上传状态独立。需要重新导入完整批次时，可在报告平台使用 backend/tools/upload_report.py --directory 指定批次目录和新的任务 ID。

设备完成时的 result_order 记录测试床、轮次与本地解析用例顺序，供平台按本地工作簿顺序排版。网页可在上传期间查看和生成 Excel，任务完成通知只用于关闭写入。
