# -*- coding: utf-8 -*-
"""交付测试一：飞行层摘要冻结（assert_飞行层摘要冻结）。

架构抉择（二选一贯通）：**见证册侧** —— `层见册` 是飞行中快照世代的唯一权威；
`cow层叠.飞行代` 只是见证钉代的投影列，不参与裁决，不存在并行双权威。

场景（seed）：卷甲世代水位 3；快照 `F-飞层` 处于飞行打，开飞即写「层见」见证
钉死 3；随后升代 3→4，路由只抬水位与「未在飞行」的后续新打 `S-后续新打`（跟 4）；
F 的飞行写即使在升代提交之后抵达，层摘要栏也必须钉死 `世代3`，禁止跟新代漂成 4。

本文件同时覆盖：
- assert_飞行层摘要冻结 断言例程；
- cow_epoch_frozen / 飞打交错 / 升代瞬间抵达 / 见证半写回滚 夹具；
- 飞行冻结袋与升代对照袋的十六进制跨检查点、跨 run 对拍不漂；
- HTTP 贯通链路（载入启动种子 → 升代 → 点 F-飞层 行 → 飞行代停旧值 → 样张按快照号下载）；
- 交付脚本 scripts/改代飞打对撞.py 的分袋对拍自检。
"""
import importlib.util
import json
import sqlite3
import sys
from pathlib import Path

import pytest

后端根 = Path(__file__).resolve().parents[1]          # /workspace/backend
仓库根 = Path(__file__).resolve().parents[2]          # /workspace
夹具目录 = 仓库根 / "fixtures"
脚本路径 = 仓库根 / "scripts" / "改代飞打对撞.py"
sys.path.insert(0, str(后端根))

from app.modules import 层叠世代钉 as 钉  # noqa: E402
from app.modules.层叠世代钉 import 层见拒绝  # noqa: E402


# ---------------------------------------------------------------------------
# 基础夹具
# ---------------------------------------------------------------------------

@pytest.fixture()
def c(tmp_path):
    conn = sqlite3.connect(tmp_path / "frozen.db")
    conn.row_factory = sqlite3.Row
    钉.初始化(conn)
    yield conn
    conn.close()


@pytest.fixture()
def client(tmp_path, monkeypatch):
    """HTTP 级：独立数据目录，复刻 tests/test_影卷栈.py 的装配方式。"""
    import app.db as dbmod
    monkeypatch.setenv("数据目录", str(tmp_path))
    dbmod.数据目录 = tmp_path
    dbmod.库路径 = tmp_path / "影卷.db"
    from app import seed
    seed.初始化库()
    from fastapi.testclient import TestClient
    from app.main import app
    return TestClient(app)


def 跑夹具(c, 名):
    return 钉.跑夹具文件(c, 夹具目录 / 名)


# ---------------------------------------------------------------------------
# 1. 核心不变量：assert_飞行层摘要冻结
# ---------------------------------------------------------------------------

def test_assert_飞行层摘要冻结_升代后F停旧代(c):
    报告 = 跑夹具(c, "cow_epoch_frozen.json")
    assert 报告["通过"], "冻结夹具断言失败：\n" + json.dumps(
        报告["断言结果"], ensure_ascii=False, indent=2
    )

    # 点名断言例程：F-飞层 的层摘要必须冻结在升代前见证世代 3
    证 = 钉.assert_飞行层摘要冻结(c, "F-飞层", 期望代=3)
    assert 证["快照号"] == "F-飞层"
    assert 证["冻结世代"] == 3
    assert 证["当前水位"] == 4
    assert 证["层摘要"] == "cow:卷甲:世代3:" + 证["见证指纹"]

    层行 = c.execute("SELECT * FROM cow层叠 WHERE 快照号='F-飞层'").fetchone()
    assert 层行 is not None
    assert "世代3" in 层行["摘要"]
    assert "世代4" not in 层行["摘要"]
    assert 层行["飞行代"] == 3
    assert 层行["见证号"] == "层见-F飞层"

    簿行 = c.execute("SELECT * FROM 快照簿 WHERE 快照号='F-飞层'").fetchone()
    assert 簿行["层代"] == 3
    assert 簿行["态"] == "活"

    见证 = c.execute("SELECT * FROM 层见册 WHERE 快照号='F-飞层'").fetchone()
    assert 见证["钉代"] == 3
    assert 见证["态"] == "已封"
    assert 见证["世代字串"].startswith("层见世代|v1|卷甲|F-飞层|代3|层见-F飞层|")


