"""掩码冻结凭证自动化：热改闸、删冻结负例、解冻票一次性、版本与对齐两轴。"""

import os
import sys
import tempfile
from pathlib import Path

根 = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(根))

os.environ["数据目录"] = tempfile.mkdtemp(prefix="影湾冻结测-")
os.environ["预置目录"] = str(根.parent / "fixtures")

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.db import 库路径

库 = str(库路径)
from app.modules import 影子部分对齐 as 掩码
from app.modules import 掩码冻结凭证 as 冻结

键 = "dev-30-hotedit"
邻键 = "dev-30-neighbor"
期望 = {"mode": "edge", "interval_sec": 30, "relay": "on"}
三字段 = ["mode", "interval_sec", "relay"]


@pytest.fixture()
def 客():
    with TestClient(app) as c:
        yield c
    if os.path.exists(库):
        import sqlite3

        s = sqlite3.connect(库)
        for t in ("影子台", "掩码表", "掩码版史", "设备册", "掩码冻结凭证表", "解冻票表", "掩码冻结事件表"):
            s.execute(f"DELETE FROM {t}")
        s.commit()
        s.close()


def 落成(客, 设备键=键, 字段=三字段, 模式=掩码.模式_字段集, 载荷=None):
    客.post("/设备册", json={"设备键": 设备键, "别名": "冻结探针"})
    r = 客.post("/掩码口", json={"设备键": 设备键, "掩码模式": 模式, "掩码字段": 字段})
    assert r.status_code == 200, r.text
    载 = 载荷 if 载荷 is not None else 期望
    客.post("/影子台/期望", json={"设备键": 设备键, "期望载荷": 载})
    版 = 客.get(f"/掩码口?设备键={设备键}").json()["掩码版"]
    r2 = 客.post("/影子台/上报", json={"设备键": 设备键, "上报载荷": 载, "掩码版": 版})
    assert r2.status_code == 200, r2.text
    return r.json()


def 核证(客, 设备键=键):
    return 客.get(f"/掩码口/核证?设备键={设备键}").json()


def 热改(客, 字段, 设备键=键):
    return 客.post("/掩码口", json={"设备键": 设备键, "掩码模式": 掩码.模式_字段集, "掩码字段": 字段})


def 当前(客, 设备键=键):
    return 客.get(f"/掩码口?设备键={设备键}").json()


def test_对齐落成即落冻结且与掩码版本锁步(客):
    落成(客)
    k = 核证(客)
    assert k["valid"] is True
    assert k["设备键"] == 键
    assert k["掩码版本"] == 1
    assert k["冻结版本"] == 1
    assert k["字段哈希"] == 冻结.字段哈希(三字段)
    assert k["解冻票有无"] is False
    assert k["版本已升"] is False and k["对齐已重算"] is True


def test_掩码保存成功即落冻结(客):
    客.post("/设备册", json={"设备键": 键, "别名": "甲"})
    r = 客.post("/掩码口", json={"设备键": 键, "掩码模式": "字段集", "掩码字段": 三字段})
    assert r.status_code == 200
    assert r.json()["冻结编号"]
    k = 核证(客)
    assert k["valid"] is True and k["掩码版本"] == 1


def test_有冻结时热改放行并消化旧冻结(客):
    落成(客)
    旧编号 = 核证(客)["冻结编号"]
    r = 热改(客, ["mode"])
    assert r.status_code == 200, r.text
    assert r.json()["掩码版"] == 2
    k = 核证(客)
    assert k["valid"] is True
    assert k["掩码版本"] == 2 and k["冻结版本"] == 2
    assert k["冻结编号"] != 旧编号


def test_删冻结后热改整拒且旧对齐与版本不动(客):
    落成(客)
    before = 当前(客)
    r = 客.post("/掩码口/删冻结", json={"设备键": 键})
    assert r.status_code == 200 and r.json()["删除数"] == 1
    k = 核证(客)
    assert k["valid"] is False and k["冻结编号"] is None and "无冻结" in k["原因"]

    r2 = 热改(客, ["mode"])
    assert r2.status_code == 409
    body = r2.json()["detail"]
    assert body["拒绝"] == "热改掩码" and body["旧对齐保持"] is True
    after = 当前(客)
    assert after["掩码版"] == before["掩码版"]
    assert after["对齐态"] == before["对齐态"]
    assert after["差异字段"] == before["差异字段"]


