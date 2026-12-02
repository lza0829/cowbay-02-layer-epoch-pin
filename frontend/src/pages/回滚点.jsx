import React, { useEffect, useState } from "react";
import { get, post } from "../api.js";
import Table from "../Table.jsx";

export default function 回滚点() {
  const [rows, setRows] = useState([]);
  const [错, set错] = useState("");
  const 刷 = async () => {
    set错("");
    setRows(await get("/回滚点"));
  };
  useEffect(() => {
    刷().catch((e) => set错(String(e)));
  }, []);
  const 封印 = async () => {
    try {
      set错("");
      const snaps = await get("/快照簿");
      const 快 = snaps[0];
      if (!快) throw new Error("无快照");
      await post("/封印回滚点", { 卷号: 快.源卷, 目标快照: 快.快照号 });
      await 刷();
    } catch (e) {
      set错(String(e));
    }
  };
  return (
    <div className="卡">
      <h2>回滚点</h2>
      <p>封印后目标快照进入封印态。</p>
      {错 && <p className="错">{错}</p>}
      <div className="钮行">
        <button className="主" onClick={封印}>封印回滚点</button>
        <button onClick={() => 刷().catch((e) => set错(String(e)))}>刷新</button>
      </div>
      <Table rows={rows} />
    </div>
  );
}
