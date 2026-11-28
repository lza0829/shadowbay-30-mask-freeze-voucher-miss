"""影子部分对齐：字段掩码、对齐判定与即时复算。

语义：

- 字段集：仅比较掩码内字段；掩码外差异不影响已齐，记作「部分已齐」。
- 整单：仍要求期望与上报 JSON 全等才已齐，掩码字段只作展示。
- 字段集空掩码失败闭；整单空掩码合法，但语义写明「掩码仅展示」。
"""

import copy
import json
from contextlib import contextmanager

from app.db import 连接
from app.seed import 现在

模式_字段集 = "字段集"
模式_整单 = "整单"
可选模式 = (模式_字段集, 模式_整单)

语义 = {
    模式_字段集: "字段集对齐——仅比较掩码内字段；掩码外差异不影响已齐（记作部分已齐）。掩码空集失败闭。",
    模式_整单: "整单全等——仍要求期望与上报 JSON 全等才已齐；掩码字段只作展示。",
}

对齐_已齐 = "已齐"
对齐_部分 = "部分已齐"
对齐_未齐 = "未齐"
对齐_无效 = "掩码无效"


class _缺类:
    """字段缺失哨兵；与 null 区分。"""

    def __repr__(self):  
        return "（缺）"


缺 = _缺类()


def 序列(值) -> str:
    return json.dumps(值, ensure_ascii=False, sort_keys=True)


def 解析文(文, 默认):
    if 文 is None or 文 == "":
        return 默认
    try:
        return json.loads(文)
    except (TypeError, ValueError):
        return 默认


def 校验掩码(模式: str, 字段) -> dict:
    """掩码校验口：空掩码在字段集模式下失败闭；整单模式下明确语义。"""
    原因 = []
    if 模式 not in 可选模式:
        原因.append(f"未知掩码模式：{模式!r}，可选 {模式_字段集}/{模式_整单}")
    原字段 = 字段 if isinstance(字段, list) else []
    if not isinstance(字段, list):
        原因.append("掩码字段须为字符串数组")
    正字段 = []
    for f in 原字段:
        if not isinstance(f, str):
            原因.append(f"掩码字段须为字符串：{f!r}")
            continue
        f = f.strip()
        if not f:
            原因.append("掩码字段不得为空串")
            continue
        if f.startswith(".") or f.endswith(".") or ".." in f:
            原因.append(f"掩码字段路径非法：{f!r}")
            continue
        if f in 正字段:
            原因.append(f"掩码字段重复：{f!r}")
            continue
        正字段.append(f)
    if 模式 == 模式_字段集 and not 正字段:
        原因.append("字段集模式掩码为空：失败闭，不判定已齐（确需整单全等请显式改用整单模式）")
    有效 = not 原因
    模式文 = 模式 if 模式 in 可选模式 else 模式_字段集
    return {
        "valid": 有效,
        "原因": "；".join(原因),
        "模式": 模式文,
        "字段": 正字段,
        "语义": 语义.get(模式, ""),
    }


def 读取掩码(c, 设备键: str) -> dict:
    行 = c.execute("SELECT * FROM 掩码表 WHERE 设备键=?", (设备键,)).fetchone()
    if not 行:
        return {
            "设备键": 设备键,
            "模式": 模式_字段集,
            "字段": [],
            "版本": 0,
            "更新时": "",
            "valid": False,
            "原因": "尚未设置掩码：字段集空集失败闭",
            "语义": 语义[模式_字段集],
        }
    字段 = 解析文(行["字段"], [])
    校 = 校验掩码(行["模式"], 字段)
    return {
        "设备键": 设备键,
        "模式": 行["模式"],
        "字段": 校["字段"],
        "版本": 行["版本"],
        "更新时": 行["更新时"],
        "valid": 校["valid"],
        "原因": 校["原因"],
        "语义": 校["语义"],
    }


def _取(载荷, 路径: str):
    当前 = 载荷
    for 段 in 路径.split("."):
        if not isinstance(当前, dict) or 段 not in 当前:
            return 缺
        当前 = 当前[段]
    return 当前