def test_删冻结后对影验不通过(客):
    落成(客)
    assert 客.get("/对影验").json()[0]["通过"] is True
    客.post("/掩码口/删冻结", json={"设备键": 键})
    v = [x for x in 客.get("/对影验").json() if x["设备键"] == 键][0]
    assert v["通过"] is False and v["冻结有效"] is False


def test_解冻票重钉后热改恢复且票一次性(客):
    落成(客)
    客.post("/掩码口/删冻结", json={"设备键": 键})
    t = 客.post("/掩码口/解冻票", json={"设备键": 键}).json()
    assert t["ok"] and t["状态"] == "未用"
    u = 客.post("/掩码口/解冻", json={"设备键": 键, "票号": t["票号"]})
    assert u.status_code == 200, u.text
    k = 核证(客)
    assert k["valid"] is True and k["解冻票有无"] is True and k["解冻票"] == t["票号"]
    # 重复提交同一票：一次性失败闭
    u2 = 客.post("/掩码口/解冻", json={"设备键": 键, "票号": t["票号"]})
    assert u2.status_code == 409 and "一次性" in u2.json()["detail"]["原因"]
    # 重钉后可热改；热改后新冻结不带旧票
    r = 热改(客, ["mode"])
    assert r.status_code == 200
    assert 核证(客)["解冻票有无"] is False


def test_邻设备解冻票禁止串用(客):
    落成(客)
    落成(客, 设备键=邻键)
    客.post("/掩码口/删冻结", json={"设备键": 键})
    t = 客.post("/掩码口/解冻票", json={"设备键": 键}).json()
    r = 客.post("/掩码口/解冻", json={"设备键": 邻键, "票号": t["票号"]})
    assert r.status_code == 409 and "串用" in r.json()["detail"]["原因"]


def test_邻设备冻结禁止串用(客):
    # 邻设备有冻结，本设备无冻结：本设备热改仍整拒
    落成(客, 设备键=邻键)
    客.post("/设备册", json={"设备键": 键, "别名": "无冻结"})
    客.post("/掩码口", json={"设备键": 键, "掩码模式": "字段集", "掩码字段": 三字段})
    # 首次保存落冻结；此处删掉本设备冻结，只留邻设备冻结
    客.post("/掩码口/删冻结", json={"设备键": 键})
    assert 核证(客, 邻键)["valid"] is True
    r = 热改(客, ["mode"])
    assert r.status_code == 409
    assert 核证(客, 键)["valid"] is False


def test_有冻结热改同字段放行(客):
    落成(客)
    客.post("/掩码口", json={"设备键": 键, "掩码模式": "字段集", "掩码字段": 三字段})
    assert 核证(客)["valid"] is True


def test_字段集空掩码保存失败闭不落冻结(客):
    客.post("/设备册", json={"设备键": 键, "别名": "甲"})
    r = 客.post("/掩码口", json={"设备键": 键, "掩码模式": "字段集", "掩码字段": []})
    assert r.status_code == 422
    assert 核证(客)["冻结编号"] is None


def test_整单空掩码语义写入核证并落冻结(客):
    客.post("/设备册", json={"设备键": 键, "别名": "甲"})
    r = 客.post("/掩码口", json={"设备键": 键, "掩码模式": "整单", "掩码字段": []})
    assert r.status_code == 200
    k = 核证(客)
    assert k["valid"] is True
    assert "掩码仅展示" in k["空集语义"]


def test_对影验按掩码版本下拉重算差异键列表(客):
    落成(客)
    # 版本2：只比较 mode；上报多出 diag → 掩码外差异
    客.post("/掩码口", json={"设备键": 键, "掩码模式": "字段集", "掩码字段": ["mode"]})
    上报载荷 = {**期望, "diag": {"code": "E-07"}}
    版 = 当前(客)["掩码版"]
    客.post("/影子台/上报", json={"设备键": 键, "上报载荷": 上报载荷, "掩码版": 版})
    当前行 = [x for x in 客.get("/对影验").json() if x["设备键"] == 键][0]
    assert 当前行["当前掩码版"] == 2 and 当前行["掩码版"] == 2
    assert 当前行["差异字段"] == ["diag.code"]
    # 切到版本1（三字段）复算：diag 仍在掩码外
    按一 = [x for x in 客.get(f"/对影验?设备键={键}&掩码版=1").json()][0]
    assert 按一["掩码版"] == 1 and 按一["当前掩码版"] == 2
    assert 按一["掩码字段"] == 三字段
    assert 按一["差异字段"] == ["diag.code"]
    # 不存在的版本：失败闭
    按缺 = [x for x in 客.get(f"/对影验?设备键={键}&掩码版=99").json()][0]
    assert 按缺["通过"] is False


