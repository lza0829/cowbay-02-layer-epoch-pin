import React from "react";
import { NavLink, Route, Routes } from "react-router-dom";
import 总览台 from "./pages/总览台.jsx";
import 卷册 from "./pages/卷册.jsx";
import 快照簿 from "./pages/快照簿.jsx";
import COW层叠 from "./pages/COW层叠.jsx";
import 克隆册 from "./pages/克隆册.jsx";
import 回滚点 from "./pages/回滚点.jsx";
import 删账 from "./pages/删账.jsx";
import 影卷核 from "./pages/影卷核.jsx";

const 链 = [
  ["/", "总览台"],
  ["/卷册", "卷册"],
  ["/快照簿", "快照簿"],
  ["/COW层叠", "COW层叠·世代钉"],
  ["/克隆册", "克隆册"],
  ["/回滚点", "回滚点"],
  ["/删账", "删账"],
  ["/影卷核", "影卷核"],
];

export default function App() {
  return (
    <div className="壳">
      <header className="顶栏">
        <div className="顶内">
          <div className="牌">
            <div className="牌英">Cowbay · Volume Snapshot</div>
            <h1 className="牌名">影卷</h1>
          </div>
          <p className="牌骨">
            源卷打快照长出 COW 层；可自快照克隆；仍被引用时强删落删账；回滚点封印后禁漂。
          </p>
          <div className="牌脚">VIRT · :7600</div>
        </div>
        <div className="层纹" aria-hidden="true" />
      </header>
      <nav className="横导">
        <div className="导内">
          {链.map(([to, l]) => (
            <NavLink key={to} to={to} end={to === "/"} className={({ isActive }) => (isActive ? "亮" : "")}>
              {l}
            </NavLink>
          ))}
        </div>
      </nav>
      <main className="主">
        <Routes>
          <Route path="/" element={<总览台 />} />
          <Route path="/卷册" element={<卷册 />} />
          <Route path="/快照簿" element={<快照簿 />} />
          <Route path="/COW层叠" element={<COW层叠 />} />
          <Route path="/克隆册" element={<克隆册 />} />
          <Route path="/回滚点" element={<回滚点 />} />
          <Route path="/删账" element={<删账 />} />
          <Route path="/影卷核" element={<影卷核 />} />
        </Routes>
      </main>
    </div>
  );
}
