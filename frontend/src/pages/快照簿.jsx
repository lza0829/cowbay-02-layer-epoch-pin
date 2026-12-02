import React, { useEffect, useState } from "react";
import { get, post } from "../api.js";
import Table from "../Table.jsx";

export default function 快照簿() {
  const [rows, setRows] = useState([]);
  const [错, set错] = useState("");
  const 刷 = async () => {
    set错("");
    setRows(await get("/快照簿"));
  };
  useEffect(() => {
    刷().catch((e) => set错(String(e)));
  }, []);
  const 强删首条 = async () => {
    if (!rows[0]) return;
    try {
      set错("");
      await post("/强删快照", { 快照号: rows[0].快照号 });
      await 刷();
    } catch (e) {
      set错(String(e));
    }
  };
  return (
    <div className="卡">
      <h2>快照簿</h2>
      <p>仍被克隆引用时强删应失败并写删账。</p>
      {错 && <p className="错">{错}</p>}
      <div className="钮行">
        <button onClick={() => 刷().catch((e) => set错(String(e)))}>刷新</button>
        <button onClick={强删首条}>强删首行快照</button>
      </div>
      <Table rows={rows} />
    </div>
  );
}
