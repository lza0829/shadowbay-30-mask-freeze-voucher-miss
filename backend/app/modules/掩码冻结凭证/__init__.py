"""掩码冻结凭证：冻结证据单臂 —— 冻结凭证表臂。

规则（逐条对应需求）：

- 冻结证据只认「掩码冻结凭证表」中 状态='冻结' 的行，设备键精确匹配；
  邻设备冻结禁止串用（不做子串/模糊匹配）。
- 掩码账（掩码表）不另加冻结字段：禁止凭证表与冻结字段双真相。
- 热改前查冻结表：缺行、版本不锁步、字段列表哈希不符 → 整拒，旧对齐保持。
- 对齐落成或掩码保存成功才落冻结；设备键空、掩码版本 < 1、字段集空集
  → 不得冻结空，失败闭。整单空掩码按明确语义落冻结（空集语义写入凭证）。
- 冻结凭证版本与掩码保存版本锁步；热改成功即消化旧冻结，落新版本。
- 解冻票一次性，仅作证据重钉；重复提交失败闭；不另开对齐正确性。
- 核证回：设备键、掩码版本、解冻票有无、valid；并分开报
  「版本已升」与「对齐已重算」两条轴，删除冻结后再改掩码时可区分。
"""

import hashlib
import json
import uuid
from datetime import datetime, timezone

启用 = True
证据臂 = "冻结凭证表臂"
表 = "掩码冻结凭证表"
票表 = "解冻票表"
事件表 = "掩码冻结事件表"

状态_冻结 = "冻结"
状态_已消化 = "已消化"
状态_已删除 = "已删除"
票_未用 = "未用"
票_已用 = "已用"

模式_字段集 = "字段集"
模式_整单 = "整单"

对齐落成态 = ("已齐", "部分已齐")


def 表名() -> str:
    return 表


def 现在() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _整数(v, 默认=0) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return 默认


def _解析(文, 默认):
    try:
        return json.loads(文) if 文 not in (None, "") else 默认
    except (TypeError, ValueError):
        return 默认


def 字段哈希(字段列表) -> str:
    """字段列表哈希：去空白、排序、去重后 sha256，避免顺序抖动。"""
    if not isinstance(字段列表, (list, tuple)):
        return ""
    正 = sorted({str(f).strip() for f in 字段列表 if str(f).strip()})
    文 = json.dumps(正, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    return "sha256:" + hashlib.sha256(文.encode("utf-8")).hexdigest()


def 空集语义(模式: str, 字段列表) -> str:
    if isinstance(字段列表, (list, tuple)) and len(字段列表) > 0:
        return ""
    if 模式 == 模式_整单:
        return "整单空掩码合法：掩码仅展示，仍要求整单全等（已写入冻结凭证）"
    return "字段集空掩码：失败闭，不判定已齐（确需整单全等请显式改用整单模式）"


def 取冻结(conn, 设备键: str):
    """取当前有效冻结行；设备键精确匹配，缺行返回 None。"""
    if conn is None or not 设备键:
        return None
    try:
        return conn.execute(
            f"SELECT * FROM {表} WHERE 设备键=? AND 状态=? ORDER BY 编号 DESC LIMIT 1",
            (设备键, 状态_冻结),
        ).fetchone()
    except Exception:
        return None


def 取票(conn, 票号: str):
    if conn is None or not 票号:
        return None
    try:
        return conn.execute(f"SELECT * FROM {票表} WHERE 票号=?", (票号,)).fetchone()
    except Exception:
        return None


def _记事件(conn, 设备键, 事件, 掩码版本, 对齐态="", 版本已升=False,
            对齐已重算=False, 说明=""):
    try:
        conn.execute(
            f"INSERT INTO {事件表}(设备键,事件,掩码版本,对齐态,版本已升,对齐已重算,时刻,说明) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (
                设备键,
                事件,
                _整数(掩码版本),
                对齐态,
                1 if 版本已升 else 0,
                1 if 对齐已重算 else 0,
                现在(),
                说明,
            ),
        )
    except Exception:
        pass


