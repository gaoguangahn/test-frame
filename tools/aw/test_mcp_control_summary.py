"""用真实 XML 离线验证 MCP 摘要、详情和节点原始属性。"""

import re

import numpy as np
import pytest

from exfw.mcp.manager import DeviceManager
from exfw.mcp.session import DeviceSession


XML = """<hierarchy>
  <node class="android.widget.Button" text="保存文字" content-desc="保存描述"
        resource-id="app:id/save" clickable="true" hint="保存提示" drawing-order="2" bounds="[0,0][100,40]" />
  <node class="android.widget.ImageButton" content-desc="仅描述按钮"
        clickable="true" bounds="[0,40][100,80]" />
  <node class="android.widget.FrameLayout" resource-id="app:id/row"
        clickable="true" bounds="[0,80][100,120]">
    <node class="android.widget.TextView" text="子节点提示" bounds="[0,80][90,120]" />
  </node>
  <node class="android.widget.EditText" text="secret-password-9527" password="true"
        content-desc="密码输入" resource-id="app:id/password" bounds="[0,120][100,160]" />
  <node class="android.widget.Button" text="重复" content-desc="第一"
        resource-id="app:id/shared" clickable="true" bounds="[0,160][100,200]" />
  <node class="android.widget.Button" text="重复" content-desc="第二"
        resource-id="app:id/shared" clickable="true" bounds="[0,200][100,240]" />
  <node class="android.widget.Button" text="其他" content-desc="第一"
        resource-id="app:id/other" clickable="true" bounds="[0,240][100,280]" />
  <node class="android.widget.Button" text="其他" content-desc="第二"
        resource-id="app:id/other" clickable="true" bounds="[0,280][100,320]" />
</hierarchy>"""


class FakeDevice:
    serial = "offline"

    def __init__(self, xml):
        self.xml = xml

    def top_activity(self):
        return "app", ".MainActivity"

    def get_screen_size(self):
        return 200, 400

    def dump_ui_hierarchy(self, *, compressed):
        assert compressed is False
        return self.xml

    def screenshot(self):
        return np.full((400, 200, 3), 255, dtype=np.uint8)


def observe_xml(xml):
    manager = DeviceManager()
    session = DeviceSession(FakeDevice(xml), manager._revisions)
    manager.sessions["offline"] = session
    summary = session.observe()
    return manager, session.snapshot, summary


@pytest.fixture
def observed():
    return observe_xml(XML)


def find_one(observed, **filters):
    manager, snapshot, _ = observed
    result = manager.find_elements(snapshot.screen.id, detail=True, **filters)
    assert result["total"] == 1
    return result["elements"][0]


def summary_line(observed, item):
    lines = observed[1].describe()["controls"]
    assert re.fullmatch(r"e\d+", item["element_id"])
    return next(line for line in lines if re.match(rf"^{item['element_id']}\b", line))


def test_summary_is_for_recognition_and_detail_preserves_sources(observed):
    item = find_one(observed, resourceId="app:id/save")
    line = summary_line(observed, item)
    assert "保存描述" in line and "定位(" not in line and "app:id/save" not in line
    assert item["description"] == "保存描述" and item["text"] == "保存文字"
    assert item["className"] == "android.widget.Button" and item["clickable"]
    assert item["hint"] == "保存提示" and item["drawing-order"] == "2"
    assert "locator_candidates" not in item
    button = find_one(observed, description="仅描述按钮")
    assert "text" not in button


def test_child_label_is_not_an_attribute_of_the_clicked_parent(observed):
    row = find_one(observed, resourceId="app:id/row")
    assert "子节点提示" in summary_line(observed, row)
    assert "text" not in row and "description" not in row
    child = find_one(observed, parent_id=row["element_id"], keyword="节点", text_contains="提示",
                     textMatches="子.*", className="android.widget.TextView")
    assert child["element_id"] in row["child_ids"] and child["text"] == "子节点提示"


def test_long_text_is_bounded_only_in_summary():
    label = "长" * 140
    observed = observe_xml(f'<hierarchy><node text="{label}" clickable="true" bounds="[0,0][50,50]"/></hierarchy>')
    item = find_one(observed, element_id="e1")
    assert label not in summary_line(observed, item)
    assert item["text"] == label
