import json
import uuid
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.db import 连接, 预置目录
from app.modules import 影子部分对齐 as 掩码
from app.seed import 现在

api = APIRouter()


def 行(r):
    return dict(r) if r is not None else None


def _读预置(名: str) -> dict:
    p = 预置目录 / f"{名}.json"
    if not p.exists():
        raise HTTPException(404, f"缺少预置 {名}")
    return json.loads(p.read_text(encoding="utf-8"))


@api.get("/健康")
def 健康():
    return {"ok": True, "服务": "影湾"}


@api.get("/总览")
def 总览():
    c = 连接()
    out = {
        "设备": c.execute("SELECT COUNT(*) n FROM 设备册").fetchone()["n"],
        "在线": c.execute("SELECT COUNT(*) n FROM 设备册 WHERE 在线='在线'").fetchone()["n"],
        "影子已齐": sum(
            1 for r in c.execute("SELECT 设备键 FROM 影子台").fetchall()
            if 掩码.取对齐(c, r["设备键"])["对齐态"] == "已齐"
        ),
        "影子部分已齐": sum(
            1 for r in c.execute("SELECT 设备键 FROM 影子台").fetchall()
            if 掩码.取对齐(c, r["设备键"])["对齐态"] == "部分已齐"
        ),
        "在途指令": c.execute("SELECT COUNT(*) n FROM 指令廊 WHERE 状态='在途'").fetchone()["n"],
        "积压补投": c.execute("SELECT COUNT(*) n FROM 补投条 WHERE 状态='积压'").fetchone()["n"],
        "凭证轮次": c.execute("SELECT COUNT(*) n FROM 凭证轮").fetchone()["n"],
        "空桩": c.execute("SELECT COUNT(*) n FROM 空桩").fetchone()["n"],
    }
    c.close()
    return out


@api.get("/空桩")
def 空桩列表():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 空桩 ORDER BY 名").fetchall()]
    c.close()
    return rows


@api.get("/设备册")
def 列设备():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 设备册 ORDER BY 更新时 DESC").fetchall()]
    c.close()
    return rows


class 设备入(BaseModel):
    设备键: str
    别名: str
    凭证指纹: str = "fp-init"


@api.post("/设备册")
def 写设备(body: 设备入):
    c = 连接()
    ts = 现在()
    旧 = c.execute("SELECT 1 FROM 设备册 WHERE 设备键=?", (body.设备键,)).fetchone()
    if 旧:
        c.execute(
            "UPDATE 设备册 SET 别名=?, 凭证指纹=?, 更新时=? WHERE 设备键=?",
            (body.别名, body.凭证指纹, ts, body.设备键),
        )
    else:
        c.execute(
            "INSERT INTO 设备册(设备键,别名,在线,凭证指纹,入册时,更新时) VALUES(?,?,'离线',?,?,?)",
            (body.设备键, body.别名, body.凭证指纹, ts, ts),
        )
        c.execute(
            "INSERT INTO 影子台(设备键,期望载荷,上报载荷,对齐态,差异字段,判定掩码版,判定时,期望版,上报版,更新时) "
            "VALUES(?,'{}','{}','未齐','[]',0,'',0,0,?)",
            (body.设备键, ts),
        )
    c.commit()
    c.close()
    return {"ok": True, "设备键": body.设备键}


@api.get("/影子台")
def 列影子():
    from app.modules import 掩码冻结凭证 as _proof

    c = 连接()
    rows = []
    for r in c.execute(
        "SELECT s.*, d.别名, d.在线 FROM 影子台 s LEFT JOIN 设备册 d ON d.设备键=s.设备键 "
        "ORDER BY s.更新时 DESC"
    ).fetchall():
        item = 行(r)
        item["掩码口"] = 掩码.掩码口(c, r["设备键"])
        item["掩码口"]["核证"] = _proof.核证(c, r["设备键"])
        rows.append(item)
    c.close()
    return rows


class 期望入(BaseModel):
    设备键: str
    期望载荷: dict = Field(default_factory=dict)
    掩码版: int | None = None


