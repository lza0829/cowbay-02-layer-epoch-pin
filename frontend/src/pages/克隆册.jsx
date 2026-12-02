import React, { useEffect, useState } from "react";
import { get, post } from "../api.js";
import Table from "../Table.jsx";

export default function 克隆册() {
  const [rows, setRows] = useState([]);
  const [快照, set快照] = useState([]);
  const [错, set错] = useState("");
  const 刷 = async () => {
    set错("");
    setRows(await get("/克隆册"));
    set快照(await get("/快照簿"));
  };
  useEffect(() => {
    刷().catch((e) => set错(String(e)));
  }, []);
  const 克隆 = async () => {
    const 活 = 快照.find((x) => x.态 === "活" || x.态 === "封印");
    if (!活) {
      set错("无可用快照");
      return;
    }
    try {
      set错("");
      await post("/自快照克隆", { 快照号: 活.快照号 });
      await 刷();
    } catch (e) {
      set错(String(e));
    }
  };
  return (
    <div className="卡">
      <h2>克隆册</h2>
      <p>自最新可用快照启克隆卷。</p>
      {错 && <p className="错">{错}</p>}
      <div className="钮行">
        <button className="主" onClick={克隆}>自快照克隆</button>
        <button onClick={() => 刷().catch((e) => set错(String(e)))}>刷新</button>
      </div>
      <Table rows={rows} />
    </div>
  );
}
