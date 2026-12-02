# -*- coding: utf-8 -*-
"""层叠世代钉（cowbay 02）。

缺陷：COW 层世代从 3 抬到 4 时，仍在飞行打快照的 `F-飞层`，其层摘要栏会被
新代偶发刷成 4，而飞行层见证为空——「空桩层叠世代钉」。

架构抉择（两种可行架构二选一，本模块贯通 **见证册侧**）：

* **见证册侧（本实现，唯一权威）**：飞行开打即在 `层见册` 写一条前缀 `层见` 的
  见证，钉死开飞提交瞬间的卷世代水位（`钉代`），并签发带校验和的 `世代字串`；
  升代只推进 `卷世代.水位` 与后续新打的路由，绝不回写在飞见证；飞行写落
  `cow层叠.摘要` 时，世代只允许取自见证 `钉代`。抽见证 / 缺票 / 串票 / 改串
  一律失败闭，固定错码 `飞行层见证空` / `世代字串非法`。
* 冻结代侧（未采用）：把冻结世代直接做在快照/层行上作为另一权威——本实现不设
  第二裁决源；`cow层叠.飞行代` 仅是见证钉代的只读投影，核证时强制相等。

并行双权威即错：任何「无见证则回退当前水位放行」的路径都不存在于本模块。

硬约束落点：
- 升代提交与飞行打快照均走 `BEGIN IMMEDIATE` 写事务，同窗串行化、失败回滚；
- `拉起恢复` 处理见证半写：按关联改代账把卷水位退回升代前水位，半写见证置回滚；
- 世代票绑定 卷号|快照号|钉代|见证号 + 校验和，邻卷票串本飞行 / 手改字串整拒；
- 所有时间戳仅作审计，不进入样张十六进制（禁止用页面时钟冒充世代）。
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import sqlite3
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from app.modules import 影卷栈

空桩名 = "层叠世代钉"

# ---- 固定错码（验收/审计同屏使用，禁止改名） ---------------------------------
错码_见证空 = "飞行层见证空"
错码_字串非法 = "世代字串非法"

见证前缀 = "层见"
架构抉择 = "见证册侧"

_票域 = "cowbay/层叠世代钉/层见票/v1"
_票盐 = "cowbay-cow-epoch-pin-层见-2026"
_票头 = "层见世代"


class 层见拒绝(Exception):
    """飞行层见证裁决失败；`错码` 为对外固定码。"""

    def __init__(self, 错码: str, 消息: str = ""):
        self.错码 = 错码
        super().__init__(消息 or 错码)


# ---------------------------------------------------------------------------
# 基础工具
# ---------------------------------------------------------------------------

def 现在() -> str:
    return 影卷栈.现在()


def 新号(前缀: str) -> str:
    return f"{前缀}-{uuid.uuid4().hex[:10]}"


def _最新见证(c: sqlite3.Connection, 快照号: str):
    return c.execute(
        "SELECT * FROM 层见册 WHERE 快照号=? ORDER BY 开时 DESC, 见证号 DESC LIMIT 1",
        (快照号,),
    ).fetchone()


def _取卷(c: sqlite3.Connection, 卷号: str):
    return c.execute("SELECT * FROM 卷册 WHERE 卷号=?", (卷号,)).fetchone()


def _水位(c: sqlite3.Connection, 卷号: str) -> int | None:
    r = c.execute("SELECT 水位 FROM 卷世代 WHERE 卷号=?", (卷号,)).fetchone()
    return int(r["水位"]) if r else None


@contextmanager
def _写事务(c: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """显式 IMMEDIATE 写事务：把升代/开飞/飞写的临界区串行化，失败整体回滚。"""
    旧隔离 = c.isolation_level
    c.isolation_level = None  # 交给我们显式 BEGIN/COMMIT
    try:
        c.execute("BEGIN IMMEDIATE")
        yield c
        c.execute("COMMIT")
    except Exception:
        try:
            c.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    finally:
        c.isolation_level = 旧隔离


def _补列(c: sqlite3.Connection, 表: str, 列: str, 声明: str) -> None:
    已有 = {r[1] for r in c.execute(f"PRAGMA table_info({表})").fetchall()}
    if 列 not in 已有:
        c.execute(f"ALTER TABLE {表} ADD COLUMN {列} {声明}")


# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------

def 初始化(c: sqlite3.Connection) -> None:
    # 主链六表（含 快照簿 / cow层叠），幂等
    影卷栈.初始化(c)
    c.executescript(
        """