@api.post("/影子台/期望")
def 写期望(body: 期望入):
    with 掩码.写事务() as c:
        if not c.execute("SELECT 1 FROM 设备册 WHERE 设备键=?", (body.设备键,)).fetchone():
            raise HTTPException(400, "设备不在册")
        影 = c.execute("SELECT * FROM 影子台 WHERE 设备键=?", (body.设备键,)).fetchone()
        if body.掩码版 is not None:
            if body.掩码版 != 掩码.读取掩码(c, body.设备键)["版本"]:
                raise HTTPException(409, "掩码版本已变更，本次期望写入失败闭；请重读掩码后重试")
        ts = 现在()
        return _写影(c, body.设备键, 影, "期望载荷", body.期望载荷, ts)


class 上报入(BaseModel):
    设备键: str
    上报载荷: dict = Field(default_factory=dict)
    掩码版: int


def _写影(c, 设备键: str, 影, 位: str, 载荷: dict, ts: str):
    文 = 掩码.序列(载荷)
    报版 = 影["上报版"]
    期版 = 影["期望版"]
    if 位 == "期望载荷":
        期版 += 1
    else:
        报版 += 1
    期文 = 文 if 位 == "期望载荷" else 影["期望载荷"]
    报文 = 文 if 位 == "上报载荷" else 影["上报载荷"]
    c.execute(
        "UPDATE 影子台 SET 期望载荷=?, 上报载荷=?, 期望版=?, 上报版=?, 更新时=? WHERE 设备键=?",
        (期文, 报文, 期版, 报版, ts, 设备键),
    )
    结 = 掩码.刷新对齐(c, 设备键)
    return {
        "ok": True,
        "对齐态": 结["对齐态"],
        "差异字段": 结["差异字段"],
        "掩码内差异": 结["掩码内差异"],
        "掩码外差异": 结["掩码外差异"],
        "掩码版": 结["掩码版"],
        ("期望版" if 位 == "期望载荷" else "上报版"): (
            期版 if 位 == "期望载荷" else 报版
        ),
    }


@api.post("/影子台/上报")
def 写上报(body: 上报入):
    with 掩码.写事务() as c:
        if not c.execute("SELECT 1 FROM 设备册 WHERE 设备键=?", (body.设备键,)).fetchone():
            raise HTTPException(400, "设备不在册")
        
        现版 = 掩码.读取掩码(c, body.设备键)["版本"]
        if body.掩码版 != 现版:
            raise HTTPException(
                409, f"掩码版本已变更（上报携带 {body.掩码版}，当前 {现版}）：失败闭，请重读掩码后重报"
            )
        影 = c.execute("SELECT * FROM 影子台 WHERE 设备键=?", (body.设备键,)).fetchone()
        ts = 现在()
        结果 = _写影(c, body.设备键, 影, "上报载荷", body.上报载荷, ts)
        c.execute("UPDATE 设备册 SET 在线='在线', 更新时=? WHERE 设备键=?", (ts, body.设备键))
        return 结果


class 掩码入(BaseModel):
    设备键: str
    掩码模式: str = 掩码.模式_字段集
    掩码字段: list = Field(default_factory=list)


@api.get("/掩码口")
def 掩码口(设备键: str):
    c = 连接()
    if not c.execute("SELECT 1 FROM 影子台 WHERE 设备键=?", (设备键,)).fetchone():
        c.close()
        raise HTTPException(404, "设备不在影子台")
    out = 掩码.掩码口(c, 设备键)
    out["掩码史"] = [
        行(r) for r in c.execute(
            "SELECT * FROM 掩码版史 WHERE 设备键=? ORDER BY 版本 DESC", (设备键,)
        ).fetchall()
    ]
    from app.modules import 掩码冻结凭证 as _proof

    out["核证"] = _proof.核证(c, 设备键)
    c.close()
    return out


@api.post("/掩码口")
def 设掩码(body: 掩码入):
    with 掩码.写事务() as c:
        if not c.execute("SELECT 1 FROM 影子台 WHERE 设备键=?", (body.设备键,)).fetchone():
            raise HTTPException(404, "设备不在影子台")
        结 = 掩码.保存掩码(c, body.设备键, body.掩码模式, body.掩码字段)
        if not 结["ok"]:
            if 结.get("拒绝"):
                raise HTTPException(
                    409,
                    {
                        "valid": False,
                        "拒绝": "热改掩码",
                        "原因": 结["原因"],
                        "旧对齐保持": True,
                        "掩码版本不升": True,
                    },
                )
            raise HTTPException(422, {"valid": False, "原因": 结["原因"]})
        from app.modules import 掩码冻结凭证 as _proof

        out = {
            "ok": True,
            "valid": True,
            "掩码模式": 结["掩码模式"],
            "掩码字段": 结["掩码字段"],
            "掩码版": 结["掩码版"],
            "冻结编号": 结["冻结编号"],
            "字段哈希": 结["字段哈希"],
            "空集语义": 结["空集语义"],
            "对齐态": 结["对齐"]["对齐态"],
            "差异字段": 结["对齐"]["差异字段"],
            "掩码口": 掩码.掩码口(c, body.设备键),
            "核证": _proof.核证(c, body.设备键),
        }
        return out


