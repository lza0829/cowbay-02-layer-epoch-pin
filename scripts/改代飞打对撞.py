#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""改代飞打对撞（cowbay 层叠世代钉 交付脚本）。

一条命令完成联调收口：
  1. 逐个执行 fixtures/cow_epoch_*.json 可执行夹具（冻结 / 抽见证漂移 /
     升代瞬间抵达 / 见证半写回滚 / 邻卷串票 / 飞打交错），断言全过；
  2. 分袋产出十六进制样张：
       bags/飞行冻结袋/  —— F-飞层 开飞见证 / 升代后飞行写 / 核证重读 / 跨run复算
       bags/升代对照袋/  —— 后续新打随新代、世代账 3→4、漂移反例(代4，禁止)
     并做十六进制对拍：冻结袋跨检查点/跨 run 必须逐字节一致，且与漂移反例不同；
  3. 核证同屏打印：快照号 / 见证有无 / 世代摘要 / 飞行占用 / 错码；
  4. --并发 可选真线程改代×飞打对撞（BEGIN IMMEDIATE 串行化 + 锁重试，失败闭）。

退出码：全部通过 0，否则 1。也可被 pytest 以 `运行对撞(...)` 直接调用。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]          # /workspace
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

from app.modules import 层叠世代钉 as 钉  # noqa: E402

夹具顺序 = [
    "cow_epoch_frozen.json",
    "cow_epoch_drift.json",
    "cow_epoch_升代瞬间抵达.json",
    "cow_epoch_见证半写回滚.json",
    "cow_epoch_邻卷串票.json",
    "cow_epoch_飞打交错.json",
]


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------

def 开库(path: Path) -> sqlite3.Connection:
    c = sqlite3.connect(str(path), timeout=15.0)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA busy_timeout = 15000")
    钉.初始化(c)
    return c


def 锁重试(fn, 次数: int = 40):
    for i in range(次数):
        try:
            return fn()
        except sqlite3.OperationalError as e:
            if "locked" in str(e).lower() or "busy" in str(e).lower():
                time.sleep(0.05)
                continue
            raise
    raise RuntimeError("写锁重试耗尽")


def 写hex(目录: Path, 文件名: str, hex文本: str) -> Path:
    目录.mkdir(parents=True, exist_ok=True)
    p = 目录 / 文件名
    p.write_text(hex文本.strip() + "\n", encoding="utf-8")
    return p


