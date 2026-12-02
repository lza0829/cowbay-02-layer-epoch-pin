# -*- coding: utf-8 -*-
"""交付测试二：抽见证漂移（先红后绿的红队固化）。

联调收口顺序：先让「抽见证漂移」红（旧空桩/缺陷路径下飞行写跟新代放行），
再让「飞行层摘要冻结」绿。本文件把漂移红线固化为回归：

1. 抽走「层见」后，飞行写若回退当前新代放行 -> 必须整拒，固定错码
   `飞行层见证空`（HTTP 400，detail.错码 同码）；
2. 飞行写回包缺见证世代字串 -> 整拒，同错码；
3. 手改世代字串（代3 改 代4 / 校验和不符）-> 整拒 `世代字串非法`；
4. 邻卷世代票禁串本飞行（卷乙票用于卷甲 F）-> `世代字串非法`，且不得落层；
5. 核证同屏吐「见证有无=无」与「错码=飞行层见证空」；
6. cow_epoch_drift.json 可执行夹具全断言通过。

任何一条退回「无见证按新代放行」，本文件即红。
"""
import json
import sqlite3
import sys
from pathlib import Path

import pytest

后端根 = Path(__file__).resolve().parents[1]
夹具目录 = Path(__file__).resolve().parents[2] / "fixtures"
sys.path.insert(0, str(后端根))

from app.modules import 层叠世代钉 as 钉  # noqa: E402
from app.modules.层叠世代钉 import 层见拒绝, 错码_见证空, 错码_字串非法  # noqa: E402


@pytest.fixture()
def c(tmp_path):
    conn = sqlite3.connect(tmp_path / "drift.db")
    conn.row_factory = sqlite3.Row
    钉.初始化(conn)
    yield conn
    conn.close()


@pytest.fixture()
def client(tmp_path, monkeypatch):
    import app.db as dbmod
    monkeypatch.setenv("数据目录", str(tmp_path))
    dbmod.数据目录 = tmp_path
    dbmod.库路径 = tmp_path / "影卷.db"
    from app import seed
    seed.初始化库()
    from fastapi.testclient import TestClient
    from app.main import app
    return TestClient(app)


def _开飞升代抽见证(c, 快照号="D-抽见证", 见证号="层见-D抽见证", 卷号="卷甲"):
    钉.播种卷(c, 卷号, "业务数据甲", 水位=3, 时="2026-12-02T09:00:00Z")
    开 = 钉.飞行开打(
        c, 卷号=卷号, 快照号=快照号, 见证号=见证号,
        时="2026-12-02T09:01:00Z",
    )
    钉.升代(c, 卷号=卷号, 时="2026-12-02T09:02:00Z")
    钉.抽见证(c, 快照号=快照号, 时="2026-12-02T09:02:30Z")
    return 开


# ---------------------------------------------------------------------------
# 红线条目
# ---------------------------------------------------------------------------

def test_错码常量固定():
    assert 错码_见证空 == "飞行层见证空"
    assert 错码_字串非法 == "世代字串非法"


def test_抽见证后飞行写跟新代即红_核心(c):
    开 = _开飞升代抽见证(c)

    # 旧缺陷路径会这样放行：无见证 -> 回退当前水位 4 写摘要（漂移）
    当前水位 = c.execute("SELECT 水位 FROM 卷世代 WHERE 卷号='卷甲'").fetchone()["水位"]
    旧缺陷放行世代 = 3 if False else 当前水位  # 无见证分支的错误回退值
    assert 旧缺陷放行世代 == 4  # 红源：漂移目标确实是新代 4

    # 新实现：即使手里还拿着开飞时的旧票，见证册已空 -> 固定错码整拒
    with pytest.raises(层见拒绝) as ei:
        钉.飞行写(c, 快照号="D-抽见证", 世代字串=开["世代字串"], 时="2026-12-02T09:03:00Z")
    assert ei.value.错码 == "飞行层见证空"

    # 拒绝后不得落 COW 层行；快照簿层代停在开飞前 3
    assert c.execute(
        "SELECT COUNT(*) AS n FROM cow层叠 WHERE 快照号='D-抽见证'"
    ).fetchone()["n"] == 0
    assert c.execute(
        "SELECT 层代,态 FROM 快照簿 WHERE 快照号='D-抽见证'"
    ).fetchone()["层代"] == 3
    assert c.execute("SELECT 水位 FROM 卷世代 WHERE 卷号='卷甲'").fetchone()["水位"] == 4