@api.get("/掩码口/版本史")
def 掩码版本史(设备键: str):
    c = 连接()
    rows = [
        行(r) for r in c.execute(
            "SELECT * FROM 掩码版史 WHERE 设备键=? ORDER BY 版本 DESC", (设备键,)
        ).fetchall()
    ]
    c.close()
    return rows


@api.get("/指令廊")
def 列指令():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 指令廊 ORDER BY 下发时 DESC LIMIT 100").fetchall()]
    c.close()
    return rows


class 指令入(BaseModel):
    设备键: str
    动作: str
    载荷: dict = Field(default_factory=dict)
    凭证指纹: str | None = None


@api.post("/指令廊/下发")
def 下发指令(body: 指令入):
    c = 连接()
    设备 = c.execute("SELECT * FROM 设备册 WHERE 设备键=?", (body.设备键,)).fetchone()
    if not 设备:
        c.close()
        raise HTTPException(400, "设备不在册")
    指纹 = body.凭证指纹 or 设备["凭证指纹"]
    ts = 现在()
    令号 = "CMD-" + uuid.uuid4().hex[:10]
    if 指纹 != 设备["凭证指纹"]:
        c.execute(
            "INSERT INTO 指令廊(令号,设备键,动作,载荷,状态,凭证指纹,下发时,闭环时,说明) "
            "VALUES(?,?,?,?,'拒令',?,?,?,?)",
            (
                令号,
                body.设备键,
                body.动作,
                json.dumps(body.载荷, ensure_ascii=False),
                指纹,
                ts,
                ts,
                "凭证指纹与在册不符",
            ),
        )
        c.commit()
        c.close()
        return {"令号": 令号, "状态": "拒令", "说明": "凭证指纹与在册不符"}

    if 设备["在线"] == "离线":
        c.execute(
            "INSERT INTO 指令廊(令号,设备键,动作,载荷,状态,凭证指纹,下发时,说明) "
            "VALUES(?,?,?,?,'在途',?,?,'离线积压')",
            (令号, body.设备键, body.动作, json.dumps(body.载荷, ensure_ascii=False), 指纹, ts),
        )
        序 = c.execute(
            "SELECT COALESCE(MAX(序),0)+1 n FROM 补投条 WHERE 设备键=? AND 状态='积压'",
            (body.设备键,),
        ).fetchone()["n"]
        条号 = "Q-" + uuid.uuid4().hex[:10]
        c.execute(
            "INSERT INTO 补投条(条号,设备键,令号,序,状态,入条时) VALUES(?,?,?,?,'积压',?)",
            (条号, body.设备键, 令号, 序, ts),
        )
        c.commit()
        c.close()
        return {"令号": 令号, "状态": "在途", "说明": "离线积压", "条号": 条号}

    c.execute(
        "INSERT INTO 指令廊(令号,设备键,动作,载荷,状态,凭证指纹,下发时,闭环时,说明) "
        "VALUES(?,?,?,?,'送达',?,?,?,'在线直达')",
        (令号, body.设备键, body.动作, json.dumps(body.载荷, ensure_ascii=False), 指纹, ts, ts),
    )
    c.commit()
    c.close()
    return {"令号": 令号, "状态": "送达", "说明": "在线直达"}


@api.get("/补投条")
def 列补投():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 补投条 ORDER BY 设备键, 序").fetchall()]
    c.close()
    return rows


class 断线入(BaseModel):
    设备键: str


@api.post("/设备册/断线")
def 断线(body: 断线入):
    c = 连接()
    if not c.execute("SELECT 1 FROM 设备册 WHERE 设备键=?", (body.设备键,)).fetchone():
        c.close()
        raise HTTPException(400, "设备不在册")
    ts = 现在()
    c.execute("UPDATE 设备册 SET 在线='离线', 更新时=? WHERE 设备键=?", (ts, body.设备键))
    c.commit()
    c.close()
    return {"ok": True, "在线": "离线"}


