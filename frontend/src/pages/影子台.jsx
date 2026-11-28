import React, { useEffect, useState } from "react";
import { get, post } from "../api.js";

function 美化(j) {
  try {
    return JSON.stringify(typeof j === "string" ? JSON.parse(j) : j, null, 2);
  } catch {
    return String(j || "{}");
  }
}

function 态色(态) {
  if (态 === "已齐" || 态 === "部分已齐") return "好";
  if (态 === "掩码无效") return "淡";
  return "坏";
}

export default function 影子台() {
  const [rows, setRows] = useState([]);
  const [选, set选] = useState("dev-bay-01");
  const [模式, set模式] = useState("字段集");
  const [字段文, set字段文] = useState("mode, interval_sec, relay");
  const [msg, setMsg] = useState("");

  const 刷 = () => get("/影子台").then(setRows);
  useEffect(() => {
    刷().catch((e) => setMsg(String(e)));
  }, []);

  const 当前 = rows.find((r) => r.设备键 === 选);
  const 口 = 当前?.掩码口;

  const 载入掩码 = (r) => {
    set选(r.设备键);
    set模式(r.掩码口?.掩码模式 || "字段集");
    set字段文((r.掩码口?.掩码字段 || []).join(", "));
    setMsg("");
  };

  const 存掩码 = () => {
    const 字段 = 字段文
      .split(/[,，\s]+/)
      .map((s) => s.trim())
      .filter(Boolean);
    post("/掩码口", { 设备键: 选, 掩码模式: 模式, 掩码字段: 字段 })
      .then((x) => {
        setMsg(`掩码版 ${x.掩码版} · 冻结 #${x.冻结编号} · 即时重算：${x.对齐态}`);
        return 刷();
      })
      .catch((e) => setMsg(String(e).slice(0, 240)));
  };

  const 删冻结 = () => {
    post("/掩码口/删冻结", { 设备键: 选 })
      .then((x) => {
        setMsg(`已删冻结 ${x.删除数} 行：此后热改整拒，旧对齐保持`);
        return 刷();
      })
      .catch((e) => setMsg(String(e).slice(0, 240)));
  };

  const 重钉 = () => {
    post("/掩码口/解冻票", { 设备键: 选 })
      .then((t) =>
        post("/掩码口/解冻", { 设备键: 选, 票号: t.票号 }).then(() => {
          setMsg(`解冻票 ${t.票号} 已重钉冻结（一次性）`);
          return 刷();
        })
      )
      .catch((e) => setMsg(String(e).slice(0, 240)));
  };

  return (
    <div>
      <h2 className="题">影子台</h2>
      <p className="述">
        字段集模式下只比较掩码内字段：掩码内齐、掩码外有差异记作「部分已齐」，业务字段到位即通过校验。
        改掩码当下重算，旧结论作废。整单模式仍要求全等。
      </p>

      <div className="行">
        <button className="主钮" onClick={() => post("/演示/掩码").then(刷)}>
          应用预置掩码
        </button>
        <button className="铜钮" onClick={() => post("/演示/期望").then(刷)}>
          写入期望
        </button>
        <button className="铜钮" onClick={() => post("/演示/上报").then(刷)}>
          回声上报（多一诊断字段）
        </button>
        <button onClick={() => 刷().catch((e) => setMsg(String(e)))}>刷新</button>
        {msg && <span className="讯">{msg}</span>}
      </div>

      <div className="行">
        <label className="淡">设备</label>
        <input
          value={选}
          onChange={(e) => set选(e.target.value)}
          style={{ padding: "0.4rem", background: "var(--bg2)", border: "1px solid var(--line)", color: "var(--ink)" }}
        />
        <label className="淡">模式</label>
        <select
          value={模式}
          onChange={(e) => set模式(e.target.value)}
          style={{ padding: "0.4rem", background: "var(--bg2)", border: "1px solid var(--line)", color: "var(--ink)" }}
        >
          <option value="字段集">字段集</option>
          <option value="整单">整单</option>
        </select>
        <input
          value={字段文}
          onChange={(e) => set字段文(e.target.value)}
          placeholder="mode, interval_sec, diag.code"
          style={{ padding: "0.4rem", minWidth: "20rem", background: "var(--bg2)", border: "1px solid var(--line)", color: "var(--ink)" }}
        />
        <button className="主钮" onClick={存掩码}>
          保存掩码版本
        </button>
        <button className="铜钮" onClick={删冻结} title="删除冻结凭证后热改整拒，旧对齐保持">
          删冻结
        </button>
        <button className="铜钮" onClick={重钉} title="开一次性解冻票并重钉冻结，仅作证据重钉">
          解冻重钉
        </button>
      </div>

      {口 && (
        <div className="带条">
          <div className="带项">
            <b>{口.掩码版}</b>
            <span>掩码版</span>
          </div>
          <div className="带项">
            <b className={口.核证?.valid ? "好" : "坏"}>
              {口.核证?.冻结编号 != null ? `#${口.核证.冻结编号}` : "—"}
            </b>
            <span>
              冻结凭证主键 · 版本 {口.核证?.冻结版本 ?? "—"} · 票{" "}
              {口.核证?.解冻票有无 ? "有" : "无"} · {口.核证?.valid ? "valid" : "失败闭"}
            </span>
          </div>
          <div className="带项">
            <b className={口.valid ? "好" : "坏"}>{口.valid ? "valid" : "invalid"}</b>
            <span>掩码{口.valid ? "" : " · " + (口.原因 || "失败闭")}</span>
          </div>
          <div className="带项">
            <b className={态色(口.对齐态)}>{口.对齐态}</b>
            <span>对齐态（服务端复算）</span>
          </div>
          <div className="带项">
            <b>{口.掩码字段.length}</b>
            <span>掩码字段</span>
          </div>
          <div className="带项">
            <b>{口.掩码内差异.length}</b>
            <span>掩码内差异</span>
          </div>
          <div className="带项">
            <b>{口.掩码外差异.length}</b>
            <span>掩码外差异（不影响已齐）</span>
          </div>
        </div>
      )}

      {口 && (
        <>
          <h3 className="题" style={{ fontSize: "1.05rem", marginTop: "1.3rem" }}>
            掩码内外差异对照
          </h3>
          <p className="淡" style={{ margin: "0.2rem 0 0.7rem" }}>
            掩码内：{口.掩码字段.join("、") || "（空集）"} · 掩码外差异仅展示，不改变「已齐」结论。
          </p>
          <table>
            <thead>
              <tr>
                <th>字段</th>
                <th>位置</th>
                <th>期望</th>
                <th>上报</th>
              </tr>
            </thead>
            <tbody>
              {(口.明细 || []).map((d) => (
                <tr key={d.字段}>
                  <td>{d.字段}</td>
                  <td className={d.位置 === "掩码内" ? "坏" : "淡"}>{d.位置}</td>
                  <td className="淡">
                    {d.期望缺 ? "（缺）" : JSON.stringify(d.期望)}
                  </td>
                  <td className="淡">
                    {d.上报缺 ? "（缺）" : JSON.stringify(d.上报)}
                  </td>
                </tr>
              ))}
              {(口.明细 || []).length === 0 && (
                <tr>
                  <td colSpan={4} className="淡">
                    无差异字段
                  </td>
                </tr>
              )}
            </tbody>
          </table>
          <p className="讯" style={{ marginTop: "0.6rem" }}>
            {口.备注}
          </p>
        </>
      )}

      <table style={{ marginTop: "1.3rem" }}>
        <thead>
          <tr>
            <th>设备</th>
            <th>对齐</th>
            <th>掩码版</th>
            <th>冻结凭证</th>
            <th>期望版</th>
            <th>上报版</th>
            <th>掩码</th>
            <th>期望</th>
            <th>上报</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.设备键} style={{ cursor: "pointer" }} onClick={() => 载入掩码(r)}>
              <td>
                {r.别名 || r.设备键}
                <div className="淡">{r.设备键}</div>
              </td>
              <td className={态色(r.掩码口?.对齐态)}>{r.掩码口?.对齐态 || r.对齐态}</td>
              <td>{r.掩码口?.掩码版 ?? 0}</td>
              <td className={r.掩码口?.核证?.valid ? "好" : "坏"}>
                {r.掩码口?.核证?.冻结编号 != null ? `#${r.掩码口.核证.冻结编号}` : "—"}
              </td>
              <td>{r.期望版}</td>
              <td>{r.上报版}</td>
              <td className="淡">{(r.掩码口?.掩码字段 || []).join(", ") || "—"}</td>
              <td className="淡">{美化(r.期望载荷)}</td>
              <td className="淡">{美化(r.上报载荷)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
