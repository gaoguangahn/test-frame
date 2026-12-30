# Trace 解析

[Trace 匹配](../../trace_analysis.py)递归查找 `.pftrace`，按文件名中的最长关键字选择配置。传入场景清单时只处理其中的文件，空清单跳过全部 Trace。未提供清单的历史结果仍可扫描目录。

[TraceParser](trace_parser.py) 进入 `with` 时启动 Perfetto，退出时释放。单次打开可直接执行多个方法。滑动需要 `package` 和 `activity`，非桌面启动需要指定 `from_app`。

```python
from exfw.models.dynamic.analyse.engine import TraceParser

with TraceParser("sample.pftrace", device_brand="Honor") as parser:
    result = parser.startup_transition()
    if result.success:
        print(result.to_dict())
```

要取得与运行时一致的单个指标结果，可直接传入 [映射](../../profile.yaml) 中的一项。

```python
from exfw.models.dynamic.analyse.trace_analysis import parse_trace_file

row = parse_trace_file(
    "CameraPhoto.pftrace",
    {"metric": "startup_transition", "params": {"from_app": "com.hihonor.camera"}},
)
```

结果包含 `trace_file`、`trace_name`、`metric`、`trace_info`、`success`、`data` 和 `error`。
`trace_info` 记录秒级时长和纳秒级起止时间。服务补充 `scene`。必要 SQL、结果转换或关闭进程失败时，该项记录失败。

| 场景 | 有效样本 |
| --- | --- |
| AppLaunch | 先识别启动并匹配有效触控。响应时间取触控到首帧结束的间隔，启动耗时取 launching 区间。两项独立保留，均缺失时跳过该条 |
| CameraPhoto | 使用相机来源的启动解析。只有响应时间有效的记录进入拍照点击统计 |
| AppClick | 沿用 launching 耗时及荣耀白名单 WMShell 修正，触控匹配范围和提前返回条件不变 |
| AppExit | 至少有一个有效帧间隔才保留该条退出动画 |

启动和退出共用[帧计算](parsers/utils/frames.py)。VSYNC 没有正时间间隔时，FPS 为 `null`。动效引擎帧或帧率查询出错时记录日志并保留其他有效数据。
