import React, { useEffect, useState } from "react";
import { get } from "../api.js";

export default function 影卷核() {
  const [核, set核] = useState(null);
  const [错, set错] = useState("");
  const 刷 = async () => {
    set错("");
    set核(await get("/影卷核"));
  };
  useEffect(() => {
    刷().catch((e) => set错(String(e)));
  }, []);
  return (
    <div className="卡">
      <h2>影卷核</h2>
      <p>卷 / 层 / 快照引用 / 克隆 / 回滚封印同票核对。</p>
      {错 && <p className="错">{错}</p>}
      <div className="钮行">
        <button onClick={() => 刷().catch((e) => set错(String(e)))}>刷新</button>
      </div>
      {核 && (
        <div className="格">
          {Object.entries(核).map(([k, v]) => (
            <div className="项" key={k}>
              {k}
              <b>{v}</b>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
