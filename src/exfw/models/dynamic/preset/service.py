"""Independent pre-pytest device preparation entry point."""

import logging
from pathlib import Path
from tempfile import TemporaryDirectory

from .adb import Adb, BOOT_ID_PATH, PreparationError
from .compilation import COMPILATION_TIMEOUT, optimize_compilation
from .perfetto import PERFETTO_RC_PATH, patch_perfetto_rc
from .properties import BUILD_PROP_PATH, EXPECTED_PROPERTIES, PERSIST_PROPERTY, XML_CONFIG_PATH, patch_build_prop


def prepare_device(sn: str, logger=None, *, compilation_timeout: float = COMPILATION_TIMEOUT) -> None:
    """Prepare one serial-scoped device, reboot once and verify properties.

    Raises PreparationError on failure. Does not depend on pytest or a driver.
    """
    logger = logger if logger is not None else logging.getLogger(__name__)
    adb = Adb(sn)
    logger.info("SN=%s device preset: remount", sn)
    adb.remount()
    try:
        with TemporaryDirectory(prefix="exfw-preset-") as directory:
            rc = Path(directory) / "perfetto.rc"
            original = adb.pull(PERFETTO_RC_PATH, rc)
            try:
                rc.write_bytes(patch_perfetto_rc(original))
            except ValueError as exc:
                adb.fail("patch perfetto.rc", str(exc))
            adb.push(rc, PERFETTO_RC_PATH)

            adb.shell(["setprop", PERSIST_PROPERTY, "true"], f"set {PERSIST_PROPERTY}")
            prop = Path(directory) / "build.prop"
            prop.write_bytes(patch_build_prop(adb.pull(BUILD_PROP_PATH, prop)))
            adb.push(prop, BUILD_PROP_PATH)
    except OSError as exc:
        adb.fail("local preparation files", str(exc))

    # APP 已由用户手工运行；编译完成后统一重启，不在此启动 APP。
    optimize_compilation(sn, logger=logger, timeout=compilation_timeout)
    previous_boot_id = adb.shell(["cat", BOOT_ID_PATH], "read pre-reboot boot_id")
    if not previous_boot_id:
        adb.fail("read pre-reboot boot_id", "empty boot_id")
    logger.info("SN=%s device preset: reboot and wait for a new completed boot", sn)
    adb.run(["reboot"], "reboot")
    adb.wait_for_boot(previous_boot_id)
    for key, expected in EXPECTED_PROPERTIES.items():
        actual = adb.shell(["getprop", key], f"verify property {key}")
        if actual != expected:
            adb.fail(f"verify property {key}", f"expected={expected!r}; actual={actual!r}")
        logger.info("SN=%s verified %s=%s", sn, key, actual)
    # 原 run_check.bat 的观察项：只读日志，不设定 switch 的预期值。
    try:
        xml = adb.shell(["cat", XML_CONFIG_PATH], "read XML switch")
    except PreparationError as error:
        logger.warning("SN=%s XML switch 读取失败（不影响预置）：%s", sn, error)
    else:
        switch_lines = [line for line in xml.splitlines() if "switch" in line]
        logger.info("SN=%s XML switch: %s", sn, "\n".join(switch_lines) or "未找到 switch 行")
    logger.info("SN=%s device preset completed", sn)
