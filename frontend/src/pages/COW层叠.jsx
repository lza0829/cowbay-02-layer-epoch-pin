import React, { useEffect, useMemo, useRef, useState } from "react";
import { get, post } from "../api.js";

function 摘错(e) {
  const m = String(e?.message || e || "未知错误");
  try {
    const j = JSON.parse(m);
    if (j?.detail?.错码) return `整拒｜${j.detail.错码}：${j.detail.错误 || ""}`;
    if (j?.错码) return `整拒｜${j.错码}：${j.错误 || ""}`;
    if (j?.detail && typeof j.detail === "string") return j.detail;
  } catch {
    /* 非 JSON 错误体，原样展示 */
  }
  return m;
}

function 徽({ 文, 类 }) {
  return <span className={`徽 ${类 || ""}`}>{文}</span>;
}

export default function COW层叠() {
  const [态, set态] = useState(null);
  const [选中, set选中] = useState("F-飞层");
  const [卷号, set卷号] = useState("卷甲");
  const [错, set错] = useState("");
  const [提示, set提示] = useState("");
  const [忙, set忙] = useState(false);
  const [审计, set审计] = useState(null);
  const [恢复, set恢复] = useState(null);
  const [夹具报, set夹具报] = useState(null);

  const 刷 = async (保选中 = true) => {
    set错("");
    const d = await get("/层叠世代/状态");
    set态(d);
    if (!保选中 || !d.层叠行?.some((r) => r.快照号 === 选中)) {
      const 首 = d.层叠行?.find((r) => r.快照号 === "F-飞层") || d.层叠行?.[0];
      if (首) set选中(首.快照号);
    }
    return d;
  };

  useEffect(() => {
    刷(false).catch((e) => set错(摘错(e)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const 跑 = async (fn, 成功文) => {
    set忙(true);
    set错("");
    set提示("");
    try {
      const r = await fn();
      await 刷();
      if (成功文) set提示(typeof 成功文 === "function" ? 成功文(r) : 成功文);
      return r;
    } catch (e) {
      set错(摘错(e));
    } finally {
      set忙(false);
    }
  };

  const 行 = useMemo(() => 态?.层叠行 || [], [态]);
  const 选行 = useMemo(() => 行.find((r) => r.快照号 === 选中) || null, [行, 选中]);
  // 抽见证后服务端行里的票会随见证册消失；页面留住该行最后一张层见票，
  // 使「抽见证 → 飞行写」红队手势仍可在页内发起（后端按见证空整拒）。
  const 票袋 = useRef({});
  useEffect(() => {
    if (选行?.世代字串) {
      票袋.current[选行.快照号] = { 世代字串: 选行.世代字串, 见证号: 选行.见证号 || "" };
    }
  }, [选行?.快照号, 选行?.世代字串, 选行?.见证号]);
  const 卷选项 = useMemo(() => {
    const s = new Set(["卷甲", "卷乙"]);
    (态?.卷世代 || []).forEach((v) => s.add(v.卷号));
    return [...s];
  }, [态]);
  const 同动 = 态?.三册同动;

  const 下载链接 = 选行
    ? `/api/层叠世代/样张?快照号=${encodeURIComponent(选行.快照号)}&下载=1`
    : "#";

  return (
    <div className="卡 世代卡">
      <h2>COW层叠 · 层叠世代钉</h2>
      <p>
        架构 <b>见证册侧</b>（唯一权威）：飞行开打即立「层见」见证钉死升代前水位；
        升代只抬水位与未在飞行的后续新打，<b>飞行代列与新代旁注分列只读</b>，
        抽见证 / 缺票 / 串票 / 手改世代字串一律整拒，固定错码「飞行层见证空」。
      </p>

      {错 && <p className="错 大错">{错}</p>}
      {提示 && <p className="提示">{提示}</p>}

      <div className="钮行">
        <button onClick={() => 刷().catch((e) => set错(摘错(e)))} disabled={忙}>刷新</button>
        <button
          onClick={() => {
            set审计(null); set恢复(null); set夹具报(null);
            跑(async () => {
              // 种子里的 F 是主键开打：必须先清台再重栽（与 pytest/冒烟同序）
              await post("/演示清台", {});
              return post("/层叠世代/载入启动种子", { 夹具: "cow_epoch_frozen" });
            }, "已清台并重栽冻结种子：卷甲水位3，F-飞层 飞行持「层见-F飞层」钉3");
          }}
          disabled={忙}
        >
          重栽 F-飞层 冻结种子（先清台）
        </button>
        <label className="卷选">
          升代卷
          <select value={卷号} onChange={(e) => set卷号(e.target.value)} disabled={忙}>
            {卷选项.map((v) => <option key={v} value={v}>{v}</option>)}
          </select>
        </label>
        <button
          className="主"
          disabled={忙}
          onClick={() => 跑(
            () => post("/层叠世代/升代", { 卷号 }),
            (r) => `升代路由完成：${r.卷号} 水位 ${r.前代}→${r.新代}；停旧代快照：${
              r.审计明细.filter((d) => d.处置 === "停旧代").map((d) => `${d.快照号}@${d.世代}`).join("、") || "无"
            }`,
          ).then((r) => r && set审计(r))}
        >
          升代 {态?.卷世代?.find((v) => v.卷号 === 卷号)?.水位 ?? "?"} → +1
        </button>
        <button
          onClick={() => 跑(() => post("/层叠世代/拉起恢复", {}),
            (r) => `拉起恢复完成：处理半写见证 ${r.处理数} 条，回滚卷 ${r.回滚卷.length} 个`)}
          disabled={忙}
        >
          见证半写拉起恢复
        </button>
        <button
          onClick={() => {
            set审计(null); set恢复(null);
            跑(async () => {
              // 夹具按干净库语义自包含运行：先清台，避免上一轮抽见证的失败态被其升代步失败闭拦下
              await post("/演示清台", {});
              const r = await post("/层叠世代/载入夹具", { 夹具: "cow_epoch_drift" });
              set夹具报(r.报告);
              return r;
            }, (r) => `drift 夹具执行${r.报告.通过 ? "全断言通过（漂移已被整拒）" : "存在失败"}；表内 D-抽见证 同屏挂「飞行层见证空」`);
          }}
          disabled={忙}
        >
          跑抽见证漂移夹具（清台后）
        </button>
        <button
          onClick={() => {
            set审计(null); set恢复(null);
            跑(async () => {
              await post("/演示清台", {});
              const r = await post("/层叠世代/载入夹具", { 夹具: "cow_epoch_frozen" });
              set夹具报(r.报告);
              return r;
            }, (r) => r.报告.通过
              ? "完整冻结夹具全断言通过：F-飞层 停旧代3，S-后续新打 随新代4（分列可见）"
              : "冻结夹具存在失败，见下方报告");
          }}
          disabled={忙}
        >
          跑完整冻结夹具（F停3/S随4）
        </button>
      </div>

      <div className="联调步">
        <b>联调收口：</b>
        ① 点 <code>F-飞层</code> 行 →「抽见证（漂移注入）」→「飞行写（持旧票重试）」应红屏报
        <code> 飞行层见证空</code>（核证表同行「见证有无=无 / 错码」同屏）；② 点「重栽 F-飞层 冻结种子（先清台）」
        →「升代」→ 再点 <code>F-飞层</code> 行，<b>飞行代列必须停旧值 3</b>，新代旁注显示水位 4，
        再点「飞行写落层」绿落世代 3。升代按钮禁用态只跟忙态，与见证有无解耦。
      </div>

      {审计 && (
        <div className="审计框">
          <h3>升代审计（改代号 {审计.改代号}）</h3>
          <p>
            {审计.卷号}：前代 <b>{审计.前代}</b> → 新代 <b>{审计.新代}</b>。
            审计点出停旧代的快照：
          </p>
          <div className="审计条">
            {审计.审计明细.length === 0 && <span className="空">本次升代窗口无在飞快照。</span>}
            {审计.审计明细.map((d) => (
              <span key={d.快照号} className="审计chip 停">
                {d.快照号} 停旧代 <b>{d.世代}</b>
                <span className="层见号">{d.见证号}</span>
              </span>
            ))}
          </div>
        </div>
      )}

      {恢复 && (
        <div className="审计框">
          <h3>半写恢复报告</h3>
          <pre className="票">{JSON.stringify(恢复, null, 2)}</pre>
        </div>
      )}

      {态?.改代明细?.length > 0 && (
        <div className="审计框">
          <h3>改代审计账（持久化 · 审计须点出哪条快照停旧代）</h3>
          <div className="表壳">
            <table>
              <thead>
                <tr><th>改代号</th><th>卷</th><th>快照号</th><th>处置</th><th>世代</th><th>层见见证</th><th>审计时（仅台账）</th></tr>
              </thead>
              <tbody>
                {态.改代明细.map((d) => (
                  <tr key={`${d.改代号}-${d.快照号}`} className={d.处置 === "停旧代" ? "错行" : ""}>
                    <td>{d.改代号}</td>
                    <td>{d.卷号}</td>
                    <td className="快照格">{d.快照号}</td>
                    <td>
                      {d.处置 === "停旧代"
                        ? <徽 文="停旧代" 类="徽错" />
                        : <span>{d.处置}</span>}
                    </td>
                    <td><b className={d.处置 === "停旧代" ? "旧代数" : ""}>{d.世代}</b></td>
                    <td>{d.见证号 ? <span className="层见号">{d.见证号}</span> : <span className="次">—</span>}</td>
                    <td className="次">{d.时}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <h3 className="表题">快照 / COW层叠 世代列（飞行代 · 新代旁注 分列只读）</h3>
      <div className="表壳 世代表壳">
        <table className="世代表">
          <thead>
            <tr>
              <th>快照号</th>
              <th>卷</th>
              <th>世代摘要（层摘要栏）</th>
              <th className="只读头">飞行代<br /><small>（钉死旧值·只读）</small></th>
              <th className="只读头">新代旁注<br /><small>（水位侧注·只读）</small></th>
              <th>层见见证</th>
              <th>见证有无</th>
              <th>飞行占用</th>
              <th>错码</th>
            </tr>
          </thead>
          <tbody>
            {行.map((r) => (
              <tr
                key={r.快照号}
                className={r.快照号 === 选中 ? "选中" : ""}
                onClick={() => set选中(r.快照号)}
                tabIndex={0}
              >
                <td className="快照格">{r.快照号}</td>
                <td>{r.卷号}</td>
                <td className="摘要格" title={r.世代摘要}>{r.世代摘要 || "（飞行未写）"}</td>
                <td className="只读格 飞行代格">
                  {r.飞行代 === null || r.飞行代 === undefined
                    ? <span className="次">—</span>
                    : <b className={r.飞行代 !== r.当前水位 ? "旧代数" : ""}>{r.飞行代}</b>}
                </td>
                <td className="只读格 旁注格">{r.新代旁注}</td>
                <td className="见证格">
                  {r.见证号 ? <span className="层见号">{r.见证号}</span> : <span className="次">无</span>}
                </td>
                <td>
                  {r.见证有无 === "有"
                    ? <徽 文="有" 类="徽有" />
                    : <徽 文="无" 类="徽无" />}
                </td>
                <td>
                  {r.飞行占用 === "是"
                    ? <徽 文="飞行中" 类="徽飞" />
                    : <span className="次">否</span>}
                </td>
                <td>{r.错码 ? <徽 文={r.错码} 类="徽错" /> : <span className="次">—</span>}</td>
              </tr>
            ))}
            {!行.length && <tr><td colSpan={9} className="空">暂无行，可点「载入 F-飞层 冻结种子」。</td></tr>}
          </tbody>
        </table>
      </div>

      {选行 && (
        <div className="详情卡">
          <h3>选中行核证 · {选行.快照号}</h3>
          <div className="格 核证格">
            <div className="项"><span>快照号</span><b>{选行.快照号}</b></div>
            <div className="项"><span>见证有无</span><b>{选行.见证有无} {选行.见证号 ? `(${选行.见证号})` : ""}</b></div>
            <div className="项"><span>世代摘要</span><b className="摘要b">{选行.世代摘要 || "（飞行未写）"}</b></div>
            <div className="项"><span>飞行占用</span><b>{选行.飞行占用}</b></div>
            <div className="项"><span>飞行代（停旧值）</span><b className="旧代数">{选行.飞行代 ?? "—"}</b></div>
            <div className="项"><span>当前新代水位</span><b>{选行.当前水位 ?? "—"}</b></div>
            <div className="项"><span>错码（同屏）</span><b className={选行.错码 ? "错码b" : ""}>{选行.错码 || "无"}</b></div>
          </div>
          {选行.世代字串 && (
            <details className="票折叠">
              <summary>层见世代字串（手改即整拒）</summary>
              <pre className="票">{选行.世代字串}</pre>
            </details>
          )}
          <div className="钮行">
            {选行.飞行占用 === "是" && (
              <button
                className="主"
                disabled={忙}
                onClick={() => 跑(() => {
                  const 袋票 = 票袋.current[选行.快照号] || {};
                  return post("/层叠世代/飞行写", {
                    快照号: 选行.快照号,
                    世代字串: 选行.世代字串 || 袋票.世代字串 || "",
                    见证号: 选行.见证号 || 袋票.见证号 || "",
                  });
                }, (r) => `飞行写落层：${r.快照号} 层摘要钉世代 ${r.钉代}（未跟新代 ${r.当前水位}）`)}
              >
                {选行.见证有无 === "有" ? "飞行写落层（用层见票）" : "飞行写（持旧票重试·应整拒）"}
              </button>
            )}
            {选行.见证有无 === "有" && (
              <button
                disabled={忙}
                onClick={() => 跑(() => post("/层叠世代/抽见证", { 快照号: 选行.快照号 }),
                  `已抽走 ${选行.快照号} 的层见见证；点左侧「飞行写（持旧票重试）」必须以「飞行层见证空」整拒`)}
              >
                抽见证（漂移注入）
              </button>
            )}
            <a
              className={`下载钮 ${忙 ? "钮禁用" : ""}`}
              href={忙 ? undefined : 下载链接}
              aria-disabled={忙}
              onClick={(e) => { if (忙) e.preventDefault(); }}
            >
              下载该行样张 .hex（按快照号过滤）
            </a>
          </div>
        </div>
      )}

      <h3 className="表题">核证 · 快照簿 / COW层叠 / 影卷核 同动</h3>
      {同动 && (
        <>
          <div className="格">
            <div className="项"><span>三册同动</span><b className={同动.同动一致 ? "绿字" : "错码b"}>{同动.同动一致 ? "一致" : "不一致"}</b></div>
            <div className="项"><span>快照簿</span><b>{JSON.stringify(同动.快照簿)}</b></div>
            <div className="项"><span>COW层叠</span><b>{JSON.stringify(同动.COW层叠)}</b></div>
            <div className="项"><span>完整性</span><b>{JSON.stringify(同动.完整性)}</b></div>
            <div className="项"><span>影卷核核对位</span><b>{同动.影卷核.核对位}</b></div>
          </div>
          <div className="表壳">
            <table>
              <thead>
                <tr><th>快照号</th><th>见证有无</th><th>世代摘要</th><th>飞行占用</th><th>错码</th></tr>
              </thead>
              <tbody>
                {态.核证.map((r) => (
                  <tr key={r.快照号} className={r.错码 ? "错行" : ""}>
                    <td>{r.快照号}</td>
                    <td>{r.见证有无}</td>
                    <td className="摘要格">{r.世代摘要 || "—"}</td>
                    <td>{r.飞行占用}</td>
                    <td>{r.错码 || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      {夹具报 && (
        <div className="审计框">
          <h3>drift 夹具报告（{夹具报.夹具}）{夹具报.通过 ? " ✅ 全过" : " ❌ 有失败"}</h3>
          <pre className="票">{JSON.stringify(夹具报.断言结果, null, 2)}</pre>
        </div>
      )}
    </div>
  );
}