def test_升代只抬后续新打_后续跟新代(c):
    跑夹具(c, "cow_epoch_frozen.json")
    s = c.execute("SELECT * FROM cow层叠 WHERE 快照号='S-后续新打'").fetchone()
    assert "世代4" in s["摘要"]
    assert s["飞行代"] is None or s["飞行代"] == 4 or s["见证号"] == ""
    簿 = c.execute("SELECT 层代 FROM 快照簿 WHERE 快照号='S-后续新打'").fetchone()
    assert 簿["层代"] == 4
    水 = c.execute("SELECT 水位 FROM 卷世代 WHERE 卷号='卷甲'").fetchone()
    assert 水["水位"] == 4

    # 改代账审计必须点出哪条快照停旧代
    明细 = c.execute(
        "SELECT * FROM 改代明细 WHERE 改代号=(SELECT 改代号 FROM 改代账 WHERE 卷号='卷甲' ORDER BY 时 DESC LIMIT 1)"
    ).fetchall()
    停旧 = [r for r in 明细 if r["处置"] == "停旧代"]
    assert any(r["快照号"] == "F-飞层" and r["世代"] == 3 for r in 停旧)


def test_核证吐四要素_三册同动(c):
    跑夹具(c, "cow_epoch_frozen.json")
    核 = 钉.核证(c)
    f = next(r for r in 核["核证"] if r["快照号"] == "F-飞层")
    assert set(["快照号", "见证有无", "世代摘要", "飞行占用"]).issubset(f.keys())
    assert f["见证有无"] == "有"
    assert f["飞行占用"] == "否"   # 已落层封见证
    assert f["错码"] == ""
    assert "世代3" in f["世代摘要"]
    assert 核["三册同动"]["同动一致"] is True
    assert 核["三册同动"]["COW层叠"]["层数"] >= 2
    assert 核["三册同动"]["影卷核"]["卷数"] >= 1


# ---------------------------------------------------------------------------
# 2. 十六进制分袋对拍：冻结袋不得漂
# ---------------------------------------------------------------------------

def test_飞行冻结袋十六进制跨检查点跨run不漂(c, tmp_path):
    # A 库：手工分阶段，捕获「开飞见证 / 升代后飞行写 / 核证重读」三个检查点
    钉.播种卷(c, "卷甲", "业务数据甲", 水位=3, 时="2026-12-02T08:00:00Z")
    开 = 钉.飞行开打(
        c, 卷号="卷甲", 快照号="F-飞层", 见证号="层见-F飞层",
        时="2026-12-02T08:01:00Z",
    )
    hex_开飞 = 钉.样张(c, "F-飞层")["hex"]
    钉.升代(c, 卷号="卷甲", 时="2026-12-02T08:02:00Z")
    钉.普通打快照(
        c, 卷号="卷甲", 快照号="S-后续新打", 层号="层-S后续新打",
        时="2026-12-02T08:03:00Z",
    )
    钉.飞行写(c, 快照号="F-飞层", 世代字串=开["世代字串"], 时="2026-12-02T08:04:00Z")
    hex_飞写 = 钉.样张(c, "F-飞层")["hex"]
    hex_重读 = 钉.核证(c, "F-飞层") and 钉.样张(c, "F-飞层")["hex"]

    assert hex_开飞 == hex_飞写 == hex_重读, "冻结样张跨检查点发生漂移"

    # B 库：整夹具重跑（固定 ID 与固定时钟），十六进制必须复算一致
    c2 = sqlite3.connect(tmp_path / "b.db")
    c2.row_factory = sqlite3.Row
    钉.初始化(c2)
    assert 跑夹具(c2, "cow_epoch_frozen.json")["通过"]
    hex_重跑 = 钉.样张(c2, "F-飞层")["hex"]
    assert hex_飞写 == hex_重跑, "跨 run 冻结袋十六进制对拍失败"
    c2.close()

    # 漂移反例：若错误按新代 4 放行，样张 hex 必须与冻结样张不同
    漂字节 = 钉.样张规范字节(
        快照号="F-飞层", 卷号="卷甲", 钉代=4, 见证号="层见-F飞层",
        世代摘要=钉.世代摘要("卷甲", 4, 开["见证指纹"]),
    )
    assert 漂字节.hex() != hex_飞写


# ---------------------------------------------------------------------------
# 3. 其余碰撞夹具
# ---------------------------------------------------------------------------

def test_飞打交错夹具_各条世代各归各位(c):
    报告 = 跑夹具(c, "cow_epoch_飞打交错.json")
    assert 报告["通过"], json.dumps(报告["断言结果"], ensure_ascii=False, indent=2)
    assert c.execute("SELECT 层代 FROM 快照簿 WHERE 快照号='I-F飞行'").fetchone()["层代"] == 3
    assert c.execute("SELECT 层代 FROM 快照簿 WHERE 快照号='I-G新飞'").fetchone()["层代"] == 4


def test_升代瞬间抵达_两种次序都钉代正确(c):
    报告 = 跑夹具(c, "cow_epoch_升代瞬间抵达.json")
    assert 报告["通过"], json.dumps(报告, ensure_ascii=False, indent=2)
    场景名 = [s["场景名"] for s in 报告["场景"]]
    assert "升代先提交_飞打后抵达" in 场景名
    assert "飞打先提交_升代后抬" in 场景名


