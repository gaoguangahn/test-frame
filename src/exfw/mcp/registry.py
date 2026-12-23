"""只把清单中的 AW 方法作为独立工具注册。坐标和敏感输入由 DeviceTools 处理。"""

from inspect import Parameter, signature
from typing import Annotated, Any, Literal

from pydantic import Field, StrictBool, StrictInt, StrictStr

from exfw.aw.device import AdbDriver, Orientation
from .manager import DeviceManager


QUERIES = {
    AdbDriver.screen_state: "读取亮灭屏状态 AWAKE、SLEEP 或 null，亮屏不代表已解锁。",
    AdbDriver.get_orientation: "读取当前屏幕相对自然方向的实际旋转方向。",
    AdbDriver.get_auto_rotation: "读取自动旋转开关。",
    AdbDriver.get_brightness: "读取系统亮度设置值，不是百分比或实际背光。",
    AdbDriver.get_auto_brightness: "读取自动亮度开关。",
}

ACTIONS = {
    AdbDriver.home: "返回系统桌面。method 可选按键 key 或手势 swipe。",
    AdbDriver.back: "返回上一页。method 可选按键 key 或手势 swipe。",
    AdbDriver.open_multitask: "打开最近任务。method 可选按键 key 或手势 swipe。",
    AdbDriver.open_control: "下拉打开控制中心。",
    AdbDriver.open_notification: "打开通知栏，支持 key 或 swipe。",
    AdbDriver.press: "按系统键，key 传按键名称或 Android 整数键码，meta 是修饰键掩码。",
    AdbDriver.start_pkg: "按包名启动应用。包名不确定时用 find_apps 查询。",
    AdbDriver.start_app: "回桌面按图标文字或描述启动，max_pages 包含首页。",
    AdbDriver.stop_app: "停止指定包名的应用。",
    AdbDriver.start_activity: "按包名和 Activity 相对或完整类名启动。保留用例指定的入口。",
    AdbDriver.start_intent: "用 Intent action 打开页面。可传 data URI 和字符串、整数或布尔 extras。勿绕过指定路径。",
    AdbDriver.lock: "关闭屏幕。可能进入锁屏状态，屏幕关闭后观察可能不可用。",
    AdbDriver.set_orientation: "锁定显示方向，会影响自动旋转。timeout 为等待旋转完成的秒数。",
    AdbDriver.set_auto_rotation: "开启或关闭自动旋转。关闭时锁定当前方向。",
    AdbDriver.set_brightness: "设置设备支持的整数亮度值，不改变自动亮度。不能代替滑轨操作。",
    AdbDriver.set_auto_brightness: "开启或关闭自动亮度。不能代替用例指定的开关操作。",
}

# 保留 AW 默认值，收紧模型输入的枚举、布尔值和数值类型。
NonBlank = Annotated[str, Field(strict=True, pattern=r"\S")]
PackageName = Annotated[str, Field(pattern=r"^[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)+$")]
Navigation = {"method": Literal["key", "swipe"]}
_TYPES = {
    AdbDriver.home: Navigation,
    AdbDriver.back: Navigation,
    AdbDriver.open_multitask: Navigation,
    AdbDriver.open_notification: Navigation,
    AdbDriver.start_pkg: {"package_name": PackageName},
    AdbDriver.stop_app: {"package_name": PackageName},
    AdbDriver.start_app: {"app_name": NonBlank, "max_pages": Annotated[int, Field(strict=True, gt=0)]},
    AdbDriver.start_activity: {"package_name": PackageName, "activity": NonBlank},
    AdbDriver.start_intent: {
        "action": NonBlank, "data": NonBlank | None,
        "extras": dict[NonBlank, StrictStr | StrictInt | StrictBool] | None,
    },
    AdbDriver.press: {"key": NonBlank | StrictInt, "meta": StrictInt | None},
    AdbDriver.set_orientation: {
        "orientation": Orientation,
        "timeout": Annotated[float, Field(strict=True, gt=0, allow_inf_nan=False)],
    },
    AdbDriver.set_auto_rotation: {"enabled": StrictBool},
    AdbDriver.set_auto_brightness: {"enabled": StrictBool},
    AdbDriver.set_brightness: {"value": Annotated[int, Field(strict=True, ge=0)]},
}


def _adapt(manager: DeviceManager, method, description, *, query):
    name = method.__name__

    def tool(**args):
        if query:
            device = manager.by_serial(args.pop("serial")).device
            return {name.removeprefix("get_"): getattr(device, name)(**args)}
        session = manager.for_observation(args.pop("observation_id"))
        return session.execute(name, args)

    # FastMCP 根据签名生成 schema，工具参数中不暴露 self 或任意方法名。
    sig = signature(method, eval_str=True)
    if query:
        description += "多机时必须指定 serial。"
        params = [Parameter("serial", Parameter.KEYWORD_ONLY, annotation=str | None, default=None)]
    else:
        params = [Parameter("observation_id", Parameter.KEYWORD_ONLY, annotation=str)]
    overrides = _TYPES.get(method, {})
    for param in list(sig.parameters.values())[1:]:
        params.append(param.replace(kind=Parameter.KEYWORD_ONLY,
                                    annotation=overrides.get(param.name, param.annotation)))
    tool.__name__ = name
    tool.__doc__ = description
    tool.__signature__ = sig.replace(parameters=params, return_annotation=dict[str, Any])
    return tool


def aw_tools(manager: DeviceManager):
    for method, description in QUERIES.items():
        yield _adapt(manager, method, description, query=True)
    for method, description in ACTIONS.items():
        yield _adapt(manager, method, description, query=False)