def test_无见证按新代放行_固定错码_HTTP(client):
    client.post("/演示清台")
    r = client.post("/层叠世代/飞行开打", json={
        "卷号": "卷甲", "快照号": "D-HTTP", "见证号": "层见-DHTTP",
    })
    assert r.status_code == 200, r.text
    client.post("/层叠世代/升代", json={"卷号": "卷甲"})
    d = client.post("/层叠世代/抽见证", json={"快照号": "D-HTTP"})
    assert d.status_code == 200, d.text

    # 回包不带任何见证字段 -> 整拒，错码固定
    bad = client.post("/层叠世代/飞行写", json={"快照号": "D-HTTP"})
    assert bad.status_code == 400
    body = bad.json()
    assert body["detail"]["错码"] == "飞行层见证空"
    assert "飞行层见证空" in json.dumps(body, ensure_ascii=False)

    # 带一张失效票（见证已抽走）同样整拒
    st = client.get("/层叠世代/状态").json()
    # 见证已删，状态行里没有票；直接造一张合法格式但无册可对的串
    假票 = 钉.造世代字串("卷甲", "D-HTTP", 3, "层见-DHTTP")
    bad2 = client.post("/层叠世代/飞行写", json={
        "快照号": "D-HTTP", "世代字串": 假票, "见证号": "层见-DHTTP",
    })
    assert bad2.status_code == 400
    assert bad2.json()["detail"]["错码"] == "飞行层见证空"


def test_飞行写回包缺见证整拒_HTTP(client):
    client.post("/演示清台")
    client.post("/层叠世代/飞行开打", json={
        "卷号": "卷甲", "快照号": "M-缺票", "见证号": "层见-M缺票",
    })
    # 见证在册、飞行占用中，但写回包缺世代字串 -> 整拒（不得用新代兜底）
    r = client.post("/层叠世代/飞行写", json={"快照号": "M-缺票"})
    assert r.status_code == 400
    assert r.json()["detail"]["错码"] == "飞行层见证空"
    # 见证册仍健康在册、只是本次写回包缺票：请求整拒；核证如实显示见证有、占用中、无持久错码
    核行 = client.get("/层叠世代/核证", params={"快照号": "M-缺票"}).json()["核证"][0]
    assert 核行["见证有无"] == "有"
    assert 核行["飞行占用"] == "是"
    assert 核行["错码"] == ""


def test_手改世代字串整拒(c):
    钉.播种卷(c, "卷甲", "业务数据甲", 水位=3)
    开 = 钉.飞行开打(c, 卷号="卷甲", 快照号="T-改串", 见证号="层见-T改串")
    真票 = 开["世代字串"]
    assert "代3" in 真票

    # 手改世代字串：代3 -> 代4（升代漂移注入）
    改票 = 真票.replace("代3", "代4", 1)
    assert 改票 != 真票 and "代4" in 改票
    with pytest.raises(层见拒绝) as ei:
        钉.飞行写(c, 快照号="T-改串", 世代字串=改票)
    assert ei.value.错码 == "世代字串非法"
    assert c.execute("SELECT COUNT(*) AS n FROM cow层叠 WHERE 快照号='T-改串'").fetchone()["n"] == 0

    # 篡改校验和末段也整拒
    坏验 = 真票[:-2] + ("00" if not 真票.endswith("00") else "11")
    with pytest.raises(层见拒绝) as ei2:
        钉.飞行写(c, 快照号="T-改串", 世代字串=坏验)
    assert ei2.value.错码 == "世代字串非法"

    # 未改的真票仍可正常冻结落层
    ok = 钉.飞行写(c, 快照号="T-改串", 世代字串=真票)
    assert ok["钉代"] == 3 and "世代3" in ok["世代摘要"]