def 落冻结(conn, 设备键: str, 版本: int, 模式: str, 字段列表, 来源: str,
           说明: str = "") -> dict:
    """落冻结凭证。不得冻结空：设备键空 / 版本<1 / 字段集空集 → 失败闭。"""
    版本 = _整数(版本)
    字段 = [str(f).strip() for f in (字段列表 or []) if str(f).strip()]
    if not str(设备键 or "").strip():
        return {"ok": False, "原因": "不得冻结空：设备键为空"}
    if 版本 < 1:
        return {"ok": False, "原因": "不得冻结空：掩码版本<1"}
    if 模式 not in (模式_字段集, 模式_整单):
        return {"ok": False, "原因": f"不得冻结空：未知掩码模式 {模式!r}"}
    if 模式 == 模式_字段集 and not 字段:
        return {"ok": False, "原因": "不得冻结空：字段集空掩码失败闭"}
    哈希 = 字段哈希(字段)
    if not 哈希:
        return {"ok": False, "原因": "不得冻结空：字段列表哈希为空"}
    旧 = 取冻结(conn, 设备键)
    if 旧 and _整数(旧["掩码版本"]) == 版本 and (旧["字段哈希"] or "") == 哈希:
        return {
            "ok": True,
            "编号": 旧["编号"],
            "掩码版本": 版本,
            "字段哈希": 哈希,
            "复用": True,
        }
    if 旧:
        conn.execute(
            f"UPDATE {表} SET 状态=?, 消化时=?, 说明=? WHERE 编号=?",
            (状态_已消化, 现在(), "被新冻结取代", 旧["编号"]),
        )
    编号 = conn.execute(
        f"INSERT INTO {表}(设备键,掩码版本,模式,字段,字段哈希,冻结时,状态,来源,"
        "解冻票,说明,空集语义) VALUES(?,?,?,?,?,?,?,?,'',?,?)",
        (
            设备键,
            版本,
            模式,
            json.dumps(字段, ensure_ascii=False, sort_keys=True),
            哈希,
            现在(),
            状态_冻结,
            来源,
            说明,
            空集语义(模式, 字段),
        ),
    ).lastrowid
    _记事件(conn, 设备键, "落冻结", 版本, 说明=f"{来源} 编号{编号}")
    return {"ok": True, "编号": 编号, "掩码版本": 版本, "字段哈希": 哈希, "复用": False}


def 落冻结若落成(conn, 设备键: str, 对齐结: dict, 来源: str) -> dict:
    """对齐落成（已齐/部分已齐）且掩码有效时落冻结；否则跳过。"""
    if not 对齐结:
        return {"ok": False, "原因": "无对齐结论"}
    if 对齐结.get("对齐态") not in 对齐落成态:
        return {"ok": False, "原因": "对齐未落成"}
    if not 对齐结.get("掩码有效"):
        return {"ok": False, "原因": "掩码无效，不落冻结"}
    if _整数(对齐结.get("掩码版")) < 1:
        return {"ok": False, "原因": "掩码版本<1，不落冻结"}
    return 落冻结(
        conn,
        设备键,
        _整数(对齐结.get("掩码版")),
        对齐结.get("掩码模式"),
        对齐结.get("掩码字段") or [],
        来源,
    )


def 核热改(conn, 设备键: str, 旧版本: int, 旧模式: str, 旧字段) -> dict:
    """热改掩码闸：冻结表缺行 / 版本不锁步 / 字段列表哈希不符 → 整拒。"""
    冻 = 取冻结(conn, 设备键)
    if not 冻:
        _记事件(conn, 设备键, "拒热改", 旧版本, 说明="冻结凭证缺失")
        return {
            "放行": False,
            "原因": "无冻结禁止热改：冻结凭证缺失，旧对齐保持、掩码版本不升",
            "冻结": None,
        }
    if _整数(冻["掩码版本"]) != _整数(旧版本):
        _记事件(conn, 设备键, "拒热改", 旧版本,
                说明=f"冻结版本不锁步：冻结{冻['掩码版本']} 掩码账{旧版本}")
        return {
            "放行": False,
            "原因": (
                f"冻结凭证版本不锁步（冻结 {冻['掩码版本']}，掩码账 {旧版本}）："
                "整拒，旧对齐保持、掩码版本不升"
            ),
            "冻结": 冻,
        }
    现哈希 = 字段哈希(旧字段 or [])
    if (冻["模式"] or "") != (旧模式 or "") or (冻["字段哈希"] or "") != 现哈希:
        _记事件(conn, 设备键, "拒热改", 旧版本, 说明="字段列表哈希不符")
        return {
            "放行": False,
            "原因": "冻结凭证字段列表哈希不符：整拒，旧对齐保持、掩码版本不升",
            "冻结": 冻,
        }
    return {"放行": True, "原因": "", "冻结": 冻}