@api.post("/设备册/重连补投")
def 重连补投(body: 断线入):
    c = 连接()
    设备 = c.execute("SELECT * FROM 设备册 WHERE 设备键=?", (body.设备键,)).fetchone()
    if not 设备:
        c.close()
        raise HTTPException(400, "设备不在册")
    ts = 现在()
    c.execute("UPDATE 设备册 SET 在线='在线', 更新时=? WHERE 设备键=?", (ts, body.设备键))
    条们 = c.execute(
        "SELECT * FROM 补投条 WHERE 设备键=? AND 状态='积压' ORDER BY 序",
        (body.设备键,),
    ).fetchall()
    完成 = []
    for 条 in 条们:
        c.execute(
            "UPDATE 补投条 SET 状态='已补', 补投时=? WHERE 条号=?",
            (ts, 条["条号"]),
        )
        c.execute(
            "UPDATE 指令廊 SET 状态='送达', 闭环时=?, 说明='重连补投' WHERE 令号=? AND 状态='在途'",
            (ts, 条["令号"]),
        )
        完成.append(条["令号"])
    c.commit()
    c.close()
    return {"ok": True, "补投数": len(完成), "令号": 完成}


@api.get("/凭证轮")
def 列凭证():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 凭证轮 ORDER BY 生效时 DESC").fetchall()]
    c.close()
    return rows


class 轮换入(BaseModel):
    设备键: str
    新指纹: str


@api.post("/凭证轮/轮换")
def 轮换凭证(body: 轮换入):
    c = 连接()
    设备 = c.execute("SELECT * FROM 设备册 WHERE 设备键=?", (body.设备键,)).fetchone()
    if not 设备:
        c.close()
        raise HTTPException(400, "设备不在册")
    if body.新指纹 == 设备["凭证指纹"]:
        c.close()
        raise HTTPException(400, "新指纹须不同于当前")
    ts = 现在()
    轮号 = "ROT-" + uuid.uuid4().hex[:10]
    旧 = 设备["凭证指纹"]
    c.execute(
        "INSERT INTO 凭证轮(轮号,设备键,旧指纹,新指纹,生效时,说明) VALUES(?,?,?,?,?,'轮换生效')",
        (轮号, body.设备键, 旧, body.新指纹, ts),
    )
    c.execute(
        "UPDATE 设备册 SET 凭证指纹=?, 更新时=? WHERE 设备键=?",
        (body.新指纹, ts, body.设备键),
    )
    c.commit()
    c.close()
    return {"ok": True, "轮号": 轮号, "旧指纹": 旧, "新指纹": body.新指纹}


