import React, { useEffect, useState } from "react";
import { get } from "../api.js";

export default function 页掩码冻结() {
  const [rows, setRows] = useState(null);
  const [err, setErr] = useState("");
  const reload = () => {
    get("/核证/掩码冻结")
      .then((x) => {
        setRows(x);
        setErr("");
      })
      .catch((e) => setErr(String(e.message || e)));
  };
  useEffect(() => {
    reload();
  }, []);

  const 核 = rows?.核证 || [];
  return (
    <div>
      <h1 className="题">掩码冻结核证</h1>
      <p className="述">
        冻结证据单臂：只认「掩码冻结凭证表」中状态为冻结、且设备键精确匹配的行。冻结凭证版本与掩码保存版本锁步，
        解冻票一次性、仅作证据重钉。核证回设备键、掩码版本、解冻票有无、valid。
      </p>
      {err && <pre className="码">{err}</pre>}
      <div className="行">
        <button className="次" onClick={reload}>
          刷新
        </button>
        {rows && (
          <span className="讯">
            证据臂：{rows.证据臂} · 现场 valid：{String(rows.valid)} · 凭证 {rows.证明?.length || 0} 行
          </span>
        )}
      </div>

      {核.length > 0 && (
        <table>
          <thead>
            <tr>
              <th>设备键</th>
              <th>掩码版本</th>
              <th>冻结编号</th>
              <th>解冻票有无</th>
              <th>valid</th>
              <th>版本已升</th>
              <th>对齐已重算</th>
              <th>空集语义</th>
              <th>原因</th>
            </tr>
          </thead>
          <tbody>
            {核.map((k) => (
              <tr key={k.设备键}>
                <td>{k.设备键}</td>
                <td>
                  {k.掩码版本}
                  <span className="淡"> / 冻结 {k.冻结版本 ?? "—"}</span>
                </td>
                <td>{k.冻结编号 ?? "—"}</td>
                <td className={k.解冻票有无 ? "好" : "淡"}>{k.解冻票有无 ? "有" : "无"}</td>
                <td className={k.valid ? "好" : "坏"}>{String(k.valid)}</td>
                <td className={k.版本已升 ? "坏" : "淡"}>{String(k.版本已升)}</td>
                <td className={k.对齐已重算 ? "好" : "淡"}>{String(k.对齐已重算)}</td>
                <td className="淡">{k.空集语义 || "—"}</td>
                <td className="淡">{k.原因 || "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      <pre className="码">{rows ? JSON.stringify(rows, null, 2) : "（空）"}</pre>
    </div>
  );
}
