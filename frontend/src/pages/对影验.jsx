import React, { useEffect, useState } from "react";
import { get } from "../api.js";

function 态色(态) {
  if (态 === "已齐" || 态 === "部分已齐") return "好";
  if (态 === "掩码无效" || 态 === "无") return "淡";
  return "坏";
}

export default function 对影验() {
  const [rows, setRows] = useState([]);
  const [选版, set选版] = useState("");
  const [err, setErr] = useState("");
  const 刷 = () =>
    get("/对影验" + (选版 ? `?掩码版=${选版}` : ""))
      .then((x) => {
        setRows(x);
        setErr("");
      })
      .catch((e) => setErr(String(e.message || e)));
  useEffect(() => {
    刷();
  }, [选版]);

  const 版本选项 = Array.from(
    new Set(rows.flatMap((r) => r.掩码版史 || []).concat(rows.map((r) => r.当前掩码版 || 0)))
  )
    .filter((v) => v > 0)
    .sort((a, b) => b - a);

  return (
    <div>
      <h2 className="题">对影验</h2>
      <p className="述">
        掩码内已齐（含「部分已齐」）、冻结凭证有效（与掩码版本锁步）、无在途/积压、凭证与最近轮一致 → 通过。
        差异字段与掩码口同源，服务端复算；切换掩码版本下拉后按该版重算差异键列表。
      </p>
      <div className="行">
        <label className="淡">掩码版本</label>
        <select
          value={选版}
          onChange={(e) => set选版(e.target.value)}
          style={{ padding: "0.4rem", background: "var(--bg2)", border: "1px solid var(--line)", color: "var(--ink)" }}
        >
          <option value="">当前判定</option>
          {版本选项.map((v) => (
            <option key={v} value={v}>
              按 v{v} 复算
            </option>
          ))}
        </select>
        <button className="主钮" onClick={刷}>
          重验
        </button>
        {err && <span className="讯">{err}</span>}
      </div>
      <table>
        <thead>
          <tr>
            <th>设备</th>
            <th>结果</th>
            <th>对齐</th>
            <th>掩码版</th>
            <th>冻结</th>
            <th>解冻票</th>
            <th>掩码内差异</th>
            <th>掩码外差异</th>
            <th>在线</th>
            <th>指纹</th>
            <th>说明</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.设备键}>
              <td>
                {r.别名}
                <div className="淡">{r.设备键}</div>
              </td>
              <td className={r.通过 ? "好" : "坏"}>{r.通过 ? "通过" : "未过"}</td>
              <td className={态色(r.对齐态)}>{r.对齐态}</td>
              <td>
                {r.掩码版}
                {r.当前掩码版 !== r.掩码版 && <div className="淡">当前 {r.当前掩码版}</div>}
              </td>
              <td className={r.冻结有效 ? "好" : "坏"} title={`冻结 #${r.冻结编号 ?? "—"}`}>
                {r.冻结有效 ? "有效" : "缺失/不锁步"}
                <div className="淡">#{r.冻结编号 ?? "—"}</div>
              </td>
              <td className={r.解冻票有无 ? "好" : "淡"}>{r.解冻票有无 ? "有" : "无"}</td>
              <td className={r.掩码内差异?.length ? "坏" : "淡"}>
                {(r.掩码内差异 || []).join("、") || "—"}
              </td>
              <td className="淡">{(r.掩码外差异 || []).join("、") || "—"}</td>
              <td>{r.在线}</td>
              <td className="淡">{r.凭证指纹}</td>
              <td className="淡">{r.说明}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