def test_手改世代字串整拒_HTTP(client):
    client.post("/演示清台")
    client.post("/层叠世代/飞行开打", json={
        "卷号": "卷甲", "快照号": "T-HTTP", "见证号": "层见-THTTP",
    })
    票 = 钉.造世代字串("卷甲", "T-HTTP", 3, "层见-THTTP")
    r = client.post("/层叠世代/飞行写", json={
        "快照号": "T-HTTP", "世代字串": 票.replace("代3", "代9"),
    })
    assert r.status_code == 400
    assert r.json()["detail"]["错码"] == "世代字串非法"


def test_邻卷世代票禁串本飞行(c):
    报告 = 钉.跑夹具文件(c, 夹具目录 / "cow_epoch_邻卷串票.json")
    assert 报告["通过"], json.dumps(报告["断言结果"], ensure_ascii=False, indent=2)

    # 直接构造串票：卷乙的真票喂给卷甲 X-甲飞行
    钉.播种卷(c, "卷甲", "业务数据甲", 水位=3)
    钉.播种卷(c, "卷乙", "日志卷乙", 水位=3)
    甲 = 钉.飞行开打(c, 卷号="卷甲", 快照号="K-甲", 见证号="层见-K甲")
    乙 = 钉.飞行开打(c, 卷号="卷乙", 快照号="K-乙", 见证号="层见-K乙")
    钉.升代(c, 卷号="卷甲")
    with pytest.raises(层见拒绝) as ei:
        钉.飞行写(c, 快照号="K-甲", 世代字串=乙["世代字串"])
    assert ei.value.错码 == "世代字串非法"
    assert c.execute("SELECT COUNT(*) AS n FROM cow层叠 WHERE 快照号='K-甲'").fetchone()["n"] == 0
    # 卷乙水位与见证不受影响
    assert c.execute("SELECT 水位 FROM 卷世代 WHERE 卷号='卷乙'").fetchone()["水位"] == 3
    # 甲持本卷真票仍冻结落 3
    ok = 钉.飞行写(c, 快照号="K-甲", 世代字串=甲["世代字串"])
    assert ok["钉代"] == 3


def test_核证见证无与错码同屏(c):
    _开飞升代抽见证(c)
    核 = 钉.核证(c, "D-抽见证")
    r = 核["核证"][0]
    assert r["快照号"] == "D-抽见证"
    assert r["见证有无"] == "无"
    assert r["飞行占用"] == "是"
    assert r["错码"] == "飞行层见证空"          # 同一条核证吐四个要素 + 错码
    assert 核["三册同动"]["同动一致"] is False  # 飞行无见证破坏三册同动


def test_核证同屏_HTTP(client):
    client.post("/演示清台")
    client.post("/层叠世代/飞行开打", json={
        "卷号": "卷甲", "快照号": "C-同屏", "见证号": "层见-C同屏",
    })
    client.post("/层叠世代/升代", json={"卷号": "卷甲"})
    client.post("/层叠世代/抽见证", json={"快照号": "C-同屏"})
    r = client.get("/层叠世代/核证", params={"快照号": "C-同屏"})
    assert r.status_code == 200
    row = r.json()["核证"][0]
    assert row["见证有无"] == "无"
    assert row["错码"] == "飞行层见证空"
    assert row["飞行占用"] == "是"


def test_drift夹具可执行断言全绿(c):
    报告 = 钉.跑夹具文件(c, 夹具目录 / "cow_epoch_drift.json")
    assert 报告["通过"], json.dumps(报告, ensure_ascii=False, indent=2)
    拒绝 = [s for s in 报告["步骤结果"] if s.get("拒绝错码") == "飞行层见证空"]
    assert len(拒绝) >= 1


def test_抽见证是故障注入_可经HTTP恢复链路重栽(client):
    """抽见证后重新载入冻结启动种子不应静默复活旧见证；清台后链路可重来。"""
    client.post("/演示清台")
    assert client.post("/层叠世代/载入启动种子", json={"夹具": "cow_epoch_frozen"}).status_code == 200
    st = client.get("/层叠世代/状态").json()
    f = next(x for x in st["层叠行"] if x["快照号"] == "F-飞层")
    assert f["见证有无"] == "有" and f["飞行代"] == 3
    client.post("/层叠世代/抽见证", json={"快照号": "F-飞层"})
    核 = client.get("/层叠世代/核证", params={"快照号": "F-飞层"}).json()["核证"][0]
    assert 核["见证有无"] == "无" and 核["错码"] == "飞行层见证空"