def 消化冻结(conn, 编号: int) -> None:
    conn.execute(
        f"UPDATE {表} SET 状态=?, 消化时=? WHERE 编号=?",
        (状态_已消化, 现在(), 编号),
    )
    _记事件(conn, "", "消化冻结", 0, 说明=f"编号{编号}")


def 热改掩码放行(conn, 键: str = "") -> bool:
    """兼容口：真闸在 核热改；此处仅按当前掩码账与冻结表回放行与否。"""
    if conn is None or not 键:
        return False
    try:
        行 = conn.execute("SELECT * FROM 掩码表 WHERE 设备键=?", (键,)).fetchone()
    except Exception:
        return False
    if not 行:
        return True
    闸 = 核热改(conn, 键, _整数(行["版本"]), 行["模式"], _解析(行["字段"], []))
    return bool(闸["放行"])


def 删冻结(conn, 设备键: str) -> dict:
    """删除该设备当前冻结行（证据删除手段）；热改随即失败闭。"""
    旧 = 取冻结(conn, 设备键)
    删 = conn.execute(
        f"DELETE FROM {表} WHERE 设备键=? AND 状态=?",
        (设备键, 状态_冻结),
    ).rowcount
    _记事件(conn, 设备键, "删冻结", _整数(旧["掩码版本"]) if 旧 else 0,
            说明=f"删除 {删} 行；此后热改失败闭")
    return {"ok": True, "删除数": 删}


def 开解冻票(conn, 设备键: str, 掩码版本: int | None = None) -> dict:
    """开一次性解冻票：仅作证据重钉，不授权改掩码。"""
    if not 设备键:
        return {"ok": False, "原因": "设备键为空"}
    行 = conn.execute("SELECT * FROM 掩码表 WHERE 设备键=?", (设备键,)).fetchone()
    if not 行:
        return {"ok": False, "原因": "尚未设置掩码，无证据可重钉"}
    版本 = _整数(行["版本"])
    if 掩码版本 is not None and _整数(掩码版本) != 版本:
        return {"ok": False, "原因": f"掩码版本不锁步（请求 {掩码版本}，当前 {版本}）"}
    字段 = _解析(行["字段"], [])
    哈希 = 字段哈希(字段)
    if 版本 < 1 or not 哈希 or (行["模式"] == 模式_字段集 and not 字段):
        return {"ok": False, "原因": "不得冻结空：当前掩码无有效证据"}
    票号 = "UF-" + uuid.uuid4().hex[:10]
    conn.execute(
        f"INSERT INTO {票表}(票号,设备键,掩码版本,字段哈希,状态,开票时,用时,用途) "
        "VALUES(?,?,?,?,?,?,'','证据重钉')",
        (票号, 设备键, 版本, 哈希, 票_未用, 现在()),
    )
    _记事件(conn, 设备键, "开解冻票", 版本, 说明=票号)
    return {"ok": True, "票号": 票号, "掩码版本": 版本, "字段哈希": 哈希, "状态": 票_未用}


def 用解冻票(conn, 设备键: str, 票号: str) -> dict:
    """解冻重钉：票一次性；重复提交/错设备/版本或哈希不符 → 失败闭。"""
    票 = 取票(conn, 票号)
    if not 票:
        return {"ok": False, "原因": "解冻票不存在：失败闭"}
    if (票["设备键"] or "") != (设备键 or ""):
        return {"ok": False, "原因": "邻设备解冻票禁止串用：失败闭"}
    if (票["状态"] or "") != 票_未用:
        return {"ok": False, "原因": "解冻票已用：一次性，重复提交失败闭"}
    行 = conn.execute("SELECT * FROM 掩码表 WHERE 设备键=?", (设备键,)).fetchone()
    if not 行:
        return {"ok": False, "原因": "掩码账缺失：失败闭"}
    版本 = _整数(行["版本"])
    字段 = _解析(行["字段"], [])
    哈希 = 字段哈希(字段)
    if _整数(票["掩码版本"]) != 版本 or (票["字段哈希"] or "") != 哈希:
        return {"ok": False, "原因": "解冻票与当前掩码版本/字段列表哈希不符：失败闭"}
    落 = 落冻结(conn, 设备键, 版本, 行["模式"], 字段, 来源="解冻票重钉",
                 说明=f"解冻票 {票号}")
    if not 落.get("ok"):
        return {**落, "原因": "解冻重钉失败：" + 落.get("原因", "")}
    conn.execute(
        f"UPDATE {表} SET 解冻票=? WHERE 编号=?",
        (票号, 落["编号"]),
    )
    conn.execute(
        f"UPDATE {票表} SET 状态=?, 用时=? WHERE 票号=?",
        (票_已用, 现在(), 票号),
    )
    _记事件(conn, 设备键, "解冻重钉", 版本, 说明=票号)
    return {"ok": True, "票号": 票号, "冻结编号": 落["编号"], "掩码版本": 版本}