def _值等(左, 右) -> bool:
    if 左 is 缺 or 右 is 缺:
        return 左 is 右
    if isinstance(左, bool) or isinstance(右, bool):
        return isinstance(左, bool) and isinstance(右, bool) and 左 == 右
    if isinstance(左, dict) and isinstance(右, dict):
        if set(左) != set(右):
            return False
        return all(_值等(左[k], 右[k]) for k in 左)
    if isinstance(左, list) and isinstance(右, list):
        return len(左) == len(右) and all(_值等(a, b) for a, b in zip(左, 右))
    return 左 == 右


def _递归差异(期望, 上报, 前缀: str = "") -> list:
    """返回整单差异字段路径；递归到叶子。"""
    差 = []
    if isinstance(期望, dict) and isinstance(上报, dict):
        for k in sorted(set(期望) | set(上报), key=str):
            路径 = f"{前缀}.{k}" if 前缀 else str(k)
            在期 = k in 期望
            在报 = k in 上报
            if 在期 and 在报:
                差.extend(_递归差异(期望[k], 上报[k], 路径))
            elif 在期 or 在报:
                有值 = 期望[k] if 在期 else 上报[k]
                if isinstance(有值, dict) and 有值:
                    差.extend(_递归差异(有值 if 在期 else {}, {} if 在期 else 有值, 路径))
                else:
                    差.append(路径)
    elif not _值等(期望, 上报):
        if 前缀:
            差.append(前缀)
    return 差


def _清空父层(节: dict) -> dict:
    """自底向上删除因掩码剔除而变空的中间对象，避免空壳伪装成差异。"""
    if not isinstance(节, dict):
        return 节
    删 = []
    for k, v in list(节.items()):
        v2 = _清空父层(v)
        if isinstance(v2, dict) and not v2:
            删.append(k)
        else:
            节[k] = v2
    for k in 删:
        del 节[k]
    return 节


def _剔除(载荷, 掩码字段: list):
    """去掉掩码路径后的副本（含因剔除而变空的父层），用于掩码外差异对照。"""
    if not isinstance(载荷, dict) or not 掩码字段:
        return copy.deepcopy(载荷)
    副本 = copy.deepcopy(载荷)
    for f in 掩码字段:
        段 = f.split(".")
        当前 = 副本
        for p in 段[:-1]:
            if not isinstance(当前, dict) or not isinstance(当前.get(p), dict):
                当前 = None
                break
            当前 = 当前[p]
        if isinstance(当前, dict):
            当前.pop(段[-1], None)
    return _清空父层(副本)


def _在掩码(路径: str, 掩码字段: list) -> bool:
    for f in 掩码字段:
        if 路径 == f or 路径.startswith(f + "."):
            return True
    return False


def _明细(期望, 上报, 路径们: list, 掩码字段: list) -> list:
    结果 = []
    for 路径 in 路径们:
        期值 = _取(期望, 路径)
        报值 = _取(上报, 路径)
        结果.append(
            {
                "字段": 路径,
                "位置": "掩码内" if _在掩码(路径, 掩码字段) else "掩码外",
                "期望": None if 期值 is 缺 else 期值,
                "上报": None if 报值 is 缺 else 报值,
                "期望缺": 期值 is 缺,
                "上报缺": 报值 is 缺,
            }
        )
    return 结果


def 字段差异(期望, 上报, 模式: str, 掩码字段: list, 掩码有效: bool = True) -> dict:
    """纯函数：可复算的对齐判定。"""
    期 = 期望 if isinstance(期望, dict) else {}
    报 = 上报 if isinstance(上报, dict) else {}
    掩码字段 = list(掩码字段 or [])

    掩内 = [f for f in 掩码字段 if not _值等(_取(期, f), _取(报, f))]
    掩外 = _递归差异(_剔除(期, 掩码字段), _剔除(报, 掩码字段))
    全量 = _递归差异(期, 报)

    if not 掩码有效:
        对齐态 = 对齐_无效
        差异字段 = 全量
        备注 = "掩码无效：失败闭，不判定已齐"
    elif 模式 == 模式_整单:
        对齐态 = 对齐_已齐 if not 全量 else 对齐_未齐
        差异字段 = 全量
        备注 = 语义[模式_整单]
    else:
        差异字段 = sorted(set(掩内) | set(掩外), key=str)
        if 掩内:
            对齐态 = 对齐_未齐
            备注 = "掩码内存在差异：" + "、".join(掩内)
        elif 掩外:
            对齐态 = 对齐_部分
            备注 = "掩码内已齐，掩码外有差异：" + "、".join(掩外)
        else:
            对齐态 = 对齐_已齐
            备注 = 语义[模式_字段集]

    return {
        "对齐态": 对齐态,
        "差异字段": 差异字段,
        "掩码内差异": 掩内,
        "掩码外差异": 掩外,
        "掩码外仅差": bool(掩外) and not 掩内,
        "全量差异": 全量,
        "明细": _明细(期, 报, 差异字段, 掩码字段),
        "备注": 备注,
    }


