import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

# 测试用独立库
os.environ["数据目录"] = str(Path(__file__).resolve().parent / "_testdata")

from app.main import app  # noqa: E402


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("数据目录", str(tmp_path))
    # re-import seed path via startup
    from app import seed
    from app.db import 库路径
    import app.db as dbmod

    dbmod.数据目录 = Path(tmp_path)
    dbmod.库路径 = Path(tmp_path) / "影卷.db"
    seed.初始化库()
    return TestClient(app)


def test_健康(client):
    r = client.get("/健康")
    assert r.status_code == 200
    assert r.json()["服务"] == "影卷"


def test_主链快照克隆忙删(client):
    assert client.post("/演示清台").status_code == 200
    snap = client.post("/演示快照", json={"卷号": "卷甲"}).json()
    assert snap["快照号"]
    快 = snap["快照号"]
    cl = client.post("/自快照克隆", json={"快照号": 快}).json()
    assert cl["卷号"]
    bad = client.post("/强删快照", json={"快照号": 快}).json()
    assert bad["ok"] is False
    assert bad["错码"] == "忙点仍引用"
    rows = client.get("/删账").json()
    assert len(rows) >= 1
    seal = client.post("/封印回滚点", json={"卷号": "卷甲", "目标快照": 快}).json()
    assert seal["点号"]
    核 = client.get("/影卷核").json()
    assert 核["核对位"] == "通过"
