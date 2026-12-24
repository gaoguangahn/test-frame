# 设备文件

通过 `self.device` 在电脑与手机之间传输文件。传输异常包含源路径和目标路径。

## 传输文件

### `pull_file` · 从手机拉取文件

`self.device.pull_file(phone_path: str, local_path: str)`  [AdbDriver.pull_file](../../../../src/exfw/aw/device/android/driver.py#L387)

`phone_path` 为设备端源路径，`local_path` 为电脑端目标路径。

```python
local = str(self.case_artifacts.case_dir / "result.txt")
self.device.pull_file(phone_path="/sdcard/Download/result.txt", local_path=local)
```

### `push_file` · 向手机推送文件

`self.device.push_file(local_path: str, phone_path: str)`  [AdbDriver.push_file](../../../../src/exfw/aw/device/android/driver.py#L390)

`local_path` 为电脑端源路径，`phone_path` 为设备端目标路径。例如 `self.device.push_file(local_path=local, phone_path=target)`。

## 删除设备文件

### `delete_files` · 删除设备端文件

`self.device.delete_files(file_paths: list[str])`  [AdbDriver.delete_files](../../../../src/exfw/aw/device/android/driver.py#L393)

传设备端文件路径列表，空列表不执行操作。仅清理本用例创建的文件，不传目录。