def 核证(conn, 设备键: str) -> dict:
    """单设备核证：设备键、掩码版本、解冻票有无、valid；两轴分开。"""
    掩 = None
    try:
        掩 = conn.execute("SELECT * FROM 掩码表 WHERE 设备键=?", (设备键,)).fetchone()
    except Exception:
        pass
    掩版本 = _整数(掩["版本"]) if 掩 else 0
    掩模式 = 掩["模式"] if 掩 else 模式_字段集
    掩字段 = _解析(掩["字段"], []) if 掩 else []
    掩哈希 = 字段哈希(掩字段)
    冻 = 取冻结(conn, 设备键)
    有效 = False
    原因 = "无冻结凭证：热改禁止、对影验不通过"
    if 冻:
        冻版本 = _整数(冻["掩码版本"])
        if 冻版本 != 掩版本:
            原因 = f"冻结版本 {冻版本} 与掩码版本 {掩版本} 不锁步"
        elif (冻["字段哈希"] or "") != 掩哈希:
            原因 = "冻结字段列表哈希与当前掩码不符"
        elif (冻["模式"] or "") != (掩模式 or ""):
            原因 = "冻结掩码模式与当前掩码不符"
        else:
            有效 = True
            原因 = ""
    票有无 = bool(冻 and (冻["解冻票"] or ""))
    if not 票有无:
        try:
            未用 = conn.execute(
                f"SELECT COUNT(*) n FROM {票表} WHERE 设备键=? AND 状态=?",
                (设备键, 票_未用),
            ).fetchone()["n"]
            票有无 = bool(未用)
        except Exception:
            pass
    判版 = 0
    判时 = ""
    try:
        影 = conn.execute(
            "SELECT 判定掩码版, 判定时 FROM 影子台 WHERE 设备键=?", (设备键,)
        ).fetchone()
        if 影:
            判版 = _整数(影["判定掩码版"])
            判时 = 影["判定时"] or ""
    except Exception:
        pass
    # 两轴分开报：版本是否已升（掩码版本领先判定）、对齐是否已按当前版本重算。
    版本已升 = 掩版本 > 判版
    对齐已重算 = bool(判时) and 判版 == 掩版本 and 掩版本 >= 1
    最近事件 = []
    try:
        最近事件 = [
            dict(r) for r in conn.execute(
                f"SELECT * FROM {事件表} WHERE 设备键=? ORDER BY 编号 DESC LIMIT 6",
                (设备键,),
            )
        ]
    except Exception:
        pass
    return {
        "设备键": 设备键,
        "掩码版本": 掩版本,
        "掩码模式": 掩模式,
        "掩码字段": 掩字段,
        "字段哈希": 掩哈希,
        "冻结编号": 冻["编号"] if 冻 else None,
        "冻结版本": _整数(冻["掩码版本"]) if 冻 else None,
        "冻结字段哈希": 冻["字段哈希"] if 冻 else "",
        "解冻票有无": 票有无,
        "解冻票": (冻["解冻票"] or "") if 冻 else "",
        "valid": 有效,
        "原因": 原因,
        "冻结时": 冻["冻结时"] if 冻 else "",
        "冻结来源": 冻["来源"] if 冻 else "",
        "空集语义": 空集语义(掩模式, 掩字段),
        "版本已升": 版本已升,
        "对齐已重算": 对齐已重算,
        "判定掩码版": 判版,
        "判定时": 判时,
        "最近事件": 最近事件,
        "证据臂": 证据臂,
    }