def 写袋清单(袋目录: Path) -> dict:
    文件 = {}
    for p in sorted(袋目录.glob("*.hex")):
        b = p.read_bytes()
        文件[p.name] = {"sha256": hashlib.sha256(b).hexdigest(), "字节": len(b)}
    清单 = {"袋": 袋目录.name, "文件数": len(文件), "文件": 文件}
    (袋目录 / "袋清单.json").write_text(
        json.dumps(清单, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return 清单


def 显示宽(s: str) -> int:
    return sum(2 if ord(ch) > 0x2E7F else 1 for ch in str(s))


def 对齐表(行: list[dict], 列: list[tuple[str, str]]) -> str:
    """列 = (字段名, 表头)；按中文显示宽度补空格。"""
    头 = [h for _, h in 列]
    宽 = [显示宽(h) for h in 头]
    for r in 行:
        for i, (k, _) in enumerate(列):
            宽[i] = max(宽[i], 显示宽(r.get(k, "")))
    def 格(v: str, w: int) -> str:
        return str(v) + " " * max(0, w - 显示宽(v))
    线 = "+" + "+".join("-" * (w + 2) for w in 宽) + "+"
    out = [线, "| " + " | ".join(格(h, 宽[i]) for i, (_, h) in enumerate(列)) + " |", 线]
    for r in 行:
        out.append("| " + " | ".join(格(r.get(k, ""), 宽[i]) for i, (k, _) in enumerate(列)) + " |")
    out.append(线)
    return "\n".join(out)


def 核证同屏(标签: str, 核证行: list[dict]) -> str:
    表行 = [
        {
            "快照号": r["快照号"],
            "见证有无": r["见证有无"],
            "世代摘要": r["世代摘要"][:46],
            "飞行占用": r["飞行占用"],
            "错码": r["错码"] or "—",
        }
        for r in 核证行
    ]
    txt = f"\n【核证同屏 · {标签}】快照号 / 见证有无 / 世代摘要 / 飞行占用 / 错码\n"
    txt += 对齐表(表行, [
        ("快照号", "快照号"), ("见证有无", "见证有无"), ("世代摘要", "世代摘要"),
        ("飞行占用", "飞行占用"), ("错码", "错码"),
    ])
    return txt


# ---------------------------------------------------------------------------
# 分袋生产 + 十六进制对拍
# ---------------------------------------------------------------------------

def 生产分袋(袋根: Path, 夹具目录: Path) -> tuple[list[dict], dict]:
    冻结袋 = 袋根 / "飞行冻结袋"
    对照袋 = 袋根 / "升代对照袋"
    冻结袋.mkdir(parents=True, exist_ok=True)
    对照袋.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="cow_epoch_袋库_"))
    checks: list[dict] = []

    # ---- A 库：cow_epoch_frozen 主场景，捕获三个检查点 ----
    cA = 开库(Path(work) / "frozen_A.db")
    钉.播种卷(cA, "卷甲", "业务数据甲", 水位=3, 时="2026-12-02T08:00:00Z")
    钉.播种卷(cA, "卷乙", "日志卷乙", 水位=3, 时="2026-12-02T08:00:00Z")
    开F = 钉.飞行开打(
        cA, 卷号="卷甲", 快照号="F-飞层", 见证号="层见-F飞层", 时="2026-12-02T08:01:00Z",
    )
    h_开飞 = 钉.样张(cA, "F-飞层")["hex"]
    写hex(冻结袋, "F-飞层.1_开飞见证.hex", h_开飞)

    钉.升代(cA, 卷号="卷甲", 时="2026-12-02T08:02:00Z")
    钉.普通打快照(
        cA, 卷号="卷甲", 快照号="S-后续新打", 层号="层-S后续新打", 时="2026-12-02T08:03:00Z",
    )
    钉.飞行写(
        cA, 快照号="F-飞层", 世代字串=开F["世代字串"], 时="2026-12-02T08:04:00Z",
    )
    h_飞写 = 钉.样张(cA, "F-飞层")["hex"]
    写hex(冻结袋, "F-飞层.2_升代后飞行写.hex", h_飞写)
    h_重读 = 钉.样张(cA, "F-飞层")["hex"]
    写hex(冻结袋, "F-飞层.3_核证重读.hex", h_重读)

    checks.append({"项": "F-飞层 开飞见证 hex == 升代后飞行写 hex（冻结不漂）", "通过": h_开飞 == h_飞写})
    checks.append({"项": "F-飞层 飞行写 hex == 核证重读 hex", "通过": h_飞写 == h_重读})

    h_S = 钉.样张(cA, "S-后续新打")["hex"]
    写hex(对照袋, "S-后续新打.随新代4.hex", h_S)
    checks.append({
        "项": "升代对照袋 S-后续新打 样张文本含 世代4（后续可跟新代）",
        "通过": "世代4" in bytes.fromhex(h_S).decode("utf-8"),
    })

    # 世代账 3→4 规范十六进制（剔除随机改代号，保留确定性字段）
    账A = cA.execute(
        "SELECT 卷号,前代,新代,钉住快照,时 FROM 改代账 WHERE 卷号='卷甲' ORDER BY 时 DESC LIMIT 1"
    ).fetchone()
    账文A = "|".join(f"{k}={账A[k]}" for k in 账A.keys())
    h_账A = ("COWBAY-世代账/1\n" + 账文A + "\n").encode("utf-8").hex()
    写hex(对照袋, "卷甲.世代账_3to4.hex", h_账A)

    冻结核证 = 钉.核证(cA)["核证"]
    cA.close()

    # ---- B 库：整夹具重跑（固定 ID/时钟），跨 run 复算对拍 ----
    cB = 开库(Path(work) / "frozen_B.db")
    repF = 钉.跑夹具文件(cB, 夹具目录 / "cow_epoch_frozen.json")
    h_重跑 = 钉.样张(cB, "F-飞层")["hex"]
    写hex(冻结袋, "F-飞层.4_跨run复算.hex", h_重跑)
    checks.append({"项": "F-飞层 跨 run 复算 hex 逐字节一致", "通过": h_飞写 == h_重跑})

    账B = cB.execute(
        "SELECT 卷号,前代,新代,钉住快照,时 FROM 改代账 WHERE 卷号='卷甲' ORDER BY 时 DESC LIMIT 1"
    ).fetchone()
    账文B = "|".join(f"{k}={账B[k]}" for k in 账B.keys())
    h_账B = ("COWBAY-世代账/1\n" + 账文B + "\n").encode("utf-8").hex()
    checks.append({"项": "卷甲 世代账 3→4 跨 run hex 一致", "通过": h_账A == h_账B})
    cB.close()

    # ---- 漂移反例（无见证按新代 4 放行的错误样张）：必须与冻结袋不同 ----
    漂字节 = 钉.样张规范字节(
        快照号="F-飞层", 卷号="卷甲", 钉代=4, 见证号="层见-F飞层",
        世代摘要=钉.世代摘要("卷甲", 4, 开F["见证指纹"]),
    )
    h_漂 = 漂字节.hex()
    写hex(对照袋, "F-飞层.漂移反例_代4_禁止.hex", h_漂)
    checks.append({"项": "冻结 F(代3) hex ≠ 漂移反例(代4) hex（漂移即红）", "通过": h_飞写 != h_漂})

    # ---- 交错夹具样本分入两袋 ----
    cI = 开库(Path(work) / "interleave.db")
    repI = 钉.跑夹具文件(cI, 夹具目录 / "cow_epoch_飞打交错.json")
    交错样本 = [
        ("I-F飞行", 冻结袋, "I-F飞行.冻结代3.hex"),
        ("I-S后续", 对照袋, "I-S后续.随新代4.hex"),
        ("I-G新飞", 对照袋, "I-G新飞.钉新代4.hex"),
        ("I-S2后续", 对照袋, "I-S2后续.随新代4.hex"),
    ]
    for 号, 袋, 名 in 交错样本:
        写hex(袋, 名, 钉.样张(cI, 号)["hex"])
    h_IF = 钉.样张(cI, "I-F飞行")["hex"]
    文本IF = bytes.fromhex(h_IF).decode("utf-8")
    checks.append({"项": "交错场景 I-F飞行 样张钉代3 且摘要含世代3",
                   "通过": "钉代=3" in 文本IF and "世代3" in 文本IF})
    checks.append({"项": "cow_epoch_frozen 夹具断言全过", "通过": bool(repF["通过"])})
    checks.append({"项": "cow_epoch_飞打交错 夹具断言全过", "通过": bool(repI["通过"])})
    cI.close()

    清单冻结 = 写袋清单(冻结袋)
    清单对照 = 写袋清单(对照袋)
    return checks, {
        "飞行冻结袋": str(冻结袋), "升代对照袋": str(对照袋),
        "冻结袋清单": 清单冻结, "对照袋清单": 清单对照,
        "冻结核证": 冻结核证,
        "工作库目录": work,
    }


