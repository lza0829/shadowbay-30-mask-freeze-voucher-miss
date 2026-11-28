"""影子部分对齐自动化：掩码内外差异对照、并发失败闭、即时重算、对影验同源。"""

import os
import sys
import tempfile
from pathlib import Path

根 = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(根))

数据目录 = tempfile.mkdtemp(prefix="影湾测-")
os.environ["数据目录"] = 数据目录
os.environ["预置目录"] = str(根.parent / "fixtures")

import pytest  
from fastapi.testclient import TestClient  

from app.main import app  
from app.modules import 影子部分对齐 as 掩码  
from app.db import 库路径 as _库路径

键 = "dev-bay-01"
期望 = {"mode": "edge", "interval_sec": 30, "relay": "on"}
上报多诊断 = {
    **期望,
    "diag": {"code": "E-07", "seq": 12},
}
掩码三字段 = ["mode", "interval_sec", "relay"]


@pytest.fixture()
def 客():
    with TestClient(app) as c:
        yield c
        
        库 = str(_库路径)
        if os.path.exists(库):
            import sqlite3

            s = sqlite3.connect(库)
            for _t in (
                "影子台",
                "掩码表",
                "掩码版史",
                "设备册",
                "掩码冻结凭证表",
                "解冻票表",
                "掩码冻结事件表",
            ):
                try:
                    s.execute(f"DELETE FROM {_t}")
                except sqlite3.OperationalError:
                    pass
            s.commit()
            s.close()


def 入册并设掩码(客, 字段=掩码三字段, 模式=掩码.模式_字段集):
    客.post("/设备册", json={"设备键": 键, "别名": "湾口探针甲"})
    return 客.post("/掩码口", json={"设备键": 键, "掩码模式": 模式, "掩码字段": 字段})


def 当前版(客):
    return 客.get(f"/掩码口?设备键={键}").json()["掩码版"]


def 上报(客, 载荷, 版=None):
    return 客.post(
        "/影子台/上报",
        json={"设备键": 键, "上报载荷": 载荷, "掩码版": 当前版(客) if 版 is None else 版},
    )





def test_字段集掩码外差异不影响已齐():
    r = 掩码.字段差异(期望, 上报多诊断, 掩码.模式_字段集, 掩码三字段)
    assert r["对齐态"] == 掩码.对齐_部分
    assert r["掩码内差异"] == []
    assert r["掩码外差异"] == ["diag.code", "diag.seq"]
    assert r["掩码外仅差"] is True
    assert r["差异字段"] == ["diag.code", "diag.seq"]


def test_字段集掩码内差异未齐():
    r = 掩码.字段差异(期望, {**期望, "mode": "cloud"}, 掩码.模式_字段集, 掩码三字段)
    assert r["对齐态"] == 掩码.对齐_未齐
    assert r["掩码内差异"] == ["mode"]
    assert r["掩码外差异"] == []
    assert r["差异字段"] == ["mode"]


def test_掩码内外同时差异():
    r = 掩码.字段差异(
        期望, {**期望, "mode": "cloud", "diag": {"code": "E-07"}}, 掩码.模式_字段集, 掩码三字段
    )
    assert r["对齐态"] == 掩码.对齐_未齐
    assert r["掩码内差异"] == ["mode"]
    assert r["掩码外差异"] == ["diag.code"]
    assert set(r["差异字段"]) == {"mode", "diag.code"}


def test_整单模式要求全等():
    r = 掩码.字段差异(期望, 上报多诊断, 掩码.模式_整单, 掩码三字段)
    assert r["对齐态"] == 掩码.对齐_未齐
    assert r["差异字段"] == ["diag.code", "diag.seq"]
    r2 = 掩码.字段差异(期望, 期望, 掩码.模式_整单, [])
    assert r2["对齐态"] == 掩码.对齐_已齐


def test_空掩码失败闭与整单空集明确语义():
    v = 掩码.校验掩码(掩码.模式_字段集, [])
    assert v["valid"] is False and "失败闭" in v["原因"]
    v2 = 掩码.校验掩码(掩码.模式_整单, [])
    assert v2["valid"] is True and "掩码字段只作展示" in v2["语义"]
    v3 = 掩码.校验掩码(掩码.模式_字段集, ["a", "a", " .b "])
    assert v3["valid"] is False


def test_可复算_同输入同结论():
    a = 掩码.字段差异(期望, 上报多诊断, 掩码.模式_字段集, 掩码三字段)
    b = 掩码.字段差异(期望, 上报多诊断, 掩码.模式_字段集, list(掩码三字段))
    assert 掩码.序列(a["差异字段"]) == 掩码.序列(b["差异字段"])
    assert a["对齐态"] == b["对齐态"]





def test_未设掩码即失败闭(客):
    客.post("/设备册", json={"设备键": 键, "别名": "甲"})
    m = 客.get(f"/掩码口?设备键={键}").json()
    assert m["valid"] is False
    assert m["对齐态"] == 掩码.对齐_无效
    assert 客.get("/对影验").json()[0]["通过"] is False


