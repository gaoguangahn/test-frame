"""生成命令的边界，所有回放均用不依赖设备的临时脚本。"""

from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from exfw.mcp.case_preflight import main


def test_recheck_after_collection_before_import(tmp_path, monkeypatch, capfd):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    path = tmp_path / "test_generated.py"
    source = """from pathlib import Path
class DynamicCase:
    pass
class TestCase(DynamicCase):
    def test_ok(self):
        Path('ran').touch()
    def test_old(self):
        self.device.slide()
"""
    path.write_text(source, encoding="utf-8")
    target = f"{path}::TestCase::test_ok"
    args = [target, "--pytest", "-q", "-p", "no:cacheprovider"]
    assert main([*args, "--collect-only"]) == 0
    assert not Path("ran").exists()
    assert main(args) == 0
    assert Path("ran").exists()

    path.write_text(source.replace("class DynamicCase:", "Path('imported').touch()\nclass DynamicCase:")
                    .replace("Path('ran').touch()", "self.device.click(point_1000=(5, 6))"), encoding="utf-8")
    assert main(args) == 2
    assert "point_1000" in capfd.readouterr().err
    assert not Path("imported").exists()
    # 普通 pytest 不会触发预检，即使目标中存在错误的脚本 API。
    assert subprocess.call([sys.executable, "-m", "pytest", target, "--collect-only", "-q",
                            "-p", "no:cacheprovider"]) == 0
    assert Path("imported").exists()


def test_static_only_and_forwarding(tmp_path, monkeypatch):
    path = tmp_path / "test_generated.py"
    path.write_text("class TestCase(GenericCase):\n    def test_a(self): self.device.slide()\n", encoding="utf-8")
    calls = []

    def run(cmd):
        calls.append(cmd)
        return 5

    monkeypatch.setattr(subprocess, "call", run)
    target = f"{path}::TestCase::test_a[中文 参数]"
    assert main([target]) == 0
    assert main([target, "--model", "dynamic", "--pytest"]) == 2
    assert main([str(tmp_path / "missing.py"), "--pytest"]) == 2
    assert not calls
    flags = ["-p", "exfw.debug.plugin", "--testbed", "two phones"]
    assert main([target, "--pytest", *flags]) == 5
    assert calls == [[sys.executable, "-m", "pytest", target, *flags]]
    path.write_text("return 0", encoding="utf-8")
    assert main([target, "--pytest"]) == 2
    assert len(calls) == 1