def test_冻结字段哈希对不锁步整拒(客):
    落成(客)
    # 手工改掩码账字段但不走热改（模拟篡改），冻结哈希失配 → 热改整拒
    import sqlite3

    s = sqlite3.connect(库)
    s.execute("UPDATE 掩码表 SET 字段=? WHERE 设备键=?", ('["mode"]', 键))
    s.commit()
    s.close()
    k = 核证(客)
    assert k["valid"] is False and "哈希" in k["原因"]
    r = 热改(客, ["relay"])
    assert r.status_code == 409


def test_版本已升与对齐已重算两轴可区分(客):
    落成(客)
    k1 = 核证(客)
    assert k1["版本已升"] is False and k1["对齐已重算"] is True
    热改(客, ["mode"])
    k2 = 核证(客)
    # 热改成功即重算，两轴都归位；版本轴显示当前已重算
    assert k2["掩码版本"] == 2 and k2["对齐已重算"] is True
    # 篡改掩码账版本但不重算对齐：版本已升 True、对齐已重算 False
    import sqlite3

    s = sqlite3.connect(库)
    s.execute("UPDATE 掩码表 SET 版本=版本+1 WHERE 设备键=?", (键,))
    s.commit()
    s.close()
    k3 = 核证(客)
    assert k3["版本已升"] is True and k3["对齐已重算"] is False


def test_巡检与现场核证含设备键版本票valid(客):
    落成(客)
    现 = 客.get("/核证/掩码冻结").json()
    assert 现["证据臂"] == "冻结凭证表臂"
    assert 现["核证"][0]["设备键"] == 键
    for f in ("掩码版本", "解冻票有无", "valid"):
        assert f in 现["核证"][0]


def test_负例夹具_删冻结热改(客):
    """fixtures/mask_hotedit/删冻结热改负例.json：删冻结后再热改必整拒。"""
    import json
    from pathlib import Path

    夹 = Path(os.environ["预置目录"]) / "mask_hotedit" / "删冻结热改负例.json"
    f = json.loads(夹.read_text(encoding="utf-8"))
    键2 = f["设备键"]
    客.post("/设备册", json={"设备键": 键2, "别名": f["别名"]})
    客.post(
        "/掩码口",
        json={"设备键": 键2, "掩码模式": f["掩码"]["模式"], "掩码字段": f["掩码"]["字段"]},
    )
    客.post("/影子台/期望", json={"设备键": 键2, "期望载荷": f["期望载荷"]})
    版 = 客.get(f"/掩码口?设备键={键2}").json()["掩码版"]
    客.post("/影子台/上报", json={"设备键": 键2, "上报载荷": f["上报载荷"], "掩码版": 版})
    k = 客.get(f"/掩码口/核证?设备键={键2}").json()
    assert k["valid"] is True and k["冻结版本"] == k["掩码版本"]
    before = 客.get(f"/掩码口?设备键={键2}").json()
    客.post("/掩码口/删冻结", json={"设备键": 键2})
    r = 客.post(
        "/掩码口",
        json={"设备键": 键2, "掩码模式": f["热改掩码"]["模式"], "掩码字段": f["热改掩码"]["字段"]},
    )
    assert r.status_code == f["断言"]["热改状态码"]
    after = 客.get(f"/掩码口?设备键={键2}").json()
    断言 = f["断言"]
    assert 断言["掩码版本不升"] is True
    assert after["掩码版"] == before["掩码版"]
    assert after["对齐态"] == before["对齐态"]
    assert 客.get(f"/掩码口/核证?设备键={键2}").json()["冻结编号"] is None


def test_改掩码与上报交错失败闭(客):
    """读掩码版 → 改掩码（成功升版）→ 用旧版上报：失败闭，上报版不增。"""
    落成(客)
    旧 = 当前(客)["掩码版"]
    报版前 = 当前(客)["上报版"]
    r = 热改(客, ["mode"])
    assert r.status_code == 200
    r2 = 客.post(
        "/影子台/上报",
        json={"设备键": 键, "上报载荷": 期望, "掩码版": 旧},
    )
    assert r2.status_code == 409
    assert "失败闭" in r2.json()["detail"]
    报版后 = 当前(客)["上报版"]
    assert 报版后 == 报版前  # 旧版上报失败闭，上报版不增