# ---------------------------------------------------------------------------
# 全夹具执行 + 漂移核证同屏
# ---------------------------------------------------------------------------

def 跑全部夹具(夹具目录: Path) -> tuple[list[dict], list[dict]]:
    work = Path(tempfile.mkdtemp(prefix="cow_epoch_夹具_"))
    报告 = []
    漂移核证: list[dict] = []
    for fn in 夹具顺序:
        p = 夹具目录 / fn
        c = 开库(Path(work) / (fn.replace(".json", ".db")))
        rep = 钉.跑夹具文件(c, p)
        失败 = [a for a in rep["断言结果"] if not a["通过"]]
        报告.append({
            "夹具": fn, "通过": bool(rep["通过"]),
            "断言数": len(rep["断言结果"]), "失败断言": 失败,
        })
        if fn == "cow_epoch_drift.json":
            漂移核证 = 钉.核证(c)["核证"]
        c.close()
    return 报告, 漂移核证


# ---------------------------------------------------------------------------
# 真线程对撞（可选）
# ---------------------------------------------------------------------------

def 并发对撞() -> dict:
    work = Path(tempfile.mkdtemp(prefix="cow_epoch_并发_"))
    db = Path(work) / "collide.db"
    c0 = 开库(db)
    钉.播种卷(c0, "卷甲", "业务数据甲", 水位=3, 时="2026-12-02T14:00:00Z")
    c0.close()

    异常: list[str] = []
    明细: list[tuple[str, int]] = []
    锁 = threading.Lock()

    def 升代线程():
        conn = sqlite3.connect(str(db), timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=15000")
        try:
            for _ in range(3):
                锁重试(lambda: 钉.升代(conn, 卷号="卷甲", 时="2026-12-02T14:0" + str(_) + ":00Z"))
                time.sleep(0.02)
        except Exception as e:  # noqa: BLE001
            异常.append(f"升代线程:{e!r}")
        finally:
            conn.close()

    def 飞打线程(t: int):
        conn = sqlite3.connect(str(db), timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=15000")
        try:
            for i in range(3):
                号 = f"CC-F{t}-{i}"
                证 = f"层见-CC-F{t}-{i}"
                开 = 锁重试(lambda: 钉.飞行开打(conn, 卷号="卷甲", 快照号=号, 见证号=证))
                锁重试(lambda: 钉.飞行写(conn, 快照号=号, 世代字串=开["世代字串"]))
                with 锁:
                    明细.append((号, int(开["钉代"])))
        except Exception as e:  # noqa: BLE001
            异常.append(f"飞打线程{t}:{e!r}")
        finally:
            conn.close()

    线程s = [threading.Thread(target=升代线程)] + [
        threading.Thread(target=飞打线程, args=(t,)) for t in range(4)
    ]
    for t in 线程s:
        t.start()
    for t in 线程s:
        t.join(timeout=120)

    cq = sqlite3.connect(str(db), timeout=15.0)
    cq.row_factory = sqlite3.Row
    核验失败 = []
    for 号, pin in 明细:
        row = cq.execute("SELECT 飞行代,摘要 FROM cow层叠 WHERE 快照号=?", (号,)).fetchone()
        if row is None or int(row["飞行代"]) != pin or f"世代{pin}" not in row["摘要"]:
            核验失败.append({"快照号": 号, "钉代": pin, "层行": dict(row) if row else None})
        w = cq.execute("SELECT 态 FROM 层见册 WHERE 见证号=?", (f"层见-{号}",)).fetchone()
        if w is None or w["态"] != "已封":
            核验失败.append({"快照号": 号, "见证态": dict(w) if w else None})
    飞行无见证 = cq.execute(
        """SELECT COUNT(*) FROM 快照簿 b LEFT JOIN 层见册 w
           ON w.快照号=b.快照号 AND w.态='飞行中'
           WHERE b.态='飞行中' AND w.见证号 IS NULL"""
    ).fetchone()[0]
    cq.close()
    return {
        "升代线程": 1, "飞打线程": 4, "飞行条目": len(明细),
        "异常": 异常, "落层核验失败": 核验失败, "残留飞行无见证": int(飞行无见证),
        "通过": not 异常 and not 核验失败 and int(飞行无见证) == 0 and len(明细) == 12,
    }


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------

def 运行对撞(袋根: str | Path | None = None, 夹具目录: str | Path | None = None,
             并发: bool = False) -> dict:
    袋根 = Path(袋根) if 袋根 else ROOT / "bags"
    夹具目录 = Path(夹具目录) if 夹具目录 else ROOT / "fixtures"
    袋根.mkdir(parents=True, exist_ok=True)

    夹具报告, 漂移核证 = 跑全部夹具(夹具目录)
    checks, 袋信息 = 生产分袋(袋根, 夹具目录)

    # 冻结场景核证同屏（取生产 A 库的核证已在袋信息内）
    核证文本 = 核证同屏("cow_epoch_frozen · F-飞层冻结链路", 袋信息["冻结核证"])
    漂移文本 = 核证同屏("cow_epoch_drift · 抽见证漂移（错码同屏）", 漂移核证)
    print(核证文本)
    print(漂移文本)

    并发报告 = 并发对撞() if 并发 else None
    全部通过 = (
        all(f["通过"] for f in 夹具报告)
        and all(c["通过"] for c in checks)
        and (并发报告 is None or 并发报告["通过"])
    )
    报告 = {
        "全部通过": bool(全部通过),
        "架构抉择": 钉.架构抉择,
        "错码_飞行层见证空": 钉.错码_见证空,
        "错码_世代字串非法": 钉.错码_字串非法,
        "夹具报告": 夹具报告,
        "十六进制对拍": checks,
        "袋": {k: v for k, v in 袋信息.items() if k in ("飞行冻结袋", "升代对照袋")},
        "袋清单": {"飞行冻结袋": 袋信息["冻结袋清单"], "升代对照袋": 袋信息["对照袋清单"]},
        "核证同屏_冻结": 袋信息["冻结核证"],
        "核证同屏_漂移": 漂移核证,
        "并发对撞": 并发报告,
    }
    (袋根 / "对拍报告.json").write_text(
        json.dumps(报告, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    print("\n=== 夹具执行 ===")
    for f in 夹具报告:
        print(("PASS" if f["通过"] else "FAIL"), f["夹具"], f"断言 {f['断言数']}")
        for a in f["失败断言"]:
            print("   ✗", a.get("断言"), a.get("快照号"), "实际=", a.get("实际"), "期望=", a.get("期望"))
    print("\n=== 十六进制对拍（分袋） ===")
    for c in checks:
        print(("PASS" if c["通过"] else "FAIL"), c["项"])
    if 并发报告:
        print("\n=== 真线程对撞 ===")
        print(json.dumps(并发报告, ensure_ascii=False, indent=2))
    print(f"\n袋目录：{袋根 / '飞行冻结袋'} ｜ {袋根 / '升代对照袋'}")
    print(f"对拍报告：{袋根 / '对拍报告.json'}")
    print("总结：", "全部通过 ✅" if 全部通过 else "存在失败 ❌")
    return 报告


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="改代飞打对撞：层叠世代钉夹具/分袋/十六进制对拍")
    ap.add_argument("--袋根", default=str(ROOT / "bags"))
    ap.add_argument("--夹具目录", default=str(ROOT / "fixtures"))
    ap.add_argument("--并发", action="store_true", help="追加真线程改代×飞打对撞")
    args = ap.parse_args(argv)
    报告 = 运行对撞(袋根=args.袋根, 夹具目录=args.夹具目录, 并发=args.并发)
    return 0 if 报告["全部通过"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