def _算(影, 掩) -> dict:
    期 = 解析文(影["期望载荷"], {})
    报 = 解析文(影["上报载荷"], {})
    结 = 字段差异(期, 报, 掩["模式"], 掩["字段"], 掩["valid"])
    return {
        "设备键": 影["设备键"],
        **结,
        "掩码模式": 掩["模式"],
        "掩码字段": 掩["字段"],
        "掩码版": 掩["版本"],
        "掩码有效": 掩["valid"],
        "掩码原因": 掩["原因"],
        "掩码语义": 掩["语义"],
        "期望载荷": 期,
        "上报载荷": 报,
        "期望版": 影["期望版"],
        "上报版": 影["上报版"],
    }


def 取对齐(c, 设备键: str):
    """读取并即时复算对齐态；掩码口与对影验共用此判定。"""
    影 = c.execute("SELECT * FROM 影子台 WHERE 设备键=?", (设备键,)).fetchone()
    if not 影:
        return None
    掩 = 读取掩码(c, 设备键)
    return _算(影, 掩)


def 刷新对齐(c, 设备键: str):
    """把当前判定写回影子台；掩码变更、期望/上报写入后立即调用。

    对齐落成（已齐/部分已齐）即落冻结凭证；冻结不得为空。
    """
    结 = 取对齐(c, 设备键)
    if 结 is None:
        return None
    c.execute(
        "UPDATE 影子台 SET 对齐态=?, 差异字段=?, 判定掩码版=?, 判定时=? WHERE 设备键=?",
        (结["对齐态"], 序列(结["差异字段"]), 结["掩码版"], 现在(), 设备键),
    )
    from app.modules import 掩码冻结凭证 as _proof

    _proof.落冻结若落成(c, 设备键, 结, 来源="对齐落成")
    return 结


def 按版算对齐(c, 设备键: str, 版本: int):
    """按指定掩码版本复算差异键列表（对影验切换版本用）；版本缺失即失败闭。"""
    影 = c.execute("SELECT * FROM 影子台 WHERE 设备键=?", (设备键,)).fetchone()
    if not 影:
        return None
    史 = c.execute(
        "SELECT * FROM 掩码版史 WHERE 设备键=? AND 版本=?", (设备键, 版本)
    ).fetchone()
    现 = 读取掩码(c, 设备键)
    if not 史:
        结 = _算(影, {**现, "valid": False, "原因": f"掩码版本 {版本} 不在版本史：失败闭"})
        结["掩码版"] = 版本
        return 结
    字段 = 解析文(史["字段"], [])
    掩 = {
        "模式": 史["模式"],
        "字段": 字段,
        "版本": 史["版本"],
        "valid": bool(字段) or 史["模式"] == 模式_整单,
        "原因": "" if (字段 or 史["模式"] == 模式_整单) else "字段集空掩码：失败闭",
        "语义": 语义.get(史["模式"], ""),
    }
    return _算(影, 掩)


def 掩码口(c, 设备键: str) -> dict:
    """掩码口：掩码字段列表、对齐态、差异字段、valid。"""
    结 = 取对齐(c, 设备键)
    if 结 is None:
        return {
            "设备键": 设备键,
            "valid": False,
            "原因": "设备不在册",
            "对齐态": 对齐_无效,
            "掩码字段": [],
            "掩码版": 0,
            "差异字段": [],
            "掩码内差异": [],
            "掩码外差异": [],
        }
    掩 = 读取掩码(c, 设备键)
    return {
        "设备键": 设备键,
        "valid": 掩["valid"],
        "原因": 掩["原因"],
        "语义": 掩["语义"],
        "掩码模式": 掩["模式"],
        "掩码字段": 掩["字段"],
        "掩码版": 掩["版本"],
        "掩码更新时": 掩["更新时"],
        "对齐态": 结["对齐态"],
        "差异字段": 结["差异字段"],
        "掩码内差异": 结["掩码内差异"],
        "掩码外差异": 结["掩码外差异"],
        "明细": 结["明细"],
        "备注": 结["备注"],
        "期望载荷": 结["期望载荷"],
        "上报载荷": 结["上报载荷"],
        "期望版": 结["期望版"],
        "上报版": 结["上报版"],
        "判定掩码版": 结["掩码版"],
    }