def test_空掩码落库失败闭(客):
    客.post("/设备册", json={"设备键": 键, "别名": "甲"})
    r = 客.post("/掩码口", json={"设备键": 键, "掩码模式": "字段集", "掩码字段": []})
    assert r.status_code == 422
    assert 客.get(f"/掩码口?设备键={键}").json()["掩码版"] == 0


def test_期望上报差一个掩码外键为部分已齐(客):
    入册并设掩码(客)
    客.post("/影子台/期望", json={"设备键": 键, "期望载荷": 期望})
    r = 上报(客, 上报多诊断)
    assert r.status_code == 200
    assert r.json()["对齐态"] == "部分已齐"
    m = 客.get(f"/掩码口?设备键={键}").json()
    assert m["对齐态"] == "部分已齐"
    assert m["掩码内差异"] == []
    assert m["掩码外差异"] == ["diag.code", "diag.seq"]
    assert m["valid"] is True


def test_对影验差异字段与掩码口一致(客):
    入册并设掩码(客)
    客.post("/影子台/期望", json={"设备键": 键, "期望载荷": 期望})
    上报(客, 上报多诊断)
    验 = 客.get("/对影验").json()[0]
    m = 客.get(f"/掩码口?设备键={键}").json()
    assert 验["差异字段"] == m["差异字段"]
    assert 验["掩码内差异"] == m["掩码内差异"]
    assert 验["掩码外差异"] == m["掩码外差异"]
    assert 验["对齐态"] == m["对齐态"]
    assert 验["通过"] is True


def test_掩码内差异则对影验不过(客):
    入册并设掩码(客)
    客.post("/影子台/期望", json={"设备键": 键, "期望载荷": 期望})
    上报(客, {**期望, "mode": "cloud", "diag": {"code": "E-07"}})
    assert 客.get("/对影验").json()[0]["通过"] is False





def test_旧掩码版上报失败闭(客):
    入册并设掩码(客)
    旧 = 当前版(客)
    客.post("/掩码口", json={"设备键": 键, "掩码模式": "字段集", "掩码字段": ["mode"]})
    r = 上报(客, 上报多诊断, 版=旧)
    assert r.status_code == 409
    assert "失败闭" in r.json()["detail"]
    
    assert 客.get(f"/掩码口?设备键={键}").json()["上报版"] == 0


def test_改掩码当下重算不等下次上报(客):
    入册并设掩码(客)
    客.post("/影子台/期望", json={"设备键": 键, "期望载荷": 期望})
    上报(客, 上报多诊断)
    assert 客.get(f"/掩码口?设备键={键}").json()["对齐态"] == "部分已齐"
    
    r = 客.post("/掩码口", json={"设备键": 键, "掩码模式": "字段集", "掩码字段": ["mode"]})
    assert r.status_code == 200
    m = 客.get(f"/掩码口?设备键={键}").json()
    assert m["对齐态"] == "部分已齐"
    assert m["掩码版"] == 2
    
    r2 = 客.post("/掩码口", json={"设备键": 键, "掩码模式": "字段集", "掩码字段": ["mode", "diag.code"]})
    m2 = 客.get(f"/掩码口?设备键={键}").json()
    assert m2["对齐态"] == "未齐"
    assert m2["掩码内差异"] == ["diag.code"]
    
    for 行 in 客.get("/影子台").json():
        if 行["设备键"] == 键:
            assert 行["掩码口"]["对齐态"] == "未齐"


def test_期望写入携带旧掩码版失败闭(客):
    入册并设掩码(客)
    旧 = 当前版(客)
    客.post("/掩码口", json={"设备键": 键, "掩码模式": "字段集", "掩码字段": ["mode"]})
    r = 客.post("/影子台/期望", json={"设备键": 键, "期望载荷": 期望, "掩码版": 旧})
    assert r.status_code == 409


def test_上报缺掩码版失败闭(客):
    入册并设掩码(客)
    r = 客.post("/影子台/上报", json={"设备键": 键, "上报载荷": 期望})
    assert r.status_code == 422


def test_掩码版本史可保存与读取(客):
    入册并设掩码(客)
    客.post("/掩码口", json={"设备键": 键, "掩码模式": "字段集", "掩码字段": ["mode"]})
    史 = 客.get(f"/掩码口/版本史?设备键={键}").json()
    assert [x["版本"] for x in 史] == [2, 1]
    assert 掩码三字段 == 掩码.解析文(史[1]["字段"], [])
    assert ["mode"] == 掩码.解析文(史[0]["字段"], [])


def test_整单模式经接口全等才通过(客):
    入册并设掩码(客, 字段=[], 模式=掩码.模式_整单)
    客.post("/影子台/期望", json={"设备键": 键, "期望载荷": 期望})
    上报(客, 上报多诊断)
    m = 客.get(f"/掩码口?设备键={键}").json()
    assert m["valid"] is True
    assert m["对齐态"] == "未齐"
    assert m["掩码字段"] == []
    assert 客.get("/对影验").json()[0]["通过"] is False