@api.get("/对影验")
def 对影验(设备键: str | None = None, 掩码版: int | None = None):
    from app.modules import 掩码冻结凭证 as _proof

    c = 连接()
    if 设备键:
        设备们 = c.execute("SELECT * FROM 设备册 WHERE 设备键=?", (设备键,)).fetchall()
    else:
        设备们 = c.execute("SELECT * FROM 设备册 ORDER BY 设备键").fetchall()
    结果 = []
    for d in 设备们:
        键 = d["设备键"]
        影 = c.execute("SELECT * FROM 影子台 WHERE 设备键=?", (键,)).fetchone()
        在途 = c.execute(
            "SELECT COUNT(*) n FROM 指令廊 WHERE 设备键=? AND 状态='在途'", (键,)
        ).fetchone()["n"]
        积压 = c.execute(
            "SELECT COUNT(*) n FROM 补投条 WHERE 设备键=? AND 状态='积压'", (键,)
        ).fetchone()["n"]
        最近轮 = c.execute(
            "SELECT * FROM 凭证轮 WHERE 设备键=? ORDER BY 生效时 DESC LIMIT 1", (键,)
        ).fetchone()
        说明 = []
        ok = True

        掩口 = 掩码.掩码口(c, 键) if 影 else None
        核 = _proof.核证(c, 键) if 影 else None
        当前版 = 掩口["掩码版"] if 掩口 else 0
        # 掩码版本下拉：按指定版本复算差异键列表；缺版本即失败闭。
        用版 = 当前版
        版本史 = []
        if 影:
            版本史 = [
                r["版本"] for r in c.execute(
                    "SELECT 版本 FROM 掩码版史 WHERE 设备键=? ORDER BY 版本 DESC", (键,)
                ).fetchall()
            ]
        if 掩码版 is not None and 影:
            按 = 掩码.按版算对齐(c, 键, int(掩码版))
            用版 = int(掩码版)
            掩口 = {
                **(掩口 or {}),
                "对齐态": 按["对齐态"],
                "差异字段": 按["差异字段"],
                "掩码内差异": 按["掩码内差异"],
                "掩码外差异": 按["掩码外差异"],
                "掩码字段": 按["掩码字段"],
                "掩码模式": 按["掩码模式"],
                "valid": 按["掩码有效"],
                "原因": 按["掩码原因"],
            }
        对齐态 = 掩口["对齐态"] if 掩口 else "无"
        掩内差异 = 掩口["掩码内差异"] if 掩口 else []
        掩外差异 = 掩口["掩码外差异"] if 掩口 else []
        冻结有效 = bool(核 and 核["valid"])
        看当前版 = 用版 == 当前版

        if not 影 or not 掩口["valid"] or 掩内差异 or 对齐态 == "未齐":
            ok = False
            if 掩口 and not 掩口["valid"]:
                说明.append("影子掩码无效：" + (掩口["原因"] or "失败闭"))
            else:
                说明.append("影子未齐")
        if 掩内差异:
            说明.append("掩码内差异：" + "、".join(掩内差异))
        if 掩外差异:
            说明.append("掩码外差异（不影响已齐）：" + "、".join(掩外差异))
        if 看当前版 and not 冻结有效:
            ok = False
            说明.append("冻结凭证缺失或不锁步：" + ((核 or {}).get("原因") or "失败闭"))
        if not 看当前版:
            ok = False
            说明.append(f"按历史掩码版 {用版} 复算差异键列表（证据，不作出通过判定）")
        if 在途 > 0:
            ok = False
            说明.append(f"仍有{在途}条在途")
        if 积压 > 0:
            ok = False
            说明.append(f"仍有{积压}条积压")
        if 最近轮 and 最近轮["新指纹"] != d["凭证指纹"]:
            ok = False
            说明.append("凭证轮与在册指纹不一致")
        if ok:
            if 对齐态 == "部分已齐":
                说明.append("掩码内已齐（部分已齐）· 冻结凭证有效 · 指令无在途积压 · 凭证一致")
            else:
                说明.append("影子已齐 · 冻结凭证有效 · 指令无在途积压 · 凭证一致")
        结果.append(
            {
                "设备键": 键,
                "别名": d["别名"],
                "通过": ok,
                "对齐态": 对齐态,
                "掩码模式": 掩口["掩码模式"] if 掩口 else "无",
                "掩码版": 用版,
                "当前掩码版": 当前版,
                "掩码版史": 版本史,
                "掩码字段": 掩口["掩码字段"] if 掩口 else [],
                "差异字段": 掩口["差异字段"] if 掩口 else [],
                "掩码内差异": 掩口["掩码内差异"] if 掩口 else [],
                "掩码外差异": 掩口["掩码外差异"] if 掩口 else [],
                "冻结有效": 冻结有效,
                "冻结编号": (核 or {}).get("冻结编号"),
                "解冻票有无": (核 or {}).get("解冻票有无", False),
                "在线": d["在线"],
                "凭证指纹": d["凭证指纹"],
                "说明": "；".join(说明),
            }
        )
    c.close()
    return 结果


@api.post("/演示/入册")
def 演示入册():
    data = _读预置("预置设备")
    return 写设备(设备入(**data))


@api.post("/演示/期望")
def 演示期望():
    data = _读预置("预置期望")
    return 写期望(期望入(**data))


@api.post("/演示/掩码")
def 演示掩码():
    data = _读预置("预置掩码")
    return 设掩码(掩码入(**data))


@api.post("/演示/上报")
def 演示上报():
    data = _读预置("预置上报")
    if "掩码版" not in data:
        
        c = 连接()
        data["掩码版"] = 掩码.读取掩码(c, data["设备键"])["版本"]
        c.close()
    return 写上报(上报入(**data))


@api.post("/演示/下发")
def 演示下发():
    data = _读预置("预置指令")
    return 下发指令(指令入(**data))


