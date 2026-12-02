#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""兼容入口：交付脚本 canonical 实现位于仓库根 `scripts/改代飞打对撞.py`。

无论从 /workspace 还是 /workspace/backend 调用
（`python scripts/改代飞打对撞.py`），都转发到同一份实现，避免双份逻辑漂移。
"""
import runpy
from pathlib import Path

根脚本 = Path(__file__).resolve().parents[2] / "scripts" / "改代飞打对撞.py"
runpy.run_path(str(根脚本), run_name="__main__")
