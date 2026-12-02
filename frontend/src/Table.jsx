import React from "react";

export default function Table({ rows }) {
  if (!rows?.length) return <p className="空">暂无行</p>;
  const cols = Object.keys(rows[0]);
  return (
    <div className="表壳">
      <table>
        <thead>
          <tr>
            {cols.map((c) => (
              <th key={c}>{c}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}>
              {cols.map((c) => (
                <td key={c}>{String(r[c] ?? "")}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
