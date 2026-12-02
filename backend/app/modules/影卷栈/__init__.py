"""卷快照 COW 层叠主链。"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone


class 影卷异常(Exception):
    pass


def 现在() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def 新号(前缀: str) -> str:
    return f"{前缀}-{uuid.uuid4().hex[:10]}"


def 初始化(c) -> None:
    c.executescript(
        """
CREATE TABLE IF NOT EXISTS 卷册 (
  卷号 TEXT PRIMARY KEY,
  名 TEXT NOT NULL,
  态 TEXT NOT NULL,
  父快照 TEXT NOT NULL DEFAULT '',
  入册时 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 快照簿 (
  快照号 TEXT PRIMARY KEY,
  源卷 TEXT NOT NULL,
  层代 INTEGER NOT NULL DEFAULT 1,
  态 TEXT NOT NULL DEFAULT '活',
  引用数 INTEGER NOT NULL DEFAULT 0,
  摘要 TEXT NOT NULL DEFAULT '',
  打时 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS cow层叠 (
  层号 TEXT PRIMARY KEY,
  快照号 TEXT NOT NULL,
  父层 TEXT NOT NULL DEFAULT '',
  序 INTEGER NOT NULL,
  摘要 TEXT NOT NULL,
  落时 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 克隆册 (
  克隆号 TEXT PRIMARY KEY,
  卷号 TEXT NOT NULL,
  来源快照 TEXT NOT NULL,
  启时 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 回滚点 (
  点号 TEXT PRIMARY KEY,
  卷号 TEXT NOT NULL,
  目标快照 TEXT NOT NULL,
  封印 TEXT NOT NULL DEFAULT '否',
  落时 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 删账 (
  删号 TEXT PRIMARY KEY,
  快照号 TEXT NOT NULL,
  仍引用克隆 TEXT NOT NULL DEFAULT '',
  错码 TEXT NOT NULL,
  记时 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 空桩 (
  名 TEXT PRIMARY KEY,
  说明 TEXT NOT NULL DEFAULT '',
  态 TEXT NOT NULL DEFAULT '空'
);
"""
    )


def 演示清台(c) -> dict:
    初始化(c)
    for t in ("删账", "回滚点", "克隆册", "cow层叠", "快照簿", "卷册"):
        c.execute(f"DELETE FROM {t}")
    # 层叠世代钉账表与主链同清（惰性导入避免模块环）
    from app.modules import 层叠世代钉
    层叠世代钉.清台(c)
    ts = 现在()
    c.execute(
        "INSERT INTO 卷册(卷号,名,态,父快照,入册时) VALUES(?,?,?,?,?)",
        ("卷甲", "业务数据甲", "源", "", ts),
    )
    c.execute(
        "INSERT INTO 卷册(卷号,名,态,父快照,入册时) VALUES(?,?,?,?,?)",
        ("卷乙", "日志卷乙", "源", "", ts),
    )
    c.commit()
    return 总览(c)


def 总览(c) -> dict:
    return {
        "卷数": c.execute("SELECT COUNT(*) FROM 卷册").fetchone()[0],
        "快照数": c.execute("SELECT COUNT(*) FROM 快照簿").fetchone()[0],
        "活快照": c.execute("SELECT COUNT(*) FROM 快照簿 WHERE 态='活'").fetchone()[0],
        "层数": c.execute("SELECT COUNT(*) FROM cow层叠").fetchone()[0],
        "克隆数": c.execute("SELECT COUNT(*) FROM 克隆册").fetchone()[0],
        "回滚点": c.execute("SELECT COUNT(*) FROM 回滚点").fetchone()[0],
        "删账行": c.execute("SELECT COUNT(*) FROM 删账").fetchone()[0],
    }


def 演示快照(c, 卷号: str = "卷甲") -> dict:
    卷 = c.execute("SELECT * FROM 卷册 WHERE 卷号=?", (卷号,)).fetchone()
    if not 卷:
        raise 影卷异常("源卷不存在")
    if 卷["态"] not in ("源", "克隆"):
        raise 影卷异常("卷态不可打快照")
    ts = 现在()
    快照号 = 新号("快")
    层号 = 新号("层")
    摘要 = f"cow:{卷号}:{ts[-8:]}"
    代 = (
        c.execute("SELECT COALESCE(MAX(层代),0)+1 FROM 快照簿 WHERE 源卷=?", (卷号,)).fetchone()[0]
    )
    父层 = ""
    上行 = c.execute(
        "SELECT 层号 FROM cow层叠 WHERE 快照号 IN (SELECT 快照号 FROM 快照簿 WHERE 源卷=? AND 态!='作废') ORDER BY 序 DESC LIMIT 1",
        (卷号,),
    ).fetchone()
    if 上行:
        父层 = 上行["层号"]
    c.execute(
        "INSERT INTO 快照簿(快照号,源卷,层代,态,引用数,摘要,打时) VALUES(?,?,?,?,?,?,?)",
        (快照号, 卷号, 代, "活", 0, 摘要, ts),
    )
    序 = c.execute("SELECT COALESCE(MAX(序),0)+1 FROM cow层叠").fetchone()[0]
    c.execute(
        "INSERT INTO cow层叠(层号,快照号,父层,序,摘要,落时) VALUES(?,?,?,?,?,?)",
        (层号, 快照号, 父层, 序, 摘要, ts),
    )
    c.commit()
    return {"快照号": 快照号, "层号": 层号, "层代": 代, "总览": 总览(c)}


def 自快照克隆(c, 快照号: str) -> dict:
    快 = c.execute("SELECT * FROM 快照簿 WHERE 快照号=?", (快照号,)).fetchone()
    if not 快:
        raise 影卷异常("快照不存在")
    if 快["态"] == "作废":
        raise 影卷异常("作废快照不可克隆")
    ts = 现在()
    卷号 = 新号("克卷")
    克隆号 = 新号("克")
    c.execute(
        "INSERT INTO 卷册(卷号,名,态,父快照,入册时) VALUES(?,?,?,?,?)",
        (卷号, f"克隆自{快照号[-6:]}", "克隆", 快照号, ts),
    )
    c.execute(
        "INSERT INTO 克隆册(克隆号,卷号,来源快照,启时) VALUES(?,?,?,?)",
        (克隆号, 卷号, 快照号, ts),
    )
    c.execute("UPDATE 快照簿 SET 引用数=引用数+1 WHERE 快照号=?", (快照号,))
    c.commit()
    return {"克隆号": 克隆号, "卷号": 卷号, "总览": 总览(c)}


def 强删快照(c, 快照号: str) -> dict:
    快 = c.execute("SELECT * FROM 快照簿 WHERE 快照号=?", (快照号,)).fetchone()
    if not 快:
        raise 影卷异常("快照不存在")
    if 快["引用数"] and 快["引用数"] > 0:
        克隆 = c.execute(
            "SELECT 卷号 FROM 克隆册 WHERE 来源快照=? ORDER BY 启时 DESC LIMIT 1",
            (快照号,),
        ).fetchone()
        仍 = 克隆["卷号"] if 克隆 else "引用中"
        删号 = 新号("删")
        c.execute(
            "INSERT INTO 删账(删号,快照号,仍引用克隆,错码,记时) VALUES(?,?,?,?,?)",
            (删号, 快照号, 仍, "忙点仍引用", 现在()),
        )
        c.commit()
        return {"ok": False, "删号": 删号, "错码": "忙点仍引用", "总览": 总览(c)}
    c.execute("UPDATE 快照簿 SET 态='作废' WHERE 快照号=?", (快照号,))
    c.commit()
    return {"ok": True, "快照号": 快照号, "总览": 总览(c)}


def 封印回滚点(c, 卷号: str, 目标快照: str) -> dict:
    卷 = c.execute("SELECT * FROM 卷册 WHERE 卷号=?", (卷号,)).fetchone()
    快 = c.execute("SELECT * FROM 快照簿 WHERE 快照号=?", (目标快照,)).fetchone()
    if not 卷 or not 快:
        raise 影卷异常("卷或快照不存在")
    if 快["源卷"] != 卷号 and 卷["父快照"] != 目标快照:
        # 允许源卷回滚到本卷快照；克隆卷也可钉到来源快照
        if 快["源卷"] != 卷["父快照"] and 卷["态"] == "源" and 快["源卷"] != 卷号:
            raise 影卷异常("快照不属于该卷链")
    点号 = 新号("回")
    c.execute(
        "INSERT INTO 回滚点(点号,卷号,目标快照,封印,落时) VALUES(?,?,?,?,?)",
        (点号, 卷号, 目标快照, "是", 现在()),
    )
    c.execute("UPDATE 快照簿 SET 态='封印' WHERE 快照号=?", (目标快照,))
    c.commit()
    return {"点号": 点号, "总览": 总览(c)}


def 影卷核(c) -> dict:
    卷数 = c.execute("SELECT COUNT(*) FROM 卷册").fetchone()[0]
    活快 = c.execute("SELECT COUNT(*) FROM 快照簿 WHERE 态 IN ('活','封印')").fetchone()[0]
    层 = c.execute("SELECT COUNT(*) FROM cow层叠").fetchone()[0]
    引用和 = c.execute("SELECT COALESCE(SUM(引用数),0) FROM 快照簿").fetchone()[0]
    克隆 = c.execute("SELECT COUNT(*) FROM 克隆册").fetchone()[0]
    封印点 = c.execute("SELECT COUNT(*) FROM 回滚点 WHERE 封印='是'").fetchone()[0]
    核对 = (
        卷数 >= 1
        and 活快 >= 1
        and 层 >= 1
        and 引用和 == 克隆
        and (封印点 >= 1 or 克隆 >= 1)
    )
    return {
        "卷数": 卷数,
        "有效快照": 活快,
        "层数": 层,
        "引用和": 引用和,
        "克隆数": 克隆,
        "封印回滚点": 封印点,
        "核对位": "通过" if 核对 else "未齐",
    }
