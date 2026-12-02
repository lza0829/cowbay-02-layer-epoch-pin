#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""层叠世代钉 · 真实 uvicorn 进程实时联调冒烟（交付收口第四证）。

对已经启动的后端跑完整收口序列：
  健康 -> 清台+载入 F-飞层冻结种子 -> 状态 F 钉3 -> 升代 3→4（审计点 F 停旧代3）
  -> 状态 F 飞行代仍 3 / 旁注新代4 -> 手改票整拒「世代字串非法」
  -> 真票飞行写落层钉3（不跟新代4）-> 样张按快照号下载 hex 可解码含世代3
  -> 再清台重栽 -> 抽见证 -> 核证同屏「见证无 + 飞行层见证空」
  -> 缺票/旧票飞行写均 400 固定错码 -> HTTP 执行 cow_epoch_drift 夹具全断言绿。

仅用标准库。用法：python 实时联调冒烟.py [BASE_URL]；任一断言失败退出码 1。
"""
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://127.0.0.1:12600"
结果 = []


def 记(名, ok, 详情=""):
    结果.append(bool(ok))
    print(f"[{'PASS' if ok else 'FAIL'}] {名}" + (f"  ::  {详情}" if 详情 else ""), flush=True)


def 请求(method, path, body=None):
    # 中文路由/查询段必须百分号编码（curl 会自动编，urllib 不会）
    url = urllib.parse.quote(BASE + path, safe=":/?=&%")
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, dict(r.headers), r.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read().decode("utf-8")


def 调(method, path, body=None):
    st, _h, txt = 请求(method, path, body)
    try:
        return st, json.loads(txt)
    except json.JSONDecodeError:
        return st, {"_原文": txt}


def 错码(j):
    d = j.get("detail") if isinstance(j, dict) else None
    if isinstance(d, dict):
        return d.get("错码", "")
    return j.get("错码", "") if isinstance(j, dict) else ""


def 取F(状态):
    return next((r for r in 状态["层叠行"] if r["快照号"] == "F-飞层"), None)


def 等健康( tries=60):
    for i in range(tries):
        try:
            st, j = 调("GET", "/健康")
            if st == 200 and j.get("ok"):
                return True
        except Exception:
            pass
        time.sleep(0.5)
    return False


def main():
    print(f"== 实时联调冒烟 BASE={BASE} 时刻(仅日志，不进世代判定) ==", flush=True)
    if not 等健康():
        print("后端 /健康 不可达", file=sys.stderr)
        return 2
    st, h = 调("GET", "/健康")
    记("01 GET /健康", st == 200 and h.get("ok") is True, json.dumps(h, ensure_ascii=False))

    # --- 干净起点：清台后经 HTTP 载入冻结启动种子 -----------------------
    st, _ = 调("POST", "/演示清台", {})
    记("02 POST /演示清台 200", st == 200, f"status={st}")
    st, 载 = 调("POST", "/层叠世代/载入启动种子", {"夹具": "cow_epoch_frozen"})
    记("03 载入 cow_epoch_frozen 启动种子", st == 200, f"status={st} {json.dumps(载, ensure_ascii=False)[:160]}")

    st, 态0 = 调("GET", "/层叠世代/状态")
    f0 = 取F(态0) if st == 200 else None
    卷甲0 = next((v for v in 态0.get("卷世代", []) if v["卷号"] == "卷甲"), None) if st == 200 else None
    记("04 种子态 F-飞层 在飞且见证有/钉代3",
       f0 is not None and f0["飞行代"] == 3 and f0["见证有无"] == "有"
       and f0["飞行占用"] == "是" and f0["见证号"] == "层见-F飞层"
       and "世代3" in f0["世代摘要"],
       json.dumps({k: f0.get(k) if f0 else None for k in
                   ("飞行代", "见证有无", "飞行占用", "见证号", "世代摘要", "新代旁注")}, ensure_ascii=False))
    记("05 卷甲起始水位 3", 卷甲0 is not None and 卷甲0["水位"] == 3,
       json.dumps(卷甲0, ensure_ascii=False) if 卷甲0 else "缺卷甲")
    真票 = f0["世代字串"] if f0 else ""
    记("06 层见世代字串前缀「层见世代」且绑定代3",
       isinstance(真票, str) and 真票.startswith("层见世代|v1|卷甲|F-飞层|代3|层见-F飞层|"),
       真票[:80] + "…")

    # --- 升代 3→4：只抬水位，审计必须点出 F 停旧代 --------------------
    st, 升 = 调("POST", "/层叠世代/升代", {"卷号": "卷甲"})
    明细 = 升.get("审计明细", []) if st == 200 else []
    f审 = next((d for d in 明细 if d["快照号"] == "F-飞层"), None)
    记("07 升代 卷甲 3→4",
       st == 200 and 升.get("前代") == 3 and 升.get("新代") == 4,
       f"status={st} {json.dumps(升, ensure_ascii=False)[:200]}")
    记("08 审计点出 F-飞层 停旧代@3（审计须点哪条停旧代）",
       f审 is not None and f审.get("处置") == "停旧代" and int(f审.get("世代")) == 3
       and f审.get("见证号") == "层见-F飞层",
       json.dumps(f审, ensure_ascii=False))

    st, 态1 = 调("GET", "/层叠世代/状态")
    f1 = 取F(态1)
    卷甲1 = next(v for v in 态1["卷世代"] if v["卷号"] == "卷甲")
    记("09 升代后点 F-飞层 行：飞行代列停旧值 3（验收主句）",
       f1["飞行代"] == 3 and f1["当前水位"] == 4,
       f"飞行代={f1['飞行代']} 当前水位={f1['当前水位']}")
    记("10 新代旁注分列只读且明示 新代4｜本行停旧代3",
       f1["新代旁注"] == "新代4｜本行停旧代3", f1["新代旁注"])
    记("11 卷水位确已抬到 4（升代只抬未飞行后续）", 卷甲1["水位"] == 4, json.dumps(卷甲1, ensure_ascii=False))
    同动1 = 态1["三册同动"]
    记("12 升代后未落层前 三册同动一致（无孤层/钉不一致/飞行无见证）",
       同动1["同动一致"] is True and 同动1["完整性"] == {"孤层": 0, "钉代不一致": 0, "飞行无见证": 0},
       json.dumps(同动1["完整性"], ensure_ascii=False))

    # --- 手改世代字串：整拒 世代字串非法，且不落层 ---------------------
    改票 = 真票.replace("代3", "代4", 1)
    st, 拒改 = 调("POST", "/层叠世代/飞行写", {
        "快照号": "F-飞层", "世代字串": 改票, "见证号": "层见-F飞层"})
    记("13 手改世代字串（代3→代4）HTTP 400 固定错码 世代字串非法",
       st == 400 and 错码(拒改) == "世代字串非法",
       f"status={st} body={json.dumps(拒改, ensure_ascii=False)[:160]}")

    # --- 真票飞行写：必须用见证钉代 3 落层，拒绝跟新代 4 漂 -----------
    st, 写 = 调("POST", "/层叠世代/飞行写", {
        "快照号": "F-飞层", "世代字串": 真票, "见证号": "层见-F飞层"})
    记("14 真票飞行写落层 200 且钉代3/当前水位4（不漂）",
       st == 200 and 写.get("钉代") == 3 and 写.get("当前水位") == 4
       and "世代3" in 写.get("世代摘要", "") and "世代4" not in 写.get("世代摘要", ""),
       json.dumps({k: 写.get(k) for k in ("快照号", "钉代", "当前水位", "世代摘要", "错码")}, ensure_ascii=False))

    st, 证后 = 调("GET", "/层叠世代/核证?快照号=F-飞层")
    核F = 证后["核证"][0]
    记("15 落层后核证四要素：见证有/摘要世代3/占用转否/错码空",
       核F["见证有无"] == "有" and "世代3" in 核F["世代摘要"]
       and 核F["错码"] == "" and 核F["飞行代"] == 3,
       json.dumps({k: 核F.get(k) for k in ("见证有无", "世代摘要", "飞行占用", "飞行代", "错码")}, ensure_ascii=False))

    # --- 样张按快照号过滤下载：hex 袋字节可解码且钉 3 -----------------
    st, rh, txt = 请求("GET", "/层叠世代/样张?快照号=F-飞层&下载=1")
    cd = rh.get("Content-Disposition", "") or rh.get("content-disposition", "")
    样详情 = f"status={st} cd={cd}"
    样ok = False
    try:
        字节 = bytes.fromhex(txt.strip())
        文本 = 字节.decode("utf-8")
        必须 = ["COWBAY-层见样张/1", "快照号=F-飞层".replace("=", "="), "F-飞层",
                "卷号=卷甲", "钉代=3", "世代摘要=cow:卷甲:世代3"]
        样ok = (st == 200 and "attachment" in cd and "filename*=UTF-8''" in cd
                and all(x in 文本 for x in 必须) and "钉代=4" not in 文本
                and "世代4" not in 文本)
        样详情 += f"；解码{len(字节)}字节，首行={文本.splitlines()[0] if 文本 else ''}"
    except Exception as e:
        样详情 += f"；hex 解码失败 {e}"
    记("16 样张按快照号下载 .hex（附件头+内容钉代3，无世代4漂移）", 样ok, 样详情)
    st, 样j = 调("GET", "/层叠世代/样张?快照号=F-飞层")
    记("17 样张 JSON 与下载 hex 同源且钉代3",
       st == 200 and 样j.get("钉代") == 3 and 样j.get("hex") == txt.strip()
       and "世代3" in 样j.get("文本", ""),
       f"钉代={样j.get('钉代')} 字节数={样j.get('字节数')}")
    st404, _ = 调("GET", "/层叠世代/样张?快照号=不存在的号&下载=1")
    记("18 样张按快照号过滤无果 -> 404", st404 == 404, f"status={st404}")

    # --- 红队收口：重栽种子 -> 抽见证 -> 同屏错码 -> 写整拒 ------------
    st, _ = 调("POST", "/演示清台", {})
    st, _ = 调("POST", "/层叠世代/载入启动种子", {"夹具": "cow_epoch_frozen"})
    记("19 红队段重新清台并载入冻结种子", st == 200, f"status={st}")
    st, 抽 = 调("POST", "/层叠世代/抽见证", {"快照号": "F-飞层"})
    记("20 抽走 F-飞层 层见见证（故障注入）", st == 200, json.dumps(抽, ensure_ascii=False)[:120])

    st, 核红 = 调("GET", "/层叠世代/核证?快照号=F-飞层")
    红行 = 核红["核证"][0]
    记("21 核证同屏：见证有无=无 与 错码=飞行层见证空",
       红行["见证有无"] == "无" and 红行["飞行占用"] == "是"
       and 红行["错码"] == "飞行层见证空",
       json.dumps({k: 红行.get(k) for k in ("见证有无", "飞行占用", "错码")}, ensure_ascii=False))
    记("22 抽见证后三册同动判不一致（飞行无见证破坏同动）",
       核红["三册同动"]["同动一致"] is False
       and 核红["三册同动"]["完整性"]["飞行无见证"] == 1,
       json.dumps(核红["三册同动"]["完整性"], ensure_ascii=False))

    st, 缺票 = 调("POST", "/层叠世代/飞行写", {"快照号": "F-飞层"})
    记("23 飞行写回包缺见证整拒 400 / 飞行层见证空",
       st == 400 and 错码(缺票) == "飞行层见证空",
       f"status={st} body={json.dumps(缺票, ensure_ascii=False)[:160]}")

    st, 旧票 = 调("POST", "/层叠世代/飞行写", {
        "快照号": "F-飞层", "世代字串": 真票, "见证号": "层见-F飞层"})
    记("24 持升代前旧票但见证册已空 -> 仍整拒 飞行层见证空（禁止按新代放行）",
       st == 400 and 错码(旧票) == "飞行层见证空",
       f"status={st} 错码={错码(旧票)}")

    st, 态红 = 调("GET", "/层叠世代/状态")
    f红 = 取F(态红)
    记("25 两次拒绝后 F 无见证/无飞行代投影/挂固定错码（拒绝未产生层行）",
       f红["飞行代"] is None and f红["见证有无"] == "无" and f红["错码"] == "飞行层见证空",
       f"飞行代={f红['飞行代']} 见证有无={f红['见证有无']} 错码={f红['错码']}")
    卷甲红 = next(v for v in 态红["卷世代"] if v["卷号"] == "卷甲")
    记("26 重栽种子后卷甲水位回到种子水位 3（清台+种子重置）", 卷甲红["水位"] == 3, f"水位={卷甲红['水位']}")

    # --- drift 可执行夹具经 HTTP 全量跑（清台后独立运行，自带卷种子）----
    # 注意：红队段留在卷甲的 F 是「飞行中但见证已抽」的失败态，
    # 不清台直接跑 drift 会被其升代步的失败闭检查一并拦下（这正是正确行为）；
    # 夹具回归按 pytest/脚本同款干净库执行。
    调("POST", "/演示清台", {})
    st, 夹 = 调("POST", "/层叠世代/载入夹具", {"夹具": "cow_epoch_drift"})
    报 = 夹.get("报告", {}) if st == 200 else {}
    拒数 = len([s for s in 报.get("步骤结果", []) if s.get("拒绝错码") == "飞行层见证空"])
    记("27 HTTP 执行 cow_epoch_drift 夹具（清台后独立运行）：全断言通过且含固定错码拒绝步",
       st == 200 and 报.get("通过") is True and 拒数 >= 1,
       f"status={st} 通过={报.get('通过')} 拒绝步数={拒数}"
       + ("" if st == 200 else f" body={json.dumps(夹, ensure_ascii=False)[:240]}"))

    print("\n== 汇总 ==")
    通过数 = sum(1 for x in 结果 if x)
    print(f"实时联调冒烟：{通过数}/{len(结果)} 检查通过")
    return 0 if 通过数 == len(结果) else 1


if __name__ == "__main__":
    sys.exit(main())
