# 独立设备预置

预置不参与测试 Runner。需要时单独执行，执行前请手工打开待测 APP，完成首次进入；模块不会自动打开 APP 或启动测试。

```bash
python -m exfw.models.dynamic.preset --project-config project.yaml
# 编译任务默认最多等待 1800 秒，可单独调整：
python -m exfw.models.dynamic.preset --project-config project.yaml --compilation-timeout 3600
```

未指定配置时，从当前目录向上查找项目 YAML。每个测试床需要且只能有一台主设备。预置命令按配置顺序对主设备序列号去重并串行处理。可省略任务名、用例目录、设备型号和驱动。预置不会查询设备版本或创建测试结果目录。

```yaml
testbeds:
  lab:
    devices:
      - name: main
        serial: YOUR_SN
```

## 流程

1. `adb -s SN remount`。
2. pull 手机 `/system/etc/init/perfetto.rc`，仅修改五处：traced 的 user/group、traced_probes 的 user/主group，以及其 cleanup-after-crash 的 onrestart UID，从 nobody 改为 root。其他 nobody、附加组和非目标内容保留，修改后 push 回原路径。
3. 设置 `persist.sys.pg_usb_debug=true`，更新 `/system/build.prop` 的 `ro.config.anim_jank_threshold=33`、`ro.logsystem.usertype=1`，已有目标定义更新，缺失则追加，其余内容保留，修改后写回。
4. 同步执行 `adb -s SN shell pm bg-dexopt-job`，等待编译命令返回。没有包名或编译模式参数，具体优化范围由系统决定。
5. 上述步骤成功后统一重启一次。编译步骤不会独立重启；编译失败不继续重启。
6. 等待新的 boot_id 且 `sys.boot_completed=1`，总超时300秒。检查三个运行时属性分别为 true / 33 / 1。
7. 仅读取 `/data/system/hiview/logsizecheck_config.xml` 并记录 switch 行，不修改，也不设定成功条件；读取失败仅日志，不阻断。

任一必需步骤失败即停止后续设备；成功退出0，预置失败1，配置或参数错误2，中断130。终端输出进度和失败SN，不产生测试报告。

## 单独调用能力

```python
from exfw.models.dynamic.preset import prepare_device, optimize_compilation, PreparationError

prepare_device("device-serial", compilation_timeout=1800)
# 仅做编译优化，不修改系统配置、不重启：
optimize_compilation("device-serial", timeout=1800)
```

成功返回 None，失败抛 PreparationError，包含 SN、步骤和输出。预置操作只依赖标准库和 PATH 中的 adb，所有命令限定指定 SN。命令行入口使用项目已有的 PyYAML 和 Pydantic v2 校验配置，无需加载 pytest、Runner 或设备驱动。

设备应已具备 remount/系统文件写入权限。不自动 adb root、disable-verity、overlay 清理或额外重启；失败不自动回滚，此前写入可能已生效。普通命令超时30秒、文件传输60秒，编译独立超时默认1800秒。原始和修改文件使用临时目录，退出后清理，不持久化备份。

文件分工：adb.py 管理命令及启动等待；perfetto.py、properties.py 处理配置；compilation.py 提供编译能力；service.py 编排；__main__.py 读取配置并执行独立命令。
