import React, { useEffect, useState } from "react";
import { get } from "../api.js";
import Table from "../Table.jsx";

export default function COW层叠() {
  const [rows, setRows] = useState([]);
  const [错, set错] = useState("");
  const 刷 = async () => {
    set错("");
    setRows(await get("/cow层叠"));
  };
  useEffect(() => {
    刷().catch((e) => set错(String(e)));
  }, []);

  return (
    <div className="卡">
      <h2>COW层叠</h2>
      {错 && <p className="错">{错}</p>}
      <div className="钮行">
        <button onClick={() => 刷().catch((e) => set错(String(e)))}>刷新</button>
      </div>
      <Table rows={rows} />
    </div>
  );
}