def 查现场(conn, 键: str | None = None) -> dict:
    """核证现场：掩码冻结凭证行 + 设备级核证（设备键、版本、票、valid）。"""
    rows = []
    try:
        rows = [dict(r) for r in conn.execute(
            f"SELECT * FROM {表} ORDER BY 编号 DESC LIMIT 40"
        )]
    except Exception:
        rows = []
    if 键:
        rows = [r for r in rows if 键 == str(r.get("设备键"))]
    设备们 = []
    try:
        设备们 = [r["设备键"] for r in conn.execute("SELECT 设备键 FROM 掩码表 ORDER BY 设备键")]
    except Exception:
        设备们 = []
    if 键:
        设备们 = [k for k in 设备们 if k == 键]
    核 = [核证(conn, k) for k in 设备们]
    票们 = []
    try:
        票们 = [dict(r) for r in conn.execute(
            f"SELECT * FROM {票表} ORDER BY 开票时 DESC LIMIT 40"
        )]
    except Exception:
        票们 = []
    if 键:
        票们 = [t for t in 票们 if 键 == str(t.get("设备键"))]
    return {
        "证明": rows,
        "核证": 核,
        "解冻票": 票们,
        "闸口": "热改掩码放行",
        "接写": True,
        "nn": "30",
        "kind": "mask-freeze",
        "证据臂": 证据臂,
        "空集语义": [{"设备键": x["设备键"], "掩码版本": x["掩码版本"], "语义": x["空集语义"]} for x in 核],
        "valid": bool(核) and all(x["valid"] for x in 核),
    }


def 巡检包(payload: dict | None = None) -> dict:
    base = {
        "kind": "mask-freeze",
        "nn": "30",
        "证据臂": 证据臂,
        "linked": True,
        "enforce": True,
        "matrix": [i * i for i in range(12)],
        "slots": [f"s-{i}" for i in range(16)],
    }
    if payload:
        base.update(payload)
    return base


def 现场摘要() -> dict:
    return {
        "nn": "30",
        "mod": "掩码冻结凭证",
        "table": 表,
        "证据臂": 证据臂,
        "checklist": list(range(24)),
        "vectors": [{"k": i, "v": i * 3} for i in range(18)],
    }


def 初始化(conn) -> None:
    conn.execute(
        f"CREATE TABLE IF NOT EXISTS {表} ("
        "编号 INTEGER PRIMARY KEY AUTOINCREMENT, "
        "设备键 TEXT NOT NULL DEFAULT '', "
        "掩码版本 INTEGER NOT NULL DEFAULT 0, "
        "模式 TEXT NOT NULL DEFAULT '', "
        "字段 TEXT NOT NULL DEFAULT '[]', "
        "字段哈希 TEXT NOT NULL DEFAULT '', "
        "冻结时 TEXT NOT NULL DEFAULT '', "
        "状态 TEXT NOT NULL DEFAULT '冻结', "
        "来源 TEXT NOT NULL DEFAULT '', "
        "消化时 TEXT NOT NULL DEFAULT '', "
        "解冻票 TEXT NOT NULL DEFAULT '', "
        "说明 TEXT NOT NULL DEFAULT '', "
        "空集语义 TEXT NOT NULL DEFAULT '')"
    )
    conn.execute(
        f"CREATE TABLE IF NOT EXISTS {票表} ("
        "票号 TEXT PRIMARY KEY, "
        "设备键 TEXT NOT NULL, "
        "掩码版本 INTEGER NOT NULL, "
        "字段哈希 TEXT NOT NULL, "
        "状态 TEXT NOT NULL DEFAULT '未用', "
        "开票时 TEXT NOT NULL, "
        "用时 TEXT NOT NULL DEFAULT '', "
        "用途 TEXT NOT NULL DEFAULT '证据重钉')"
    )
    conn.execute(
        f"CREATE TABLE IF NOT EXISTS {事件表} ("
        "编号 INTEGER PRIMARY KEY AUTOINCREMENT, "
        "设备键 TEXT NOT NULL DEFAULT '', "
        "事件 TEXT NOT NULL DEFAULT '', "
        "掩码版本 INTEGER NOT NULL DEFAULT 0, "
        "对齐态 TEXT NOT NULL DEFAULT '', "
        "版本已升 INTEGER NOT NULL DEFAULT 0, "
        "对齐已重算 INTEGER NOT NULL DEFAULT 0, "
        "时刻 TEXT NOT NULL DEFAULT '', "
        "说明 TEXT NOT NULL DEFAULT '')"
    )


def 登记证明(conn=None, **kwargs) -> str:
    """兼容口：冻结登记已并入 落冻结；此处返回空串，不造第二真相。"""
    return ""