def test_见证半写回滚_拉起退升代前水位(c):
    报告 = 跑夹具(c, "cow_epoch_见证半写回滚.json")
    assert 报告["通过"], json.dumps(报告["断言结果"], ensure_ascii=False, indent=2)
    assert c.execute("SELECT 水位 FROM 卷世代 WHERE 卷号='卷甲'").fetchone()["水位"] == 3
    w = c.execute("SELECT 态 FROM 层见册 WHERE 见证号='层见-H半写'").fetchone()
    assert w["态"] == "回滚"
    assert c.execute("SELECT COUNT(*) AS n FROM cow层叠 WHERE 快照号='H-半写'").fetchone()["n"] == 0


# ---------------------------------------------------------------------------
# 4. 交付脚本：分袋生产 + 十六进制对拍自检
# ---------------------------------------------------------------------------

def test_交付脚本_分袋对拍报告全绿(tmp_path):
    spec = importlib.util.spec_from_file_location("改代飞打对撞", 脚本路径)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    报告 = mod.运行对撞(袋根=tmp_path / "bags", 夹具目录=夹具目录, 并发=False)
    assert 报告["全部通过"] is True, json.dumps(报告, ensure_ascii=False, indent=2)
    冻结袋 = tmp_path / "bags" / "飞行冻结袋"
    对照袋 = tmp_path / "bags" / "升代对照袋"
    assert any(冻结袋.glob("F-飞层.*.hex"))
    assert any(对照袋.glob("S-后续新打.*.hex"))
    assert (冻结袋 / "袋清单.json").exists()
    assert (对照袋 / "袋清单.json").exists()
    assert (tmp_path / "bags" / "对拍报告.json").exists()
    for 项 in 报告["十六进制对拍"]:
        assert 项["通过"] is True, 项


# ---------------------------------------------------------------------------
# 5. HTTP 贯通：页面链路（载入种子 → 升代 → 点 F-飞层 → 飞行代停旧值 → 下载样张）
# ---------------------------------------------------------------------------

def test_http_升代后点F飞层行_飞行代列停旧值且样张可按号下载(client):
    assert client.post("/演示清台").status_code == 200
    r = client.post("/层叠世代/载入启动种子", json={"夹具": "cow_epoch_frozen"})
    assert r.status_code == 200, r.text
    st0 = client.get("/层叠世代/状态").json()
    f0 = next(x for x in st0["层叠行"] if x["快照号"] == "F-飞层")
    assert f0["飞行代"] == 3
    assert f0["见证号"] == "层见-F飞层"
    assert "层见" in f0["见证号"]

    up = client.post("/层叠世代/升代", json={"卷号": "卷甲"})
    assert up.status_code == 200, up.text
    assert up.json()["前代"] == 3 and up.json()["新代"] == 4
    审计号 = [d["快照号"] for d in up.json()["审计明细"] if d["处置"] == "停旧代"]
    assert "F-飞层" in 审计号

    st = client.get("/层叠世代/状态").json()
    f = next(x for x in st["层叠行"] if x["快照号"] == "F-飞层")
    s = next(x for x in st["层叠行"] if x["快照号"] == "S-后续新打") if any(
        x["快照号"] == "S-后续新打" for x in st["层叠行"]
    ) else None
    # 升代后、F 飞行写之前：飞行代列必须停旧值 3；新代旁注分列显示 4
    assert f["飞行代"] == 3
    assert f["当前水位"] == 4
    assert "4" in f["新代旁注"]
    assert f["见证有无"] == "有"
    assert f["飞行占用"] == "是"

    # 持真票完成飞行写：层摘要落世代3
    写 = client.post("/层叠世代/飞行写", json={
        "快照号": "F-飞层", "世代字串": f["世代字串"], "见证号": f["见证号"],
    })
    assert 写.status_code == 200, 写.text
    assert 写.json()["钉代"] == 3

    # 样张按快照号过滤下载（hex 文本，Content-Disposition 附件）
    dl = client.get("/层叠世代/样张", params={"快照号": "F-飞层", "下载": "1"})
    assert dl.status_code == 200
    assert dl.headers["content-type"].startswith("text/plain")
    assert "attachment" in dl.headers["content-disposition"]
    hex文本 = dl.text.strip()
    int(hex文本, 16)  # 合法十六进制
    j = client.get("/层叠世代/样张", params={"快照号": "F-飞层"}).json()
    assert j["hex"] == hex文本
    assert "世代3" in j["文本"]

    # 核证同屏：F 见证有、无错码
    核 = client.get("/层叠世代/核证", params={"快照号": "F-飞层"}).json()
    fr = 核["核证"][0]
    assert fr["见证有无"] == "有" and fr["错码"] == "" and "世代3" in fr["世代摘要"]