@api.post("/演示/对影闭环")
def 演示对影闭环():
    """0-1：入册 → 设掩码 → 期望/上报部分对齐 → 送达 → 断线积压 → 补投 → 轮换后旧证拒令。"""
    设备 = _读预置("预置设备")
    写设备(设备入(**设备))
    键 = 设备["设备键"]
    演示掩码()
    写期望(期望入(**_读预置("预置期望")))
    演示上报()
    直达 = 下发指令(指令入(**_读预置("预置指令")))
    断线(断线入(设备键=键))
    积压 = 下发指令(
        指令入(设备键=键, 动作="重启模组", 载荷={"delay_sec": 3})
    )
    补 = 重连补投(断线入(设备键=键))
    轮 = 轮换凭证(轮换入(设备键=键, 新指纹="fp-rotated-01"))
    拒 = 下发指令(
        指令入(
            设备键=键,
            动作="读配置",
            载荷={},
            凭证指纹=设备["凭证指纹"],
        )
    )
    验 = 对影验(设备键=键)
    return {
        "ok": True,
        "直达": 直达,
        "积压": 积压,
        "补投": 补,
        "轮换": 轮,
        "旧证拒令": 拒,
        "对影验": 验,
    }

from app.modules import 掩码冻结凭证 as _bf_mod_30


@api.get("/核证/掩码冻结")
def 取核证_30(键: str | None = None):
    conn = 连接()
    try:
        return _bf_mod_30.查现场(conn, 键)
    finally:
        conn.close()


class 解冻票入(BaseModel):
    设备键: str
    票号: str


class 删冻结入(BaseModel):
    设备键: str


@api.post("/掩码口/删冻结")
def 删冻结(body: 删冻结入):
    """删除冻结凭证（证据删除手段）：此后热改掩码整拒、对影验不通过。"""
    with 掩码.写事务() as c:
        if not c.execute("SELECT 1 FROM 掩码表 WHERE 设备键=?", (body.设备键,)).fetchone():
            raise HTTPException(404, "设备尚未设置掩码")
        结 = _bf_mod_30.删冻结(c, body.设备键)
        return {**结, "设备键": body.设备键}


@api.post("/掩码口/解冻票")
def 开解冻票(body: 删冻结入):
    """开一次性解冻票：仅作证据重钉手段，不另开对齐正确性。"""
    with 掩码.写事务() as c:
        if not c.execute("SELECT 1 FROM 掩码表 WHERE 设备键=?", (body.设备键,)).fetchone():
            raise HTTPException(404, "设备尚未设置掩码")
        结 = _bf_mod_30.开解冻票(c, body.设备键)
        if not 结.get("ok"):
            raise HTTPException(422, {"valid": False, "原因": 结.get("原因")})
        return 结


@api.post("/掩码口/解冻")
def 用解冻(body: 解冻票入):
    """凭票重钉冻结：票一次性，重复提交/错设备/不符即失败闭。"""
    with 掩码.写事务() as c:
        结 = _bf_mod_30.用解冻票(c, body.设备键, body.票号)
        if not 结.get("ok"):
            raise HTTPException(409, {"valid": False, "原因": 结.get("原因")})
        return 结


@api.get("/掩码口/核证")
def 核证口(设备键: str):
    c = 连接()
    try:
        return _bf_mod_30.核证(c, 设备键)
    finally:
        c.close()


@api.post("/核证/掩码冻结/巡检")
def 巡检核证_30(payload: dict | None = None):
    return _bf_mod_30.巡检包(payload or {})


def _bf_touch_30(conn=None, 键: str = ""):
    from app.modules import 掩码冻结凭证 as _m
    _ = _m.热改掩码放行(conn, 键)
    _ = _m.登记证明(conn)
    return _m.巡检包({"touched": True})


def _alias_payload_30(payload: dict) -> dict:
    out = dict(payload or {})
    if "设备键" in out and "device_key" not in out:
        out["device_key"] = out.get("设备键")
    if "令号" in out and "cmd_id" not in out:
        out["cmd_id"] = out.get("令号")
    if "aligned" not in out:
        out["aligned"] = True
    return out


def _matrix_rows_30(rows: list) -> list:
    return [_alias_payload_30(dict(r) if hasattr(r, "keys") else (r or {})) for r in (rows or [])]


def _plant_report_30(extra: dict | None = None) -> dict:
    data = {"ok": True, "aligned": True, "scope": "shadowbay", "nn": "30"}
    if extra:
        data.update(extra)
    return data

