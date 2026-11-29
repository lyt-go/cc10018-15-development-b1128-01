"""水质勘误 → 勘误重判单 → 营养盐复核重判的领域测试。"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.seed import SEED_ROWS
from app.store import store


@pytest.fixture()
def client():
    # 每个用例从同一份种子数据开始，避免共享内存仓库互相污染。
    store._tables = {name: [dict(row) for row in rows] for name, rows in SEED_ROWS.items()}
    for name in list(store._collections):
        store._collections[name] = []
    return TestClient(app)


def _new_water(client, station: str, date: str, **values) -> dict:
    payload = {
        "监测站点": station, "水温读数": "19.0", "盐度读数": "31.0",
        "溶解氧": "6.0", "pH值": "8.0", "浊度": "2.0",
        "监测时间": date, "备注说明": f"{station} {date}",
    }
    payload.update(values)
    resp = client.post("/api/water_quality", json={"values": payload})
    assert resp.json()["ok"] is True
    return resp.json()["entry"]


def _new_nutrient(client, station: str, date: str) -> dict:
    resp = client.post("/api/nutrient_monitor", json={"values": {
        "监测站点": station, "硝酸盐浓度": "0.30", "磷酸盐浓度": "0.010",
        "硅酸盐浓度": "1.0", "氨氮浓度": "0.03",
        "采样深度": "5", "监测时间": date, "备注说明": f"{station} 水样",
    }})
    assert resp.json()["ok"] is True
    return resp.json()["entry"]


class TestErrataCorrection:
    def test_correction_creates_ticket_and_keeps_original(self, client):
        water = _new_water(client, "黄海主站", "2026-10-20")
        resp = client.post("/api/errata/corrections", json={
            "water_id": water["id"], "corrector": "李海洋",
            "submitted_at": "2026-10-21T08:00:00",
            "values": {"盐度读数": "31.7"},
        }).json()
        assert resp["ok"] is True
        assert resp["ticket"]["status"] == "待重判"

        trace = client.get(f"/api/water_quality/{water['id']}/trace").json()
        assert trace["original_reading"]["values"]["盐度读数"] == "31.0"
        assert trace["original_reading"]["version_no"] == 1
        assert trace["current_version"]["values"]["盐度读数"] == "31.7"
        assert len(trace["versions"]) == 2

    def test_duplicate_correction_keeps_single_ticket(self, client):
        water = _new_water(client, "黄海主站", "2026-10-21")
        first = client.post("/api/errata/corrections", json={
            "water_id": water["id"], "corrector": "甲",
            "values": {"溶解氧": "5.5", "pH值": "7.9"},
        }).json()
        second = client.post("/api/errata/corrections", json={
            "water_id": water["id"], "corrector": "乙",
            # 数值写法不同、字段顺序不同，仍视为同一份勘误
            "values": {"pH值": 7.90, "溶解氧": 5.50},
        }).json()
        assert second["ok"] is True
        assert second["duplicate"] is True
        assert second["ticket_no"] == first["ticket_no"]
        tickets = client.get(f"/api/errata/tickets?water_id={water['id']}").json()
        assert tickets["total"] == 1

    def test_confirmed_correction_keeps_corrector_time_and_value(self, client):
        water = _new_water(client, "黄海主站", "2026-10-22")
        created = client.post("/api/errata/corrections", json={
            "water_id": water["id"], "corrector": "张海洋",
            "submitted_at": "2026-10-22T09:30:00",
            "values": {"盐度读数": "31.9"},
        }).json()
        ticket_id = created["ticket"]["id"]
        result = client.post(f"/api/errata/tickets/{ticket_id}/confirm", json={
            "corrector": "赵复核", "actor_station": "黄海主站",
        }).json()
        assert result["ok"] is True
        correction = result["correction"]
        assert correction["corrector"] == "张海洋"
        assert correction["confirm_corrector"] == "赵复核"
        assert correction["corrected_at"]
        assert correction["confirmed_values"]["盐度读数"] == "31.9"

    def test_cross_station_correction_marks_ownership(self, client):
        water = _new_water(client, "黄海主站", "2026-10-23")
        created = client.post("/api/errata/corrections", json={
            "water_id": water["id"], "corrector": "李分站",
            "values": {"监测站点": "黄海分站"},
        }).json()
        assert created["ticket"]["cross_station"] is True
        assert created["ticket"]["original_station"] == "黄海主站"
        assert created["ticket"]["station"] == "黄海分站"


class TestReviewPairing:
    def test_review_links_unique_same_station_sample(self, client):
        _new_water(client, "黄海主站", "2026-11-01")
        _new_water(client, "黄海分站", "2026-11-01")  # 同名日期另一站样本
        nutrient = _new_nutrient(client, "黄海主站", "2026-11-01")
        result = client.post("/api/nutrient/reviews", json={
            "nutrient_id": nutrient["id"], "reviewer": "王分析",
        }).json()
        assert result["ok"] is True
        assert result["pairing"]["unique"] is True
        assert result["pairing"]["station"] == "黄海主站"
        assert result["pairing"]["station"] != "黄海分站"
        # 已确认复核可回查到唯一合法配对样本及适用版本
        assert result["paired_sample"]["water_id"] == result["pairing"]["water_id"]
        assert result["applicable_version"]["version_id"] == result["pairing"]["version_id"]

    def test_station_mismatch_shows_expected_sample(self, client):
        _new_water(client, "黄海分站", "2026-11-02")
        nutrient = _new_nutrient(client, "黄海主站", "2026-11-02")
        result = client.post("/api/nutrient/reviews", json={
            "nutrient_id": nutrient["id"], "reviewer": "王分析",
        }).json()
        assert result["ok"] is False
        assert result["code"] == "no_paired_sample"
        assert result["expected_sample"] is None
        workbench = client.get(
            f"/api/nutrient/workbench?nutrient_id={nutrient['id']}").json()
        assert workbench["mismatch"]["code"] == "no_paired_sample"

    def test_workbench_reads_water_record_and_versions(self, client):
        water = _new_water(client, "黄海主站", "2026-11-03")
        created = client.post("/api/errata/corrections", json={
            "water_id": water["id"], "corrector": "张海洋",
            "values": {"盐度读数": "31.4"},
        }).json()
        nutrient = _new_nutrient(client, "黄海主站", "2026-11-03")
        workbench = client.get(
            f"/api/nutrient/workbench?nutrient_id={nutrient['id']}"
            f"&ticket_id={created['ticket']['id']}").json()
        assert workbench["ok"] is True
        assert workbench["ticket"]["ticket_no"] == created["ticket_no"]
        assert workbench["water_record"]["id"] == water["id"]
        assert workbench["correction_version"]["version_no"] == 2
        assert workbench["correction_version"]["corrector"] == "张海洋"
        assert workbench["mismatch"] is None

    def test_workbench_filters_other_station_ticket(self, client):
        _new_water(client, "黄海分站", "2026-11-04")
        main_water = _new_water(client, "黄海主站", "2026-11-04")
        created = client.post("/api/errata/corrections", json={
            "water_id": main_water["id"], "corrector": "李分站",
            "values": {"监测站点": "黄海分站"},
        }).json()
        nutrient = _new_nutrient(client, "黄海主站", "2026-11-04")
        workbench = client.get(
            f"/api/nutrient/workbench?nutrient_id={nutrient['id']}"
            f"&ticket_id={created['ticket']['id']}").json()
        assert workbench["mismatch"]["code"] == "station_mismatch"
        assert workbench["expected_sample"]["station"] == "黄海分站"
        assert workbench["expected_sample"]["must_not_mix"] is True
        # 主站自己的样本单独列出，绝不与分站样本混用
        assert workbench["station_sample"]["station"] == "黄海主站"


class TestLateErrataCrossShift:
    def test_first_acceptance_legal_and_pending_sample_separate(self, client):
        main = _new_water(client, "黄海主站", "2026-11-05")
        _new_water(client, "黄海分站", "2026-11-05")
        nutrient = _new_nutrient(client, "黄海主站", "2026-11-05")

        first = client.post("/api/nutrient/reviews", json={
            "nutrient_id": nutrient["id"], "reviewer": "王分析",
            "request_id": "REQ-LATE-1",
        }).json()
        assert first["ok"] is True
        review_id = first["review_id"]

        # 复核发出后、确认前，收到迟到勘误：主站样本跨班更正为分站
        ticket = client.post("/api/errata/corrections", json={
            "water_id": main["id"], "corrector": "李分站",
            "submitted_at": "2026-11-06T07:00:00",
            "values": {"监测站点": "黄海分站", "盐度读数": "31.6"},
        }).json()["ticket"]

        reopened = client.post(f"/api/nutrient/reviews/{review_id}/reopen", json={
            "actor_station": "黄海主站",
        }).json()
        assert reopened["ok"] is True
        assert reopened["first_acceptance_legal"] is True
        assert reopened["first_acceptance"]["sample"]["station"] == "黄海主站"
        assert reopened["current_sample_to_rejudge"]["station"] == "黄海分站"
        assert reopened["current_sample_to_rejudge"]["must_not_mix"] is True
        assert reopened["status"] == "待重判"

        # 原站不能受理分站重判单
        blocked = client.post(f"/api/errata/tickets/{ticket['id']}/confirm", json={
            "actor_station": "黄海主站", "corrector": "张主站",
        }).json()
        assert blocked["ok"] is False
        assert blocked["code"] == "cross_station"

        accepted = client.post(f"/api/errata/tickets/{ticket['id']}/confirm", json={
            "actor_station": "黄海分站", "corrector": "李分站",
        }).json()
        assert accepted["ok"] is True
        assert accepted["correction"]["confirm_corrector"] == "李分站"


class TestReopenRestoresState:
    def test_duplicate_review_request_returns_first_state(self, client):
        _new_water(client, "黄海主站", "2026-11-07")
        nutrient = _new_nutrient(client, "黄海主站", "2026-11-07")
        first = client.post("/api/nutrient/reviews", json={
            "nutrient_id": nutrient["id"], "request_id": "REQ-SAME",
        }).json()
        again = client.post("/api/nutrient/reviews", json={
            "nutrient_id": nutrient["id"], "request_id": "REQ-SAME",
        }).json()
        assert again["duplicate"] is True
        assert again["review_id"] == first["review_id"]
        assert again["status"] == first["status"]
        reviews = client.get(f"/api/nutrient/reviews?nutrient_id={nutrient['id']}").json()
        assert reviews["total"] == 1
