from datetime import datetime, timezone

from app.db import 连接

STUBS = [
    "影子冲突仲裁",
    "指令幂等键",
    "在途超时作废",
    "补投序缺口",
    "凭证宽限期",
    "期望版本钉",
    "上报晚到",
    "多端共册",
    "网关代理转发",
    "指令优先级插队",
    "离线容量闸",
    "轮换双持窗",
    "补投失败隔离",
    "设备吊销涟漪",
    "遥测旁路",
    "指令回执分叉",
    "期望回滚",
    "指纹吊销清单",
    "边缘缓冲溢出",
]

建表 = """
CREATE TABLE IF NOT EXISTS 掩码冻结凭证表 (
  编号 INTEGER PRIMARY KEY AUTOINCREMENT,
  设备键 TEXT NOT NULL DEFAULT '',
  掩码版本 INTEGER NOT NULL DEFAULT 0,
  模式 TEXT NOT NULL DEFAULT '',
  字段 TEXT NOT NULL DEFAULT '[]',
  字段哈希 TEXT NOT NULL DEFAULT '',
  冻结时 TEXT NOT NULL DEFAULT '',
  状态 TEXT NOT NULL DEFAULT '冻结',
  来源 TEXT NOT NULL DEFAULT '',
  消化时 TEXT NOT NULL DEFAULT '',
  解冻票 TEXT NOT NULL DEFAULT '',
  说明 TEXT NOT NULL DEFAULT '',
  空集语义 TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS 解冻票表 (
  票号 TEXT PRIMARY KEY,
  设备键 TEXT NOT NULL,
  掩码版本 INTEGER NOT NULL,
  字段哈希 TEXT NOT NULL,
  状态 TEXT NOT NULL DEFAULT '未用',
  开票时 TEXT NOT NULL,
  用时 TEXT NOT NULL DEFAULT '',
  用途 TEXT NOT NULL DEFAULT '证据重钉'
);
CREATE TABLE IF NOT EXISTS 掩码冻结事件表 (
  编号 INTEGER PRIMARY KEY AUTOINCREMENT,
  设备键 TEXT NOT NULL DEFAULT '',
  事件 TEXT NOT NULL DEFAULT '',
  掩码版本 INTEGER NOT NULL DEFAULT 0,
  对齐态 TEXT NOT NULL DEFAULT '',
  版本已升 INTEGER NOT NULL DEFAULT 0,
  对齐已重算 INTEGER NOT NULL DEFAULT 0,
  时刻 TEXT NOT NULL DEFAULT '',
  说明 TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS 掩码冻结凭证_设备键 ON 掩码冻结凭证表(设备键, 状态);

CREATE TABLE IF NOT EXISTS 设备册 (
  设备键 TEXT PRIMARY KEY,
  别名 TEXT NOT NULL,
  在线 TEXT NOT NULL DEFAULT '离线',
  凭证指纹 TEXT NOT NULL,
  入册时 TEXT NOT NULL,
  更新时 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 影子台 (
  设备键 TEXT PRIMARY KEY,
  期望载荷 TEXT NOT NULL DEFAULT '{}',
  上报载荷 TEXT NOT NULL DEFAULT '{}',
  对齐态 TEXT NOT NULL DEFAULT '未齐',
  差异字段 TEXT NOT NULL DEFAULT '[]',
  判定掩码版 INTEGER NOT NULL DEFAULT 0,
  判定时 TEXT NOT NULL DEFAULT '',
  期望版 INTEGER NOT NULL DEFAULT 0,
  上报版 INTEGER NOT NULL DEFAULT 0,
  更新时 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 掩码表 (
  设备键 TEXT PRIMARY KEY,
  模式 TEXT NOT NULL DEFAULT '字段集',
  字段 TEXT NOT NULL DEFAULT '[]',
  版本 INTEGER NOT NULL DEFAULT 0,
  更新时 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 掩码版史 (
  设备键 TEXT NOT NULL,
  版本 INTEGER NOT NULL,
  模式 TEXT NOT NULL,
  字段 TEXT NOT NULL,
  存档时 TEXT NOT NULL,
  PRIMARY KEY (设备键, 版本)
);
CREATE TABLE IF NOT EXISTS 指令廊 (
  令号 TEXT PRIMARY KEY,
  设备键 TEXT NOT NULL,
  动作 TEXT NOT NULL,
  载荷 TEXT NOT NULL DEFAULT '{}',
  状态 TEXT NOT NULL DEFAULT '在途',
  凭证指纹 TEXT NOT NULL DEFAULT '',
  下发时 TEXT NOT NULL,
  闭环时 TEXT NOT NULL DEFAULT '',
  说明 TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS 补投条 (
  条号 TEXT PRIMARY KEY,
  设备键 TEXT NOT NULL,
  令号 TEXT NOT NULL,
  序 INTEGER NOT NULL,
  状态 TEXT NOT NULL DEFAULT '积压',
  入条时 TEXT NOT NULL,
  补投时 TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS 凭证轮 (
  轮号 TEXT PRIMARY KEY,
  设备键 TEXT NOT NULL,
  旧指纹 TEXT NOT NULL,
  新指纹 TEXT NOT NULL,
  生效时 TEXT NOT NULL,
  说明 TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS 空桩 (
  名 TEXT PRIMARY KEY,
  状态 TEXT NOT NULL DEFAULT '空桩'
);
"""


def 现在() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def 初始化库() -> None:
    c = 连接()
    c.executescript(建表)
    列们 = {r["name"] for r in c.execute("PRAGMA table_info(影子台)").fetchall()}
    补列 = {
        "差异字段": "TEXT NOT NULL DEFAULT '[]'",
        "判定掩码版": "INTEGER NOT NULL DEFAULT 0",
        "判定时": "TEXT NOT NULL DEFAULT ''",
    }
    for 列名, 声明 in 补列.items():
        if 列名 not in 列们:
            c.execute(f"ALTER TABLE 影子台 ADD COLUMN {列名} {声明}")
    冻列们 = {r["name"] for r in c.execute("PRAGMA table_info(掩码冻结凭证表)").fetchall()}
    冻补列 = {
        "设备键": "TEXT NOT NULL DEFAULT ''",
        "掩码版本": "INTEGER NOT NULL DEFAULT 0",
        "模式": "TEXT NOT NULL DEFAULT ''",
        "字段": "TEXT NOT NULL DEFAULT '[]'",
        "字段哈希": "TEXT NOT NULL DEFAULT ''",
        "冻结时": "TEXT NOT NULL DEFAULT ''",
        "状态": "TEXT NOT NULL DEFAULT '冻结'",
        "来源": "TEXT NOT NULL DEFAULT ''",
        "消化时": "TEXT NOT NULL DEFAULT ''",
        "解冻票": "TEXT NOT NULL DEFAULT ''",
        "说明": "TEXT NOT NULL DEFAULT ''",
        "空集语义": "TEXT NOT NULL DEFAULT ''",
    }
    for 列名, 声明 in 冻补列.items():
        if 列名 not in 冻列们:
            c.execute(f"ALTER TABLE 掩码冻结凭证表 ADD COLUMN {列名} {声明}")
    c.execute("DELETE FROM 空桩")
    c.executemany("INSERT INTO 空桩(名, 状态) VALUES (?, ?)", [(s, "空桩") for s in STUBS])
    from app.modules import 掩码冻结凭证 as _bf

    _bf.初始化(c)
    c.commit()
    c.close()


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