def 保存掩码(c, 设备键: str, 模式: str, 字段: list) -> dict:
    """设置/更新掩码：版本自增、版本史落库、即时重算、落冻结。调用方须持写事务。

    热改闸（已有掩码版本≥1）先查冻结凭证表：缺行、版本不锁步、字段哈希不符
    → 整拒，旧对齐与版本均不动。保存成功即消化旧冻结、按新版本落冻结。
    """
    from app.modules import 掩码冻结凭证 as _proof

    旧 = c.execute("SELECT * FROM 掩码表 WHERE 设备键=?", (设备键,)).fetchone()
    if 旧 and int(旧["版本"]) >= 1:
        闸 = _proof.核热改(
            c, 设备键, int(旧["版本"]), 旧["模式"], 解析文(旧["字段"], [])
        )
        if not 闸["放行"]:
            return {"ok": False, "valid": False, "原因": 闸["原因"], "拒绝": True}
    校 = 校验掩码(模式, 字段)
    if not 校["valid"]:
        return {"ok": False, **校}
    版本 = (旧["版本"] + 1) if 旧 else 1
    时 = 现在()
    字段文 = 序列(校["字段"])
    c.execute(
        "INSERT INTO 掩码表(设备键,模式,字段,版本,更新时) VALUES(?,?,?,?,?) "
        "ON CONFLICT(设备键) DO UPDATE SET 模式=excluded.模式,字段=excluded.字段,"
        "版本=excluded.版本,更新时=excluded.更新时",
        (设备键, 校["模式"], 字段文, 版本, 时),
    )
    c.execute(
        "INSERT INTO 掩码版史(设备键,版本,模式,字段,存档时) VALUES(?,?,?,?,?)",
        (设备键, 版本, 校["模式"], 字段文, 时),
    )
    if 旧:
        旧冻 = _proof.取冻结(c, 设备键)
        if 旧冻:
            _proof.消化冻结(c, 旧冻["编号"])
    结 = 刷新对齐(c, 设备键)
    冻 = _proof.落冻结(
        c, 设备键, 版本, 校["模式"], 校["字段"], 来源="掩码保存"
    )
    if not 冻["ok"]:
        raise RuntimeError("掩码保存后落冻结失败：" + 冻["原因"])
    return {
        "ok": True,
        "valid": True,
        "掩码模式": 校["模式"],
        "掩码字段": 校["字段"],
        "掩码版": 版本,
        "冻结编号": 冻["编号"],
        "字段哈希": 冻["字段哈希"],
        "空集语义": _proof.空集语义(校["模式"], 校["字段"]),
        "对齐": 结,
    }


@contextmanager
def 写事务():
    """BEGIN IMMEDIATE：掩码变更与上报串行化，版本不符即失败闭。

    独占写锁在事务开始时取得，读写之间不存在「掩码还没落库就先算对齐」的窗口。
    """
    c = 连接()
    c.isolation_level = None
    try:
        c.execute("BEGIN IMMEDIATE")
        yield c
    except BaseException:
        c.execute("ROLLBACK")
        raise
    else:
        c.execute("COMMIT")
    finally:
        c.close()


def _bf_gate_30(conn=None, 键: str = ""):
    from app.modules import 掩码冻结凭证 as _proof
    ok = _proof.热改掩码放行(conn, 键)
    _ = _proof.登记证明(conn) if hasattr(_proof, "登记证明") else None
    return ok


def _bf_report_30(extra: dict | None = None) -> dict:
    from app.modules import 掩码冻结凭证 as _proof
    data = _proof.巡检包({"scope": "shadowbay", "nn": "30"})
    if extra:
        data.update(extra)
    return data

