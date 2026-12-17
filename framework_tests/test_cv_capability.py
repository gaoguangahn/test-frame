"""通用模板匹配只接收图片，不依赖设备连接。"""

import subprocess
import sys

import numpy as np

from exfw.aw.cv import TemplateMatchCapability


def test_template_location_and_existence_use_image_inputs_only():
    template = np.zeros((20, 20), dtype=np.uint8)
    template[3:-3, 3:-3] = np.random.default_rng(7).integers(0, 256, (14, 14), dtype=np.uint8)
    image = np.zeros((100, 100), dtype=np.uint8)
    image[40:60, 55:75] = template
    result = TemplateMatchCapability.locate(image=image, template=template, threshold=0.99, downscale=1.0)
    assert result["found"] is True
    assert (result["center_x"], result["center_y"]) == (65, 50)
    assert (result["template_width"], result["template_height"]) == (20, 20)
    assert not TemplateMatchCapability.exists(image=np.zeros_like(image), template=template, threshold=0.99, downscale=1.0)


def test_importing_cv_does_not_import_android_device_code():
    result = subprocess.run(
        [sys.executable, "-c", "import sys; from exfw.aw.cv import TemplateMatchCapability; assert not any(n.startswith('exfw.aw.device') for n in sys.modules)"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15,
    )
    assert result.returncode == 0, result.stdout + result.stderr