CREATE TABLE IF NOT EXISTS 卷世代 (
  卷号 TEXT PRIMARY KEY,
  水位 INTEGER NOT NULL,
  升代次 INTEGER NOT NULL DEFAULT 0,
  更时 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 层见册 (
  见证号 TEXT PRIMARY KEY,
  快照号 TEXT NOT NULL,
  卷号 TEXT NOT NULL,
  钉代 INTEGER NOT NULL,
  世代字串 TEXT NOT NULL DEFAULT '',
  见证指纹 TEXT NOT NULL DEFAULT '',
  态 TEXT NOT NULL DEFAULT '飞行中',
  半写标记 TEXT NOT NULL DEFAULT '否',
  关联改代号 TEXT NOT NULL DEFAULT '',
  开时 TEXT NOT NULL,
  封时 TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS 改代账 (
  改代号 TEXT PRIMARY KEY,
  卷号 TEXT NOT NULL,
  前代 INTEGER NOT NULL,
  新代 INTEGER NOT NULL,
  抬升快照 TEXT NOT NULL DEFAULT '',
  钉住快照 TEXT NOT NULL DEFAULT '',
  路由说明 TEXT NOT NULL DEFAULT '',
  时 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 改代明细 (
  改代号 TEXT NOT NULL,
  卷号 TEXT NOT NULL,
  快照号 TEXT NOT NULL,
  处置 TEXT NOT NULL,
  世代 INTEGER NOT NULL,
  见证号 TEXT NOT NULL DEFAULT '',
  时 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 水位账 (
  账号 TEXT PRIMARY KEY,
  卷号 TEXT NOT NULL,
  旧水位 INTEGER NOT NULL,
  新水位 INTEGER NOT NULL,
  改代号 TEXT NOT NULL DEFAULT '',
  态 TEXT NOT NULL,
  时 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 层见核账 (
  核号 TEXT PRIMARY KEY,
  快照号 TEXT NOT NULL,
  见证有无 TEXT NOT NULL,
  世代摘要 TEXT NOT NULL DEFAULT '',
  飞行占用 TEXT NOT NULL,
  错码 TEXT NOT NULL DEFAULT '',
  时 TEXT NOT NULL
);
"""
    )
    # 主链 cow层叠 的世代钉投影列（旧库平滑补列）
    _补列(c, "cow层叠", "飞行代", "INTEGER")
    _补列(c, "cow层叠", "见证号", "TEXT NOT NULL DEFAULT ''")
    c.commit()


def 清台(c: sqlite3.Connection) -> None:
    """与主链「演示清台」同动：清空世代钉全部账表（表结构保留）。"""
    for t in ("层见核账", "改代明细", "水位账", "改代账", "层见册", "卷世代"):
        c.execute(f"DELETE FROM {t}")


# ---------------------------------------------------------------------------
# 世代票（世代字串）：绑定卷/快照/钉代/见证号 + 校验和，手改整拒
# ---------------------------------------------------------------------------

def _票校验(卷号: str, 快照号: str, 钉代: int, 见证号: str) -> str:
    载荷 = "|".join([_票域, str(卷号), str(快照号), str(int(钉代)), str(见证号), _票盐])
    return hashlib.sha256(载荷.encode("utf-8")).hexdigest()[:12]


def 造世代字串(卷号: str, 快照号: str, 钉代: int, 见证号: str) -> str:
    return "|".join([
        _票头, "v1", str(卷号), str(快照号), f"代{int(钉代)}",
        str(见证号), _票校验(卷号, 快照号, 钉代, 见证号),
    ])


def 验世代字串(字串: Any, 卷号: str, 快照号: str, 钉代: int, 见证号: str) -> int:
    """校验世代票；任何手改/串票/缺段都抛 `世代字串非法`（整拒）。返回钉代。"""
    if not isinstance(字串, str) or not 字串.strip():
        raise 层见拒绝(错码_字串非法, "世代字串缺失：飞行写回包必须携带层见世代票")
    parts = 字串.split("|")
    if len(parts) != 7 or parts[0] != _票头 or parts[1] != "v1":
        raise 层见拒绝(错码_字串非法, "世代字串结构非法（手改世代字串整拒）")
    _, _, p卷, p快, p代, p证, p验 = parts
    m = re.fullmatch(r"代(\d+)", p代)
    if not m:
        raise 层见拒绝(错码_字串非法, f"世代字串世代段非法：{p代!r}")
    p钉 = int(m.group(1))
    if (p卷, p快, p钉, p证) != (str(卷号), str(快照号), int(钉代), str(见证号)):
        raise 层见拒绝(
            错码_字串非法,
            f"世代字串绑定不一致：票属 {p卷}/{p快}/代{p钉}/{p证}，"
            f"本飞行属 {卷号}/{快照号}/代{int(钉代)}/{见证号}（邻卷票禁串本飞行）",
        )
    期望验 = _票校验(p卷, p快, p钉, p证)
    if not hmac.compare_digest(期望验, p验):
        raise 层见拒绝(错码_字串非法, "世代字串校验和不符：手改世代字串整拒")
    return p钉


def 见证指纹(卷号: str, 快照号: str, 见证号: str, 钉代: int) -> str:
    """确定性层摘要指纹：只由身份与钉代决定，不含时钟（禁止页面时钟冒充世代）。"""
    载荷 = "|".join(["层见指纹", str(卷号), str(快照号), str(见证号), str(int(钉代))])
    return hashlib.sha256(载荷.encode("utf-8")).hexdigest()[:8]


def 世代摘要(卷号: str, 钉代: int, 指纹: str) -> str:
    return f"cow:{卷号}:世代{int(钉代)}:{指纹}"


def 样张规范字节(*, 快照号: str, 卷号: str, 钉代: int, 见证号: str, 世代摘要: str) -> bytes:
    """样张的规范字节（时钟无关）；分袋十六进制对拍的唯一基准。"""
    行 = [
        "COWBAY-层见样张/1",
        f"快照号={快照号}",
        f"卷号={卷号}",
        f"钉代={int(钉代)}",
        f"见证号={见证号}",
        f"世代摘要={世代摘要}",
    ]
    return ("\n".join(行) + "\n").encode("utf-8")


# ---------------------------------------------------------------------------
# 场景播种
# ---------------------------------------------------------------------------

def 播种卷(c: sqlite3.Connection, 卷号: str, 名: str | None = None, 水位: int = 3, 时: str | None = None) -> dict:
    ts = 时 or 现在()
    with _写事务(c):
        if not _取卷(c, 卷号):
            c.execute(
                "INSERT INTO 卷册(卷号,名,态,父快照,入册时) VALUES(?,?,?,?,?)",
                (卷号, 名 or 卷号, "源", "", ts),
            )
        c.execute(
            "INSERT INTO 卷世代(卷号,水位,升代次,更时) VALUES(?,?,0,?) "
            "ON CONFLICT(卷号) DO UPDATE SET 水位=excluded.水位, 更时=excluded.更时",
            (卷号, int(水位), ts),
        )
        c.execute(
            "INSERT INTO 水位账(账号,卷号,旧水位,新水位,改代号,态,时) VALUES(?,?,?,?,?,?,?)",
            (新号("水账"), 卷号, 0, int(水位), "", "播种", ts),
        )
    return {"卷号": 卷号, "水位": int(水位)}


# ---------------------------------------------------------------------------
# 飞行打快照：开飞即立见证、钉当前水位（升代前见证）
# ---------------------------------------------------------------------------

def 飞行开打(
    c: sqlite3.Connection,
    *,
    卷号: str = "卷甲",
    快照号: str | None = None,
    见证号: str | None = None,
    时: str | None = None,
) -> dict:
    ts = 时 or 现在()
    快照号 = 快照号 or 新号("F-飞层")
    见证号 = 见证号 or f"{见证前缀}-{uuid.uuid4().hex[:10]}"
    with _写事务(c):
        if not _取卷(c, 卷号):
            raise 层见拒绝("卷不存在", f"卷册无 {卷号}，禁止为未知卷开飞")
        if c.execute("SELECT 1 FROM 快照簿 WHERE 快照号=?", (快照号,)).fetchone():
            raise 层见拒绝("快照号重复", f"快照号 {快照号} 已存在")
        钉代 = _水位(c, 卷号)
        if 钉代 is None:
            钉代 = c.execute(
                "SELECT COALESCE(MAX(层代),0) FROM 快照簿 WHERE 源卷=?", (卷号,)
            ).fetchone()[0]
            c.execute(
                "INSERT INTO 卷世代(卷号,水位,升代次,更时) VALUES(?,?,0,?)",
                (卷号, int(钉代), ts),
            )
        指纹 = 见证指纹(卷号, 快照号, 见证号, 钉代)
        票 = 造世代字串(卷号, 快照号, 钉代, 见证号)
        # 快照簿先占飞行位（层摘要暂空，待飞行写落 cow层叠）
        c.execute(
            "INSERT INTO 快照簿(快照号,源卷,层代,态,引用数,摘要,打时) VALUES(?,?,?,?,?,?,?)",
            (快照号, 卷号, int(钉代), "飞行中", 0, "", ts),
        )
        # 见证册：飞行世代唯一权威，前缀「层见」
        c.execute(
            "INSERT INTO 层见册("
            "见证号,快照号,卷号,钉代,世代字串,见证指纹,态,半写标记,关联改代号,开时,封时"
            ") VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (见证号, 快照号, 卷号, int(钉代), 票, 指纹, "飞行中", "否", "", ts, ""),
        )
    return {
        "快照号": 快照号, "见证号": 见证号, "卷号": 卷号, "钉代": int(钉代),
        "世代字串": 票, "见证指纹": 指纹, "飞行占用": "是", "开时": ts,
    }


# ---------------------------------------------------------------------------
# 普通（非飞行）后续新打：按当前水位路由，可跟新代
# ---------------------------------------------------------------------------

def 普通打快照(
    c: sqlite3.Connection,
    *,
    卷号: str = "卷甲",
    快照号: str | None = None,
    层号: str | None = None,
    时: str | None = None,
) -> dict:
    ts = 时 or 现在()
    快照号 = 快照号 or 新号("快")
    层号 = 层号 or 新号("层")
    with _写事务(c):
        if not _取卷(c, 卷号):
            raise 层见拒绝("卷不存在", f"卷册无 {卷号}")
        代 = _水位(c, 卷号)
        if 代 is None:
            代 = c.execute(
                "SELECT COALESCE(MAX(层代),0)+1 FROM 快照簿 WHERE 源卷=?", (卷号,)
            ).fetchone()[0]
        指纹 = 见证指纹(卷号, 快照号, 层号, 代)
        摘要 = 世代摘要(卷号, 代, 指纹)
        父层 = ""
        上行 = c.execute(
            "SELECT 层号 FROM cow层叠 WHERE 快照号 IN "
            "(SELECT 快照号 FROM 快照簿 WHERE 源卷=? AND 态!='作废') "
            "ORDER BY 序 DESC LIMIT 1",
            (卷号,),
        ).fetchone()
        if 上行:
            父层 = 上行["层号"]
        序 = c.execute("SELECT COALESCE(MAX(序),0)+1 FROM cow层叠").fetchone()[0]
        c.execute(
            "INSERT INTO 快照簿(快照号,源卷,层代,态,引用数,摘要,打时) VALUES(?,?,?,?,?,?,?)",
            (快照号, 卷号, int(代), "活", 0, 摘要, ts),
        )
        # 普通层无飞行见证：飞行代投影留 NULL，见证号留空
        c.execute(
            "INSERT INTO cow层叠(层号,快照号,父层,序,摘要,落时,飞行代,见证号) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (层号, 快照号, 父层, 序, 摘要, ts, None, ""),
        )
    return {"快照号": 快照号, "层号": 层号, "卷号": 卷号, "层代": int(代), "摘要": 摘要}


# ---------------------------------------------------------------------------
# 升代路由：只抬水位；在飞条目凭见证钉旧代并写审计明细
# ---------------------------------------------------------------------------

def 升代(
    c: sqlite3.Connection,
    *,
    卷号: str = "卷甲",
    目标代: int | None = None,
    时: str | None = None,
) -> dict:
    ts = 时 or 现在()
    with _写事务(c):
        if not _取卷(c, 卷号):
            raise 层见拒绝("卷不存在", f"卷册无 {卷号}")
        前代 = _水位(c, 卷号)
        if 前代 is None:
            前代 = c.execute(
                "SELECT COALESCE(MAX(层代),0) FROM 快照簿 WHERE 源卷=?", (卷号,)
            ).fetchone()[0]
            c.execute(
                "INSERT INTO 卷世代(卷号,水位,升代次,更时) VALUES(?,?,0,?)",
                (卷号, int(前代), ts),
            )
        前代 = int(前代)
        if 目标代 is None:
            新代 = 前代 + 1
        else:
            新代 = int(目标代)
            if 新代 <= 前代:
                raise 层见拒绝("升代非法", f"目标世代 {新代} 不高于当前水位 {前代}")

        # 失败闭：存在「飞行中但无有效见证」的占用时，升代不得提交（无见证放行即错）
        无见证 = c.execute(
            """
            SELECT b.快照号 FROM 快照簿 b
            LEFT JOIN 层见册 w
              ON w.快照号 = b.快照号 AND w.态 = '飞行中'
            WHERE b.源卷 = ? AND b.态 = '飞行中' AND w.见证号 IS NULL
            """,
            (卷号,),
        ).fetchall()
        if 无见证:
            raise 层见拒绝(
                错码_见证空,
                "升代同窗存在无见证飞行快照：" + "、".join(r["快照号"] for r in 无见证),
            )

        飞行 = c.execute(
            "SELECT 见证号,快照号,钉代 FROM 层见册 WHERE 卷号=? AND 态='飞行中' ORDER BY 开时",
            (卷号,),
        ).fetchall()

        改代号 = 新号("改代")
        c.execute(
            "UPDATE 卷世代 SET 水位=?, 升代次=升代次+1, 更时=? WHERE 卷号=?",
            (新代, ts, 卷号),
        )
        c.execute(
            "INSERT INTO 改代账(改代号,卷号,前代,新代,抬升快照,钉住快照,路由说明,时) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (
                改代号, 卷号, 前代, 新代, "",
                "、".join(r["快照号"] for r in 飞行),
                "升代路由：水位抬至新代；在飞快照按层见钉代冻结（停旧代），"
                "未在飞行的后续新打按新水位路由（随新代）",
                ts,
            ),
        )
        for r in 飞行:
            c.execute(
                "INSERT INTO 改代明细(改代号,卷号,快照号,处置,世代,见证号,时) "
                "VALUES(?,?,?,?,?,?,?)",
                (改代号, 卷号, r["快照号"], "停旧代", int(r["钉代"]), r["见证号"], ts),
            )
        c.execute(
            "INSERT INTO 水位账(账号,卷号,旧水位,新水位,改代号,态,时) VALUES(?,?,?,?,?,?,?)",
            (新号("水账"), 卷号, 前代, 新代, 改代号, "已提交", ts),
        )

    return {
        "改代号": 改代号, "卷号": 卷号, "前代": 前代, "新代": 新代,
        "审计明细": [
            {"快照号": r["快照号"], "处置": "停旧代", "世代": int(r["钉代"]), "见证号": r["见证号"]}
            for r in 飞行
        ],
        "钉住快照": [r["快照号"] for r in 飞行],
    }


# ---------------------------------------------------------------------------
# 抽见证（故障注入 / 红队）：删除见证册行
# ---------------------------------------------------------------------------

def 抽见证(c: sqlite3.Connection, *, 快照号: str, 时: str | None = None) -> dict:
    row = _最新见证(c, 快照号)
    if row is None:
        raise 层见拒绝(错码_见证空, f"快照 {快照号} 本无层见见证可抽")
    with _写事务(c):
        c.execute("DELETE FROM 层见册 WHERE 见证号=?", (row["见证号"],))
    return {"快照号": 快照号, "抽走见证号": row["见证号"]}


# ---------------------------------------------------------------------------
# 飞行写：升代后抵达的层摘要落盘 —— 世代只认见证钉代，缺见证/缺票/串票整拒
# ---------------------------------------------------------------------------

def 飞行写(
    c: sqlite3.Connection,
    *,
    快照号: str,
    世代字串: str = "",
    见证号: str = "",
    时: str | None = None,
) -> dict:
    ts = 时 or 现在()
    with _写事务(c):
        快 = c.execute("SELECT * FROM 快照簿 WHERE 快照号=?", (快照号,)).fetchone()
        if 快 is None:
            raise 层见拒绝("快照不存在", f"快照 {快照号} 不存在，飞行写整拒")
        证 = _最新见证(c, 快照号)

        # 红线一：无在飞见证（被抽走 / 半写 / 从未立见）-> 固定错码，禁止按新代放行
        if 证 is None or 证["态"] != "飞行中":
            raise 层见拒绝(
                错码_见证空,
                f"飞行层见证空：快照 {快照号} 无在飞「层见」见证，"
                f"禁止按当前新代放行（固定错码 {错码_见证空}）",
            )
        # 红线二：飞行写回包缺见证世代字串 -> 整拒
        if not isinstance(世代字串, str) or not 世代字串.strip():
            raise 层见拒绝(
                错码_见证空,
                f"飞行写回包缺见证世代字串：快照 {快照号} 整拒（错码 {错码_见证空}）",
            )
        if 见证号 and 见证号 != 证["见证号"]:
            raise 层见拒绝(错码_字串非法, "回包见证号与层见册记录不符")

        # 红线三：票校验（手改 / 邻卷串票在此整拒）
        验世代字串(世代字串, 证["卷号"], 快照号, int(证["钉代"]), 证["见证号"])

        # 唯一权威裁决：层摘要世代 = 见证钉代（绝不读当前水位）
        钉代 = int(证["钉代"])
        指纹 = 证["见证指纹"] or 见证指纹(证["卷号"], 快照号, 证["见证号"], 钉代)
        摘要 = 世代摘要(证["卷号"], 钉代, 指纹)

        if c.execute("SELECT 1 FROM cow层叠 WHERE 快照号=?", (快照号,)).fetchone():
            raise 层见拒绝("飞行写重复", f"快照 {快照号} 已落 COW 层，不得重复飞行写")

        层号 = f"层-{hashlib.sha1((快照号 + 证['见证号']).encode('utf-8')).hexdigest()[:10]}"
        父层 = ""
        上行 = c.execute(
            "SELECT 层号 FROM cow层叠 WHERE 快照号 IN "
            "(SELECT 快照号 FROM 快照簿 WHERE 源卷=? AND 态!='作废') "
            "ORDER BY 序 DESC LIMIT 1",
            (证["卷号"],),
        ).fetchone()
        if 上行:
            父层 = 上行["层号"]
        序 = c.execute("SELECT COALESCE(MAX(序),0)+1 FROM cow层叠").fetchone()[0]

        c.execute(
            "INSERT INTO cow层叠(层号,快照号,父层,序,摘要,落时,飞行代,见证号) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (层号, 快照号, 父层, 序, 摘要, ts, 钉代, 证["见证号"]),
        )
        c.execute(
            "UPDATE 快照簿 SET 层代=?, 摘要=?, 态='活' WHERE 快照号=?",
            (钉代, 摘要, 快照号),
        )
        c.execute("UPDATE 层见册 SET 态='已封', 封时=? WHERE 见证号=?", (ts, 证["见证号"]))
        c.execute(
            "INSERT INTO 层见核账(核号,快照号,见证有无,世代摘要,飞行占用,错码,时) "
            "VALUES(?,?,?,?,?,?,?)",
            (新号("核"), 快照号, "有", 摘要, "否", "", ts),
        )
        当前水位 = _水位(c, 证["卷号"])

    return {
        "快照号": 快照号, "见证号": 证["见证号"], "卷号": 证["卷号"],
        "钉代": 钉代, "世代摘要": 摘要, "飞行代": 钉代,
        "当前水位": 当前水位, "错码": "",
    }


# ---------------------------------------------------------------------------
# 见证半写注入（夹具/崩溃模拟）与拉起恢复
# ---------------------------------------------------------------------------

def 注入半写见证(
    c: sqlite3.Connection,
    *,
    快照号: str,
    卷号: str,
    见证号: str,
    关联改代号: str = "",
    前代: int = 3,
    新代: int = 4,
    时: str | None = None,
) -> dict:
    ts = 时 or 现在()
    改代号 = 关联改代号 or 新号("改代")
    with _写事务(c):
        if not _取卷(c, 卷号):
            raise 层见拒绝("卷不存在", f"卷册无 {卷号}")
        c.execute(
            "INSERT OR IGNORE INTO 快照簿(快照号,源卷,层代,态,引用数,摘要,打时) VALUES(?,?,?,?,?,?,?)",
            (快照号, 卷号, int(新代), "飞行中", 0, "", ts),
        )
        c.execute(
            "INSERT OR REPLACE INTO 改代账(改代号,卷号,前代,新代,抬升快照,钉住快照,路由说明,时) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (改代号, 卷号, int(前代), int(新代), "", 快照号, "崩溃前升代已提交、飞行见证半写", ts),
        )
        c.execute(
            "INSERT INTO 水位账(账号,卷号,旧水位,新水位,改代号,态,时) VALUES(?,?,?,?,?,?,?)",
            (新号("水账"), 卷号, int(前代), int(新代), 改代号, "已提交", ts),
        )
        # 半写：见证行残留但票/指纹未落、态=半写、半写标记=是
        c.execute(
            "INSERT INTO 层见册("
            "见证号,快照号,卷号,钉代,世代字串,见证指纹,态,半写标记,关联改代号,开时,封时"
            ") VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (见证号, 快照号, 卷号, int(前代), "", "", "半写", "是", 改代号, ts, ""),
        )
    return {"注入见证": 见证号, "快照号": 快照号, "关联改代号": 改代号}


def 拉起恢复(c: sqlite3.Connection, *, 时: str | None = None) -> dict:
    """启动恢复：发现半写见证 -> 按关联改代账把卷水位退回升代前水位，半写见证置回滚。"""
    ts = 时 or 现在()
    报告: dict[str, Any] = {"回滚卷": [], "半写见证": [], "处理数": 0}
    with _写事务(c):
        半写 = c.execute(
            """
            SELECT * FROM 层见册
            WHERE 态='半写' OR 半写标记='是'
               OR (态='飞行中' AND (世代字串='' OR 见证指纹='' OR 钉代 IS NULL))
            """
        ).fetchall()
        for w in 半写:
            报告["半写见证"].append(w["见证号"])
            回退代: int | None = None
            if w["关联改代号"]:
                g = c.execute(
                    "SELECT 前代 FROM 改代账 WHERE 改代号=?", (w["关联改代号"],)
                ).fetchone()
                if g:
                    回退代 = int(g["前代"])
            if 回退代 is None:
                a = c.execute(
                    "SELECT 旧水位 FROM 水位账 WHERE 卷号=? ORDER BY 时 DESC, 账号 DESC LIMIT 1",
                    (w["卷号"],),
                ).fetchone()
                if a:
                    回退代 = int(a["旧水位"])
            当前 = _水位(c, w["卷号"])
            if 回退代 is not None and 当前 is not None and 当前 != 回退代:
                c.execute(
                    "UPDATE 卷世代 SET 水位=?, 更时=? WHERE 卷号=?",
                    (回退代, ts, w["卷号"]),
                )
                c.execute(
                    "INSERT INTO 水位账(账号,卷号,旧水位,新水位,改代号,态,时) VALUES(?,?,?,?,?,?,?)",
                    (新号("水账"), w["卷号"], 当前, 回退代, w["关联改代号"], "半写回滚", ts),
                )
                报告["回滚卷"].append({
                    "卷号": w["卷号"], "原水位": 当前, "退前水位": 回退代,
                    "半写见证": w["见证号"],
                })
            c.execute("UPDATE 层见册 SET 态='回滚', 封时=? WHERE 见证号=?", (ts, w["见证号"]))
            c.execute("UPDATE 快照簿 SET 态='回滚' WHERE 快照号=?", (w["快照号"],))
            报告["处理数"] += 1
    return 报告


# ---------------------------------------------------------------------------
# 读模型：层叠行（飞行代列 / 新代旁注分列）、核证四要素、三册同动
# ---------------------------------------------------------------------------

def 层叠行(c: sqlite3.Connection) -> list[dict]:
    rows = c.execute(
        """
        SELECT b.快照号, b.源卷 AS 卷号, b.层代 AS 簿层代, b.态 AS 快照态, b.打时,
               b.摘要 AS 簿摘要, l.层号, l.序, l.摘要 AS 层摘要, l.落时,
               l.飞行代 AS 层投影飞行代, l.见证号 AS 层见证号
        FROM 快照簿 b
        LEFT JOIN cow层叠 l ON l.快照号 = b.快照号
        ORDER BY b.打时 DESC, b.快照号 DESC
        """
    ).fetchall()
    出: list[dict] = []
    for r in rows:
        d = dict(r)
        w = _最新见证(c, r["快照号"])
        水位 = _水位(c, r["卷号"])
        d["当前水位"] = 水位
        if w is not None:
            d["见证号"] = w["见证号"]
            d["见证态"] = w["态"]
            d["世代字串"] = w["世代字串"]
            d["见证指纹"] = w["见证指纹"]
            d["飞行代"] = int(w["钉代"])  # 唯一权威：见证册钉代
            d["见证有无"] = "有"
            d["飞行占用"] = "是" if (w["态"] == "飞行中" or r["快照态"] == "飞行中") else "否"
        else:
            d["见证号"] = r["层见证号"] or ""
            d["见证态"] = ""
            d["世代字串"] = ""
            d["见证指纹"] = ""
            d["飞行代"] = None
            d["见证有无"] = "无"
            d["飞行占用"] = "是" if r["快照态"] == "飞行中" else "否"

        if r["层摘要"]:
            d["世代摘要"] = r["层摘要"]
        elif r["簿摘要"]:
            d["世代摘要"] = r["簿摘要"]
        elif w is not None and w["见证指纹"] and d["飞行代"] is not None:
            d["世代摘要"] = 世代摘要(r["卷号"], d["飞行代"], w["见证指纹"])
        else:
            d["世代摘要"] = ""

        # 新代旁注：与「飞行代」分列、只读；只陈述水位与处置，绝不回写飞行单元格
        if d["飞行代"] is not None and 水位 is not None and d["飞行代"] != 水位:
            d["新代旁注"] = f"新代{水位}｜本行停旧代{d['飞行代']}"
        elif d["飞行代"] is not None:
            d["新代旁注"] = f"新代{水位}｜飞行钉代与水位同代"
        elif int(r["簿层代"] or 0) == 水位:
            d["新代旁注"] = f"新代{水位}｜后续新打随新代"
        else:
            d["新代旁注"] = f"新代{水位}｜历史层代{r['簿层代']}"

        if d["飞行占用"] == "是" and d["见证有无"] == "无":
            d["错码"] = 错码_见证空
        elif w is not None and w["态"] == "半写":
            d["错码"] = 错码_见证空
        else:
            d["错码"] = ""
        出.append(d)
    return 出


def 三册同动(c: sqlite3.Connection) -> dict:
    簿 = {
        "快照总数": c.execute("SELECT COUNT(*) FROM 快照簿").fetchone()[0],
        "飞行中": c.execute("SELECT COUNT(*) FROM 快照簿 WHERE 态='飞行中'").fetchone()[0],
        "活与封印": c.execute("SELECT COUNT(*) FROM 快照簿 WHERE 态 IN ('活','封印')").fetchone()[0],
        "回滚": c.execute("SELECT COUNT(*) FROM 快照簿 WHERE 态='回滚'").fetchone()[0],
    }
    层 = {
        "层数": c.execute("SELECT COUNT(*) FROM cow层叠").fetchone()[0],
        "飞行钉层": c.execute("SELECT COUNT(*) FROM cow层叠 WHERE 飞行代 IS NOT NULL").fetchone()[0],
        "带见证链层": c.execute("SELECT COUNT(*) FROM cow层叠 WHERE 见证号<>''").fetchone()[0],
    }
    孤层 = c.execute(
        "SELECT COUNT(*) FROM cow层叠 l LEFT JOIN 快照簿 b ON b.快照号=l.快照号 "
        "WHERE b.快照号 IS NULL"
    ).fetchone()[0]
    钉不一致 = c.execute(
        "SELECT COUNT(*) FROM cow层叠 l JOIN 层见册 w ON w.见证号=l.见证号 "
        "WHERE l.飞行代 IS NOT NULL AND l.飞行代<>w.钉代"
    ).fetchone()[0]
    飞行无见证 = c.execute(
        """
        SELECT COUNT(*) FROM 快照簿 b
        LEFT JOIN 层见册 w ON w.快照号=b.快照号 AND w.态='飞行中'
        WHERE b.态='飞行中' AND w.见证号 IS NULL
        """
    ).fetchone()[0]
    影卷核 = 影卷栈.影卷核(c)
    return {
        "快照簿": 簿,
        "COW层叠": 层,
        "影卷核": 影卷核,
        "完整性": {
            "孤层": 孤层, "钉代不一致": 钉不一致, "飞行无见证": 飞行无见证,
        },
        "同动一致": int(孤层) == 0 and int(钉不一致) == 0 and int(飞行无见证) == 0,
    }


def 核证(c: sqlite3.Connection, 快照号: str | None = None) -> dict:
    行 = 层叠行(c)
    if 快照号 is not None:
        行 = [r for r in 行 if r["快照号"] == 快照号]
    核证表 = [
        {
            "快照号": r["快照号"],
            "卷号": r["卷号"],
            "见证有无": r["见证有无"],
            "见证号": r["见证号"],
            "世代摘要": r["世代摘要"],
            "飞行占用": r["飞行占用"],
            "飞行代": r["飞行代"],
            "当前水位": r["当前水位"],
            "新代旁注": r["新代旁注"],
            "错码": r["错码"],
            "快照态": r["快照态"],
        }
        for r in 行
    ]
    return {"核证": 核证表, "三册同动": 三册同动(c)}


def 状态(c: sqlite3.Connection) -> dict:
    return {
        "架构抉择": 架构抉择,
        "见证前缀": 见证前缀,
        "卷世代": [dict(r) for r in c.execute("SELECT * FROM 卷世代 ORDER BY 卷号")],
        "层见册": [dict(r) for r in c.execute("SELECT * FROM 层见册 ORDER BY 开时 DESC, 见证号 DESC")],
        "改代账": [dict(r) for r in c.execute("SELECT * FROM 改代账 ORDER BY 时 DESC")],
        "改代明细": [dict(r) for r in c.execute("SELECT * FROM 改代明细 ORDER BY 时 DESC")],
        "层叠行": 层叠行(c),
        "核证": 核证(c)["核证"],
        "三册同动": 三册同动(c),
    }


def 样张(c: sqlite3.Connection, 快照号: str) -> dict:
    核 = 核证(c, 快照号)["核证"]
    if not 核:
        raise 层见拒绝("快照不存在", f"快照 {快照号} 不存在，样张按快照号过滤无果")
    r = 核[0]
    钉代 = r["飞行代"] if r["飞行代"] is not None else r["当前水位"]
    字节 = 样张规范字节(
        快照号=r["快照号"], 卷号=r["卷号"], 钉代=钉代 or 0,
        见证号=r.get("见证号") or "", 世代摘要=r.get("世代摘要") or "",
    )
    return {
        "快照号": r["快照号"], "钉代": 钉代, "hex": 字节.hex(),
        "文本": 字节.decode("utf-8"), "字节数": len(字节),
    }


def assert_飞行层摘要冻结(c: sqlite3.Connection, 快照号: str, 期望代: int | None = None) -> dict:
    """验收断言例程：飞行层摘要必须钉死升代前见证世代，禁止跟新代漂。"""
    r = next((x for x in 层叠行(c) if x["快照号"] == 快照号), None)
    if r is None:
        raise AssertionError(f"assert_飞行层摘要冻结：快照 {快照号} 不在快照簿")
    if r["见证有无"] != "有" or r["飞行代"] is None:
        raise AssertionError(
            f"assert_飞行层摘要冻结：{快照号} 缺层见见证钉代，"
            f"无见证按新代放行即错（固定错码 {错码_见证空}）"
        )
    冻结代 = int(r["飞行代"])
    if 期望代 is not None and 冻结代 != int(期望代):
        raise AssertionError(f"assert_飞行层摘要冻结：{快照号} 钉代 {冻结代} != 期望 {期望代}")
    摘要 = r["世代摘要"]
    if f"世代{冻结代}" not in 摘要:
        raise AssertionError(f"assert_飞行层摘要冻结：{快照号} 层摘要 {摘要!r} 未钉世代{冻结代}")
    if r["当前水位"] is not None and 冻结代 != int(r["当前水位"]) and f"世代{r['当前水位']}" in 摘要:
        raise AssertionError(
            f"assert_飞行层摘要冻结：{快照号} 层摘要跟新代漂到 {r['当前水位']}（应为 {冻结代}）"
        )
    return {
        "快照号": 快照号, "冻结世代": 冻结代, "当前水位": r["当前水位"],
        "层摘要": 摘要, "见证指纹": r["见证指纹"],
    }


# ---------------------------------------------------------------------------
# 夹具引擎：fixtures/cow_epoch_*.json 既可被脚本驱动，也可被 pytest 驱动
# ---------------------------------------------------------------------------

def _夹具路径(夹具名: str, 预置目录: str | Path | None = None) -> Path:
    name = str(夹具名)
    if not name.endswith(".json"):
        name = f"{name}.json"
    name = Path(name).name  # 防目录穿越
    if not name.startswith("cow_epoch_"):
        raise 层见拒绝("夹具名非法", f"只允许 cow_epoch_* 夹具：{name}")
    base = Path(预置目录) if 预置目录 else Path(__file__).resolve().parents[4] / "fixtures"
    return base / name


def 载入启动种子(c: sqlite3.Connection, 夹具名: str = "cow_epoch_frozen", 预置目录: str | Path | None = None) -> dict:
    """只装载应用启动种子：卷水位 + F-飞层 飞行开飞（停在升代前 3），不跑升代/飞写。"""
    data = json.loads(_夹具路径(夹具名, 预置目录).read_text(encoding="utf-8"))
    steps = data.get("启动种子")
    if not steps:
        steps = [{"动": "播种卷", **v} for v in data.get("卷", [])]
        steps += [s for s in data.get("步骤", []) if s.get("动") == "开打"][:1]
    return _跑步骤序列(c, steps)


def 跑夹具文件(c: sqlite3.Connection, 路径: str | Path) -> dict:
    data = json.loads(Path(路径).read_text(encoding="utf-8"))
    return 跑夹具(c, data)


def 跑夹具(c: sqlite3.Connection, 夹具: dict) -> dict:
    场景列表 = 夹具.get("场景") or [夹具]
    报告 = {
        "夹具": 夹具.get("夹具", ""), "标题": 夹具.get("标题", ""),
        "架构": 架构抉择, "场景": [], "步骤结果": [], "断言结果": [], "通过": True,
    }
    for 场景 in 场景列表:
        sr = _跑单场景(c, 场景)
        报告["场景"].append(sr)
        报告["步骤结果"].extend(sr["步骤结果"])
        报告["断言结果"].extend(sr["断言结果"])
        if not sr["通过"]:
            报告["通过"] = False
    return 报告


def _跑步骤序列(c: sqlite3.Connection, steps: list[dict], ctx: dict | None = None) -> dict:
    ctx = ctx or {"拒绝记录": [], "恢复报告": None}
    结果 = []
    for step in steps:
        sr = _执行动作(c, step, ctx)
        结果.append(sr)
        if sr.get("拒绝错码"):
            ctx["拒绝记录"].append({"快照号": step.get("快照号"), "错码": sr["拒绝错码"]})
    return {"步骤结果": 结果, "上下文": ctx}


def _跑单场景(c: sqlite3.Connection, 场景: dict) -> dict:
    ctx: dict[str, Any] = {"拒绝记录": [], "恢复报告": None}
    步骤结果: list[dict] = []
    断言结果: list[dict] = []
    通过 = True

    for v in 场景.get("卷", []):
        播种卷(
            c, 卷号=v["卷号"], 名=v.get("名"),
            水位=int(v.get("水位", 3)), 时=场景.get("固定时"),
        )

    for step in 场景.get("步骤", []):
        sr = _执行动作(c, step, ctx)
        步骤结果.append(sr)
        if sr.get("动") == "核对":
            a = sr["断言"]
            断言结果.append({
                "断言": a.get("查"), "快照号": a.get("快照号", ""),
                "通过": sr["通过"], "实际": sr["实际"],
                "期望": a.get("等于", a.get("包含", a.get("错码", a.get("见证有无", a.get("飞行占用"))))),
                "说明": a.get("说明", ""), "位置": "步骤内即时核对",
            })
            if not sr["通过"]:
                通过 = False
        if sr.get("拒绝错码"):
            ctx["拒绝记录"].append({"快照号": step.get("快照号"), "错码": sr["拒绝错码"]})
            if step.get("预期拒绝") and step["预期拒绝"] != sr["拒绝错码"]:
                通过 = False
                断言结果.append({
                    "断言": "预期拒绝匹配", "通过": False,
                    "实际": sr["拒绝错码"], "期望": step["预期拒绝"],
                    "说明": step.get("说明", ""),
                })

    for a in 场景.get("断言", []):
        ok, 实际 = _查断言(c, a, ctx)
        断言结果.append({
            "断言": a.get("查"), "快照号": a.get("快照号", ""),
            "通过": bool(ok), "实际": 实际,
            "期望": a.get("等于", a.get("包含", a.get("错码", a.get("见证有无", a.get("飞行占用"))))),
            "说明": a.get("说明", ""),
        })
        if not ok:
            通过 = False

    return {
        "场景名": 场景.get("场景名", 场景.get("夹具", "")),
        "通过": 通过, "步骤结果": 步骤结果, "断言结果": 断言结果,
        "恢复报告": ctx.get("恢复报告"),
    }


def _执行动作(c: sqlite3.Connection, step: dict, ctx: dict) -> dict:
    动 = step.get("动")
    if 动 == "播种卷":
        return {"动": 动, "结果": 播种卷(
            c, 卷号=step["卷号"], 名=step.get("名"),
            水位=int(step.get("水位", 3)), 时=step.get("时"),
        )}
    if 动 == "开打":
        return {"动": 动, "结果": 飞行开打(
            c, 卷号=step.get("卷号", "卷甲"), 快照号=step.get("快照号"),
            见证号=step.get("见证号"), 时=step.get("时"),
        )}
    if 动 == "升代":
        return {"动": 动, "结果": 升代(
            c, 卷号=step.get("卷号", "卷甲"), 目标代=step.get("目标代"), 时=step.get("时"),
        )}
    if 动 == "普通打":
        return {"动": 动, "结果": 普通打快照(
            c, 卷号=step.get("卷号", "卷甲"), 快照号=step.get("快照号"),
            层号=step.get("层号"), 时=step.get("时"),
        )}
    if 动 == "抽见证":
        return {"动": 动, "结果": 抽见证(c, 快照号=step["快照号"], 时=step.get("时"))}
    if 动 == "飞写":
        票 = step.get("世代字串")
        if 票 is None:
            if step.get("票来自"):
                src = _最新见证(c, step["票来自"])
                票 = src["世代字串"] if src is not None else ""
            elif step.get("篡改"):
                w = _最新见证(c, step["快照号"])
                票 = w["世代字串"] if w is not None else ""
                for old, new in step["篡改"].get("替换", []):
                    票 = (票 or "").replace(old, new)
            else:
                w = _最新见证(c, step["快照号"])
                票 = w["世代字串"] if w is not None else ""
        try:
            res = 飞行写(
                c, 快照号=step["快照号"], 世代字串=票 or "",
                见证号=step.get("见证号", ""), 时=step.get("时"),
            )
            return {"动": 动, "结果": res}
        except 层见拒绝 as e:
            if step.get("预期拒绝"):
                return {
                    "动": 动, "拒绝错码": e.错码, "拒绝消息": str(e),
                    "预期": step["预期拒绝"],
                }
            raise
    if 动 == "核证":
        return {"动": 动, "结果": 核证(c, step.get("快照号"))}
    if 动 == "核对":
        # 即时断言：在步骤流的当前位置立即核对（如两次拒写后、合法落层前查层行不存在）
        ok, 实际 = _查断言(c, step["断言"], ctx)
        return {"动": 动, "通过": bool(ok), "实际": 实际, "断言": step["断言"]}
    if 动 == "注入半写见证":
        res = 注入半写见证(
            c, 快照号=step["快照号"], 卷号=step["卷号"], 见证号=step["见证号"],
            关联改代号=step.get("关联改代号", ""), 前代=int(step.get("前代", 3)),
            新代=int(step.get("新代", 4)), 时=step.get("时"),
        )
        return {"动": 动, "结果": res}
    if 动 == "拉起恢复":
        rep = 拉起恢复(c, 时=step.get("时"))
        ctx["恢复报告"] = rep
        return {"动": 动, "结果": rep}
    raise ValueError(f"未知夹具动作：{动!r}")


def _查断言(c: sqlite3.Connection, a: dict, ctx: dict) -> tuple[bool, Any]:
    查 = a.get("查")
    if 查 == "水位":
        r = c.execute("SELECT 水位 FROM 卷世代 WHERE 卷号=?", (a["卷号"],)).fetchone()
        return (r is not None and int(r["水位"]) == int(a["等于"])), (r["水位"] if r else None)
    if 查 == "快照世代":
        r = c.execute("SELECT 层代 FROM 快照簿 WHERE 快照号=?", (a["快照号"],)).fetchone()
        return (r is not None and int(r["层代"]) == int(a["等于"])), (r["层代"] if r else None)
    if 查 == "见证钉代":
        w = _最新见证(c, a["快照号"])
        return (w is not None and int(w["钉代"]) == int(a["等于"])), (w["钉代"] if w else None)
    if 查 == "见证态":
        w = _最新见证(c, a["快照号"])
        return (w is not None and w["态"] == a["等于"]), (w["态"] if w else None)
    if 查 == "层摘要含":
        r = c.execute("SELECT 摘要 FROM cow层叠 WHERE 快照号=?", (a["快照号"],)).fetchone()
        s = r["摘要"] if r else ""
        return (a["包含"] in s), s
    if 查 == "层飞行代":
        r = c.execute("SELECT 飞行代 FROM cow层叠 WHERE 快照号=?", (a["快照号"],)).fetchone()
        ok = r is not None and r["飞行代"] is not None and int(r["飞行代"]) == int(a["等于"])
        return ok, (r["飞行代"] if r else None)
    if 查 == "层行存在":
        n = c.execute("SELECT COUNT(*) AS n FROM cow层叠 WHERE 快照号=?", (a["快照号"],)).fetchone()["n"]
        return n >= 1, n
    if 查 == "层行不存在":
        n = c.execute("SELECT COUNT(*) AS n FROM cow层叠 WHERE 快照号=?", (a["快照号"],)).fetchone()["n"]
        return n == 0, n
    if 查 == "核证":
        rows = 核证(c, a["快照号"])["核证"]
        r = rows[0] if rows else None
        if r is None:
            return False, None
        实际 = {k: r.get(k) for k in ("见证有无", "飞行占用", "错码") if k in a}
        ok = all(r.get(k) == v for k, v in 实际.items())
        return ok, 实际
    if 查 == "拒绝错码":
        recs = [r for r in ctx["拒绝记录"] if r["快照号"] == a["快照号"]]
        return (bool(recs) and recs[-1]["错码"] == a["等于"]), (recs[-1]["错码"] if recs else None)
    if 查 == "审计停旧":
        rows = c.execute(
            "SELECT * FROM 改代明细 WHERE 快照号=? AND 处置='停旧代'", (a["快照号"],)
        ).fetchall()
        w = _最新见证(c, a["快照号"])
        ok = len(rows) > 0 and all(w is None or int(r["世代"]) == int(w["钉代"]) for r in rows)
        return ok, [dict(r) for r in rows]
    if 查 == "恢复报告":
        rep = ctx.get("恢复报告") or {}
        hit = [x for x in rep.get("回滚卷", []) if x["卷号"] == a["卷号"]]
        ok = (
            bool(hit)
            and int(hit[0]["退前水位"]) == int(a["退前水位"])
            and a["含半写见证"] in rep.get("半写见证", [])
        )
        return ok, rep
    raise ValueError(f"未知断言类型：{查!r}")
