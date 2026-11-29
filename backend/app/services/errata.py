"""水质勘误、勘误重判单与营养盐复核重判领域服务。

业务约束（也是本模块所有匹配逻辑的唯一来源）：

* 一条重判单只对应「同站 + 同次水样」。站名按完整字符串比较，
  ``黄海主站`` 与 ``黄海分站`` 绝不互相包含，同名日期的另一站样本会被过滤。
* 水质读数采用不可变版本：第一次勘误前生成 ``version_no=1`` 的原始读数快照，
  之后每次勘误生成一个新版本。原始读数永远保留，当前读数由 ``active`` 版本表示。
* 复核结果在被受理时固定「配对水样 + 适用版本」。即使之后同一水样被跨站更正，
  已受理的复核仍能回查到当时那份同站样本，不会被分站样本覆盖。
* 同一份勘误按内容指纹去重，重复提交只保留一张重判单。
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime
from typing import Any

from app.store import store

WATER_MODULE = "water_quality"
NUTRIENT_MODULE = "nutrient_monitor"

WATER_FIELDS = [
    "监测站点", "水温读数", "盐度读数", "溶解氧",
    "pH值", "浊度", "监测时间", "备注说明",
]
READING_FIELDS = ["水温读数", "盐度读数", "溶解氧", "pH值", "浊度", "监测时间"]
VERSION_COLLECTION = "water_versions"
CORRECTION_COLLECTION = "water_corrections"
TICKET_COLLECTION = "errata_tickets"
REVIEW_COLLECTION = "nutrient_reviews"
EVENT_COLLECTION = "review_events"


# ---------------------------------------------------------------------------
# 基础工具
# ---------------------------------------------------------------------------
def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _number_text(value: Any) -> str:
    """把 25.80 / 25.8 归一成同一个文本，保证勘误指纹稳定。"""
    text = _text(value)
    try:
        return f"{float(text):g}"
    except (TypeError, ValueError):
        return text


def _normalise_values(values: dict[str, Any]) -> dict[str, str]:
    return {field: _text(values.get(field, "")) for field in WATER_FIELDS}


def _collection(name: str) -> list[dict[str, Any]]:
    return store.collection(name)


def _next_id(name: str) -> int:
    rows = _collection(name)
    return max((int(row.get("id", 0)) for row in rows), default=0) + 1


def _record(name: str, event: str, **payload: Any) -> dict[str, Any]:
    row = {"id": _next_id(EVENT_COLLECTION), "collection": name,
           "event": event, "at": _now()}
    row.update(payload)
    _collection(EVENT_COLLECTION).append(row)
    return row


def _water_row(water_id: Any) -> dict[str, Any] | None:
    try:
        return store.find(WATER_MODULE, int(water_id))
    except (TypeError, ValueError):
        return None


def _nutrient_row(nutrient_id: Any) -> dict[str, Any] | None:
    try:
        return store.find(NUTRIENT_MODULE, int(nutrient_id))
    except (TypeError, ValueError):
        return None


def _snapshot(row: dict[str, Any]) -> dict[str, str]:
    return _normalise_values(row)


def _submitted_at(value: Any, fallback_date: str = "") -> str:
    text = _text(value)
    if text:
        return text
    if fallback_date:
        return f"{fallback_date}T00:00:00"
    return _now()


def _fingerprint(water_id: int, station: str, values: dict[str, str]) -> str:
    canonical = {
        "water_id": int(water_id),
        "station": _text(station),
        "values": {
            field: _number_text(values.get(field, ""))
            for field in WATER_FIELDS
        },
    }
    encoded = json.dumps(canonical, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# 水质版本
# ---------------------------------------------------------------------------
def _find_version(version_id: Any) -> dict[str, Any] | None:
    try:
        wanted = int(version_id)
    except (TypeError, ValueError):
        return None
    for version in _collection(VERSION_COLLECTION):
        if int(version.get("id", 0)) == wanted:
            return version
    return None


def _versions_for(water_id: int) -> list[dict[str, Any]]:
    rows = [
        version for version in _collection(VERSION_COLLECTION)
        if int(version.get("water_id", 0)) == int(water_id)
    ]
    return sorted(rows, key=lambda item: int(item.get("version_no", 0)))


def _ensure_original(water: dict[str, Any]) -> dict[str, Any]:
    """为水质读数建立不可变的原始版本，重复调用返回同一版本。"""
    water_id = int(water["id"])
    for version in _versions_for(water_id):
        if int(version.get("version_no", 0)) == 1:
            return version
    date = _text(water.get("监测时间"))
    version = {
        "id": _next_id(VERSION_COLLECTION),
        "water_id": water_id,
        "version_no": 1,
        "station": _text(water.get("监测站点")),
        "sample_date": date,
        "values": _snapshot(water),
        "corrector": "原始记录",
        "submitted_at": _submitted_at("", date),
        "source": "原始读数",
        "active": True,
        "applicable": True,
        "correction_id": None,
        "confirmed_at": None,
        "created_at": _now(),
    }
    _collection(VERSION_COLLECTION).append(version)
    return version


def _active_version(water: dict[str, Any]) -> dict[str, Any]:
    _ensure_original(water)
    versions = _versions_for(int(water["id"]))
    active = [item for item in versions if item.get("active")]
    if active:
        return sorted(active, key=lambda item: int(item["version_no"]))[-1]
    return versions[-1]


def _create_version(
    water: dict[str, Any],
    *,
    values: dict[str, str],
    station: str,
    corrector: str,
    submitted_at: str,
    source: str,
    correction_id: int | None,
) -> dict[str, Any]:
    versions = _versions_for(int(water["id"]))
    version = {
        "id": _next_id(VERSION_COLLECTION),
        "water_id": int(water["id"]),
        "version_no": max((int(item["version_no"]) for item in versions), default=0) + 1,
        "station": station,
        "sample_date": _text(values.get("监测时间")),
        "values": dict(values),
        "corrector": corrector or "未署名",
        "submitted_at": submitted_at,
        "source": source,
        "active": False,
        "applicable": False,
        "correction_id": correction_id,
        "confirmed_at": None,
        "created_at": _now(),
    }
    _collection(VERSION_COLLECTION).append(version)
    return version


def _version_payload(version: dict[str, Any] | None) -> dict[str, Any] | None:
    if version is None:
        return None
    return {
        "version_id": version["id"],
        "id": version["id"],
        "water_id": version["water_id"],
        "version_no": version["version_no"],
        "station": version["station"],
        "sample_date": version["sample_date"],
        "values": dict(version["values"]),
        "corrector": version["corrector"],
        "submitted_at": version["submitted_at"],
        "source": version["source"],
        "active": bool(version.get("active")),
        "applicable": bool(version.get("applicable")),
        "correction_id": version.get("correction_id"),
        "confirmed_at": version.get("confirmed_at"),
    }


def _sample_payload(version: dict[str, Any] | None, *, ownership: str | None = None) -> dict[str, Any] | None:
    if version is None:
        return None
    sample = _version_payload(version)
    sample["sample_event"] = f"{version['station']}|{version['sample_date']}"
    if ownership:
        sample["ownership"] = ownership
        sample["must_not_mix"] = ownership != "current_station"
    return sample


# ---------------------------------------------------------------------------
# 勘误 / 重判单
# ---------------------------------------------------------------------------
def _find_correction(correction_id: Any) -> dict[str, Any] | None:
    try:
        wanted = int(correction_id)
    except (TypeError, ValueError):
        return None
    for row in _collection(CORRECTION_COLLECTION):
        if int(row.get("id", 0)) == wanted:
            return row
    return None


def _find_ticket(ticket_id: Any) -> dict[str, Any] | None:
    try:
        wanted = int(ticket_id)
    except (TypeError, ValueError):
        return None
    for row in _collection(TICKET_COLLECTION):
        if int(row.get("id", 0)) == wanted:
            return row
    return None


def _find_review(review_id: Any) -> dict[str, Any] | None:
    try:
        wanted = int(review_id)
    except (TypeError, ValueError):
        return None
    for row in _collection(REVIEW_COLLECTION):
        if int(row.get("id", 0)) == wanted:
            return row
    return None


def _ticket_sample(ticket: dict[str, Any]) -> dict[str, Any] | None:
    version = _find_version(ticket.get("correction_version_id"))
    return _sample_payload(version)


def _ticket_summary(ticket: dict[str, Any], *, actor_station: str | None = None) -> dict[str, Any]:
    sample = _ticket_sample(ticket)
    ownership = "current_station"
    if actor_station and _text(actor_station) != ticket["station"]:
        ownership = "other_station"
    return {
        "id": ticket["id"],
        "ticket_no": ticket["ticket_no"],
        "status": ticket["status"],
        "water_id": ticket["water_id"],
        "station": ticket["station"],
        "original_station": ticket["original_station"],
        "sample_date": ticket["sample_date"],
        "sample_event": ticket["sample_event"],
        "corrector": ticket["corrector"],
        "submitted_at": ticket["submitted_at"],
        "reason": ticket.get("reason", ""),
        "cross_station": bool(ticket.get("cross_station")),
        "correction_version_id": ticket.get("correction_version_id"),
        "original_version_id": ticket.get("original_version_id"),
        "current_sample": sample,
        "ownership": ownership,
        "must_not_mix": ownership != "current_station",
    }


def submit_correction(payload: dict[str, Any]) -> dict[str, Any]:
    """登记一条水质勘误，并生成（或复用）勘误重判单。"""
    water_id = (
        payload.get("water_id")
        or payload.get("水质数据id")
        or payload.get("水质数据ID")
    )
    water = _water_row(water_id)
    if water is None:
        return {"ok": False, "code": "water_not_found",
                "message": f"水质数据 {water_id} 不存在，无法登记勘误"}

    values = dict(payload.get("values") or payload.get("新值") or {})
    for field in WATER_FIELDS:
        if field in payload and field not in ("water_id",):
            values[field] = payload[field]

    station = _text(
        payload.get("station")
        or payload.get("监测站点")
        or values.get("监测站点")
        or water.get("监测站点")
    )
    merged = _snapshot(water)
    merged.update({field: _text(values[field]) for field in values if field in WATER_FIELDS})
    merged["监测站点"] = station
    if not merged.get("监测时间"):
        merged["监测时间"] = _text(water.get("监测时间"))

    corrector = _text(
        payload.get("corrector") or payload.get("更正人") or payload.get("登记人")
    )
    reason = _text(payload.get("reason") or payload.get("备注说明") or payload.get("备注"))
    submitted_at = _submitted_at(
        payload.get("submitted_at") or payload.get("提交时间"),
        _text(merged.get("监测时间")),
    )

    fingerprint = _fingerprint(int(water["id"]), station, merged)
    for correction in _collection(CORRECTION_COLLECTION):
        if correction.get("fingerprint") == fingerprint:
            ticket = _find_ticket(correction.get("ticket_id"))
            return {
                "ok": True,
                "duplicate": True,
                "code": "duplicate_correction",
                "message": f"同一份勘误已登记，仍沿用重判单 {ticket['ticket_no'] if ticket else '—'}",
                "ticket_id": ticket["id"] if ticket else None,
                "ticket_no": ticket["ticket_no"] if ticket else None,
                "correction": correction,
                "ticket": ticket,
                "state": ticket_detail(ticket["id"]) if ticket else None,
            }

    changed = [
        field for field in WATER_FIELDS
        if _text(water.get(field, "")) != _text(merged.get(field, ""))
    ]
    if not changed:
        return {"ok": False, "code": "no_changes",
                "message": "勘误内容与当前读数一致，未生成重判单"}

    original = _ensure_original(water)
    correction_id = _next_id(CORRECTION_COLLECTION)
    ticket_id = _next_id(TICKET_COLLECTION)
    ticket_no = f"KZ-{ticket_id:04d}"

    # 勘误立即生效为新的当前版本；原始版本保留为不可追溯快照。
    for version in _versions_for(int(water["id"])):
        if version.get("active"):
            version["active"] = False
    correction_version = _create_version(
        water,
        values=merged,
        station=station,
        corrector=corrector,
        submitted_at=submitted_at,
        source="勘误登记",
        correction_id=correction_id,
    )
    correction_version["active"] = True
    correction_version["applicable"] = True

    # 水位读数同步到当前值，旧值只保留在历史版本里。
    water.update({field: merged[field] for field in WATER_FIELDS})

    correction = {
        "id": correction_id,
        "water_id": int(water["id"]),
        "status": "待确认",
        "corrector": corrector or "未署名",
        "submitted_at": submitted_at,
        "reason": reason,
        "fingerprint": fingerprint,
        "base_version_id": original["id"],
        "correction_version_id": correction_version["id"],
        "proposed_values": dict(merged),
        "proposed_station": station,
        "original_station": original["station"],
        "ticket_id": ticket_id,
        "corrected_at": None,
        "confirm_corrector": None,
    }
    _collection(CORRECTION_COLLECTION).append(correction)

    ticket = {
        "id": ticket_id,
        "ticket_no": ticket_no,
        "correction_id": correction_id,
        "water_id": int(water["id"]),
        "station": station,
        "original_station": original["station"],
        "sample_date": _text(merged.get("监测时间")),
        "sample_event": f"{station}|{_text(merged.get('监测时间'))}",
        "original_version_id": original["id"],
        "correction_version_id": correction_version["id"],
        "proposed_values": dict(merged),
        "corrector": corrector or "未署名",
        "submitted_at": submitted_at,
        "created_at": _now(),
        "reason": reason,
        "status": "待重判",
        "fingerprint": fingerprint,
        "cross_station": station != original["station"],
        "cross_shift": bool(payload.get("cross_shift", True)) and station != original["station"],
        "confirmed_at": None,
        "confirm_corrector": None,
        "decision": None,
        "opened_at": None,
        "opened_by": None,
    }
    _collection(TICKET_COLLECTION).append(ticket)

    # 已有复核不会被改写结论，只标记为「待重判」，第一次受理依据仍保留。
    for review in _collection(REVIEW_COLLECTION):
        if int(review.get("water_id") or 0) != int(water["id"]):
            continue
        if review.get("pair_version_id") is None and review.get("status") == "未受理":
            continue
        review["pending_ticket_id"] = ticket_id
        review["status"] = "待重判"
        review["cross_station_pending"] = review["station"] != station

    _record("errata_ticket", "勘误重判单生成",
            ticket_id=ticket_id, ticket_no=ticket_no, water_id=water["id"],
            station=station, original_station=original["station"])

    return {
        "ok": True,
        "duplicate": False,
        "message": f"勘误已登记，生成勘误重判单 {ticket_no}",
        "ticket_no": ticket_no,
        "correction": correction,
        "ticket": ticket,
        "original_reading": _version_payload(original),
        "correction_version": _version_payload(correction_version),
        "state": ticket_detail(ticket_id),
    }


def _apply_review_updates(ticket: dict[str, Any], corrector: str) -> None:
    """重判确认时同步复核状态，但绝不把分站样本写进主站复核。"""
    ticket_station = ticket["station"]
    for review in _collection(REVIEW_COLLECTION):
        if int(review.get("pending_ticket_id") or 0) != int(ticket["id"]):
            continue
        if review["station"] == ticket_station:
            review["status"] = "已确认"
            review["accepted"] = True
            review["pair_water_id"] = ticket["water_id"]
            review["pair_version_id"] = ticket["correction_version_id"]
            review["applicable_version_id"] = ticket["correction_version_id"]
            review["confirmed_at"] = _now()
            review["confirm_corrector"] = corrector
            review["pending_ticket_id"] = None
            review["cross_station_pending"] = False
        else:
            # 原站复核第一次的受理依据继续有效，分站样本只作为待处理提示；
            # 已经确认过的复核不能因为别的站重判而降级。
            if review["status"] != "已确认":
                review["status"] = "已受理"
            review["pending_ticket_id"] = None
            review["cross_station_pending"] = False
            review["cross_station_resolved_ticket_id"] = ticket["id"]


def confirm_ticket(ticket_id: Any, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """确认勘误重判单：确认修正并让同站复核落到勘误版本。"""
    payload = payload or {}
    ticket = _find_ticket(ticket_id)
    if ticket is None:
        return {"ok": False, "code": "ticket_not_found",
                "message": f"勘误重判单 {ticket_id} 不存在"}

    actor_station = _text(
        payload.get("actor_station") or payload.get("station") or payload.get("操作站点")
    )
    if actor_station and actor_station != ticket["station"]:
        return {
            "ok": False,
            "code": "cross_station",
            "message": (
                f"重判单 {ticket['ticket_no']} 属于{ticket['station']}，"
                f"{actor_station}不能受理分站样本"
            ),
            "ticket": ticket,
            "expected_sample": _ticket_sample(ticket),
            "state": ticket_detail(ticket["id"]),
        }

    if ticket["status"] == "已重判":
        return {
            "ok": True,
            "duplicate": True,
            "message": f"重判单 {ticket['ticket_no']} 已确认，无需重复受理",
            "ticket": ticket,
            "state": ticket_detail(ticket["id"]),
        }

    corrector = _text(
        payload.get("corrector") or payload.get("确认人") or payload.get("reviewer")
    )
    decision = _text(payload.get("decision") or payload.get("复核决定") or "重判通过")

    ticket["status"] = "已重判"
    ticket["confirmed_at"] = _now()
    ticket["confirm_corrector"] = corrector or "未署名"
    ticket["decision"] = decision
    ticket["opened_at"] = ticket.get("opened_at") or _now()
    ticket["opened_by"] = ticket.get("opened_by") or (corrector or actor_station or None)

    correction = _find_correction(ticket["correction_id"])
    if correction is not None:
        correction["status"] = "已确认"
        correction["corrected_at"] = ticket["confirmed_at"]
        correction["confirm_corrector"] = ticket["confirm_corrector"]
        correction["confirmed_values"] = dict(ticket["proposed_values"])

    version = _find_version(ticket["correction_version_id"])
    if version is not None:
        version["source"] = "勘误确认"
        version["confirmed_at"] = ticket["confirmed_at"]
        version["corrector"] = correction["corrector"] if correction else version["corrector"]

    _apply_review_updates(ticket, ticket["confirm_corrector"])
    _record("errata_ticket", "勘误重判确认", ticket_id=ticket["id"],
            ticket_no=ticket["ticket_no"], decision=decision,
            corrector=ticket["confirm_corrector"])

    return {
        "ok": True,
        "duplicate": False,
        "message": f"重判单 {ticket['ticket_no']} 已确认，更正人与新值已留档",
        "ticket": ticket,
        "correction": correction,
        "state": ticket_detail(ticket["id"]),
    }


def open_ticket(ticket_id: Any, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """打开重判：返回本次重判应使用的样本，并校验操作站归属。"""
    payload = payload or {}
    ticket = _find_ticket(ticket_id)
    if ticket is None:
        return {"ok": False, "code": "ticket_not_found",
                "message": f"勘误重判单 {ticket_id} 不存在"}
    actor_station = _text(
        payload.get("actor_station") or payload.get("station") or payload.get("操作站点")
    )
    if actor_station and actor_station != ticket["station"]:
        return {
            "ok": False,
            "code": "cross_station",
            "message": (
                f"该重判单属于{ticket['station']}，{actor_station}只能查看；"
                "分站未受理样本不能并入主站"
            ),
            "must_not_mix": True,
            "expected_sample": _ticket_sample(ticket),
            "state": ticket_detail(ticket["id"]),
        }
    ticket["opened_at"] = _now()
    ticket["opened_by"] = _text(payload.get("opened_by") or payload.get("opener")) or actor_station or "未署名"
    _record("errata_ticket", "打开重判", ticket_id=ticket["id"],
            ticket_no=ticket["ticket_no"], opened_by=ticket["opened_by"])
    detail = ticket_detail(ticket["id"])
    detail["ok"] = True
    detail["message"] = f"已打开重判单 {ticket['ticket_no']}，本次使用勘误版本"
    detail["sample_for_this_rejudication"] = detail["current_rejudication_sample"]
    return detail


def ticket_detail(ticket_id: Any) -> dict[str, Any] | None:
    ticket = _find_ticket(ticket_id)
    if ticket is None:
        return None
    versions = _versions_for(int(ticket["water_id"]))
    original = _find_version(ticket["original_version_id"])
    corrected = _find_version(ticket["correction_version_id"])
    water = _water_row(ticket["water_id"])

    related_reviews = [
        review_detail(review)
        for review in _collection(REVIEW_COLLECTION)
        if int(review.get("water_id") or 0) == int(ticket["water_id"])
    ]
    last_accepted = None
    for detail in related_reviews:
        if detail.get("first_acceptance"):
            last_accepted = detail["first_acceptance"].get("sample")
            break

    return {
        "ok": True,
        "ticket": ticket,
        "ticket_no": ticket["ticket_no"],
        "status": ticket["status"],
        "owner_station": ticket["station"],
        "original_station": ticket["original_station"],
        "cross_station": bool(ticket.get("cross_station")),
        "original_reading": _version_payload(original),
        "corrected_sample": _version_payload(corrected),
        "correction_version": _version_payload(corrected),
        "current_rejudication_sample": _version_payload(corrected),
        "last_accepted_sample": last_accepted,
        "sample_usage": {
            "last_accepted_sample": last_accepted,
            "current_rejudication_sample": _version_payload(corrected),
            "note": "上次受理依据与本次重判样本分别留档；跨站样本不得并入原站复核",
        },
        "water_record": dict(water) if water else None,
        "versions": [_version_payload(item) for item in versions],
        "correction": _find_correction(ticket["correction_id"]),
        "related_reviews": related_reviews,
        "timeline": [row for row in _collection(EVENT_COLLECTION)
                     if int(row.get("ticket_id") or 0) == int(ticket["id"])],
    }


# ---------------------------------------------------------------------------
# 营养盐复核
# ---------------------------------------------------------------------------
def _review_pairing(review: dict[str, Any]) -> dict[str, Any]:
    """回查复核结果唯一合法的同站配对样本与适用版本。

    受理时已把 ``pair_version_id`` 固定下来，因此后续同次水样被跨站更正也不会改变
    已受理复核的配对结果；未受理的复核没有合法配对。
    """
    if not review.get("accepted"):
        return {
            "unique": False,
            "reason": review.get("rejection_reason") or "复核未受理，没有合法配对样本",
            "water_id": None,
            "version_id": None,
            "version_no": None,
            "station": None,
            "sample_date": review.get("sample_date"),
            "values": None,
            "active": False,
        }
    version = _find_version(review.get("pair_version_id"))
    if version is not None:
        valid = version["station"] == review["station"]
        return {
            "unique": valid,
            "reason": None if valid else "版本站号与复核站号不一致",
            "water_id": version["water_id"],
            "version_id": version["id"],
            "version_no": version["version_no"],
            "station": version["station"],
            "sample_date": version["sample_date"],
            "values": dict(version["values"]),
            "active": bool(version.get("active")),
        }

    candidates = [
        row for row in store.rows(WATER_MODULE)
        if _text(row.get("监测站点")) == review["station"]
        and _text(row.get("监测时间")) == review["sample_date"]
    ]
    if len(candidates) == 1:
        version = _active_version(candidates[0])
        return {
            "unique": True,
            "reason": None,
            "water_id": candidates[0]["id"],
            "version_id": version["id"],
            "version_no": version["version_no"],
            "station": version["station"],
            "sample_date": version["sample_date"],
            "values": dict(version["values"]),
            "active": bool(version.get("active")),
        }
    return {
        "unique": False,
        "reason": "同站同次水样不存在" if not candidates else "同站同次水样不唯一",
        "candidates": [
            {
                "water_id": row["id"],
                "station": row.get("监测站点"),
                "sample_date": row.get("监测时间"),
                "values": _version_payload(_active_version(row)),
            }
            for row in candidates
        ],
    }


def _acceptance_sample(version: dict[str, Any] | None) -> dict[str, Any] | None:
    if version is None:
        return None
    return {
        "water_id": version["water_id"],
        "version_id": version["id"],
        "version_no": version["version_no"],
        "station": version["station"],
        "sample_date": version["sample_date"],
        "values": dict(version["values"]),
    }


def _first_acceptance(review: dict[str, Any]) -> dict[str, Any] | None:
    if not review.get("acceptance_basis"):
        return None
    # 首次受理样本在受理时冻结；之后即使同次水样被勘误/跨站更正，
    # 这里仍展示第一次合法受理时使用的那一份，不受重判影响。
    sample = review.get("first_acceptance_sample")
    if sample is None:
        pairing = _review_pairing(review)
        sample = {
            "water_id": pairing.get("water_id"),
            "version_id": pairing.get("version_id"),
            "version_no": pairing.get("version_no"),
            "station": pairing.get("station"),
            "sample_date": pairing.get("sample_date"),
            "values": pairing.get("values"),
        }
    return {
        "review_id": review["id"],
        "accepted": bool(review.get("accepted")),
        "accepted_at": review["acceptance_basis"].get("accepted_at"),
        "request_id": review["acceptance_basis"].get("request_id"),
        "basis": review["acceptance_basis"],
        "sample": sample,
        "still_valid": sample.get("station") == review["station"],
    }


def _pending_sample(review: dict[str, Any]) -> dict[str, Any] | None:
    ticket = _find_ticket(review.get("pending_ticket_id"))
    if ticket is None:
        return None
    sample = _ticket_sample(ticket)
    if sample is None:
        return None
    ownership = "current_station" if ticket["station"] == review["station"] else "other_station"
    sample["ownership"] = ownership
    sample["must_not_mix"] = ownership != "current_station"
    sample["ticket_id"] = ticket["id"]
    sample["ticket_no"] = ticket["ticket_no"]
    sample["ticket_status"] = ticket["status"]
    return sample


def review_detail(review: dict[str, Any]) -> dict[str, Any]:
    pairing = _review_pairing(review)
    pending = _pending_sample(review)
    first = _first_acceptance(review)
    ticket = _find_ticket(review.get("pending_ticket_id"))
    resolved_ticket = _find_ticket(review.get("cross_station_resolved_ticket_id"))
    detail = {
        "review": review,
        "review_id": review["id"],
        "accepted": bool(review.get("accepted")),
        "status": review["status"],
        "station": review["station"],
        "sample_date": review["sample_date"],
        "water_id": review.get("water_id"),
        "pair_water_id": review.get("pair_water_id"),
        "pair_version_id": review.get("pair_version_id"),
        "applicable_version_id": review.get("applicable_version_id"),
        "pairing": pairing,
        "paired_sample": pairing if pairing.get("unique") else None,
        "applicable_version": (
            _version_payload(_find_version(review.get("applicable_version_id")))
            if review.get("applicable_version_id") else None
        ),
        "first_acceptance": first,
        "acceptance_basis": review.get("acceptance_basis"),
        "current_pending_rejudication": pending,
        "pending_rejudication_sample": pending,
        "pending_ticket": _ticket_summary(ticket, actor_station=review["station"]) if ticket else None,
        "cross_station_pending": bool(review.get("cross_station_pending")),
        "resolved_cross_station_ticket": (
            _ticket_summary(resolved_ticket, actor_station=review["station"])
            if resolved_ticket else None
        ),
        "reopen_count": review.get("reopen_count", 0),
    }
    return detail


def _match_reason(station: str, sample_date: str) -> str:
    return f"同站同次水样：{station} / {sample_date}"


def _create_review(
    *,
    nutrient: dict[str, Any],
    station: str,
    sample_date: str,
    reviewer: str,
    decision: str,
    submitted_at: str,
    request_id: str,
    ticket_id: int | None = None,
) -> dict[str, Any]:
    review = {
        "id": _next_id(REVIEW_COLLECTION),
        "nutrient_id": int(nutrient["id"]),
        "station": station,
        "sample_date": sample_date,
        "reviewer": reviewer or "未署名",
        "decision": decision,
        "submitted_at": submitted_at,
        "request_id": request_id,
        "status": "未受理",
        "accepted": False,
        "acceptance_basis": None,
        "rejection_reason": None,
        "water_id": None,
        "pair_water_id": None,
        "pair_version_id": None,
        "applicable_version_id": None,
        "pending_ticket_id": ticket_id,
        "cross_station_pending": False,
        "reopen_count": 0,
        "reopened_at": None,
        "confirmed_at": None,
        "created_at": _now(),
    }
    _collection(REVIEW_COLLECTION).append(review)
    return review


def _reject(review: dict[str, Any], code: str, message: str,
            expected: dict[str, Any] | None = None) -> dict[str, Any]:
    review["status"] = "未受理"
    review["accepted"] = False
    review["rejection_reason"] = message
    _record("nutrient_review", "复核未受理", review_id=review["id"],
            code=code, message=message)
    detail = review_detail(review)
    detail.update({
        "ok": False,
        "code": code,
        "message": message,
        "expected_sample": expected,
        "pending_rejudication_sample": expected,
    })
    return detail


def submit_review(nutrient_id: Any, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """提交营养盐复核；同站同次水样匹配成功才受理。"""
    payload = payload or {}
    nutrient = _nutrient_row(nutrient_id)
    if nutrient is None:
        return {"ok": False, "code": "nutrient_not_found",
                "message": f"营养盐数据 {nutrient_id} 不存在"}

    station = _text(
        payload.get("station") or payload.get("监测站点") or nutrient.get("监测站点")
    )
    sample_date = _text(
        payload.get("sample_date") or payload.get("监测时间")
        or nutrient.get("监测时间")
    )
    reviewer = _text(payload.get("reviewer") or payload.get("复核人") or payload.get("分析员"))
    decision = _text(payload.get("decision") or payload.get("复核决定") or "复核通过")
    request_id = _text(payload.get("request_id") or payload.get("请求号"))
    submitted_at = _submitted_at(
        payload.get("submitted_at") or payload.get("提交时间"), sample_date)
    explicit_ticket_id = payload.get("ticket_id") or payload.get("重判单id")
    explicit_water_id = payload.get("water_id") or payload.get("水质数据id")

    # 同一请求号重试：直接返回第一次已受理的结果，不产生第二份复核。
    if request_id:
        for existing in _collection(REVIEW_COLLECTION):
            if (int(existing.get("nutrient_id") or 0) == int(nutrient["id"])
                    and existing.get("request_id") == request_id):
                detail = review_detail(existing)
                detail.update({
                    "ok": bool(existing.get("accepted")),
                    "duplicate": True,
                    "message": "该复核请求已处理，返回第一次受理结果",
                    "state_restored": True,
                })
                if not existing.get("accepted"):
                    detail["expected_sample"] = _pending_sample(existing)
                return detail

    ticket = _find_ticket(explicit_ticket_id) if explicit_ticket_id else None
    if explicit_ticket_id and ticket is None:
        return {"ok": False, "code": "ticket_not_found",
                "message": f"勘误重判单 {explicit_ticket_id} 不存在"}

    # 指定重判单时，样本归属以重判单为准：它只关联同站同次水样。
    if ticket is not None:
        ticket_sample = _ticket_sample(ticket)
        if station != ticket["station"]:
            review = _create_review(
                nutrient=nutrient, station=station, sample_date=sample_date,
                reviewer=reviewer, decision=decision, submitted_at=submitted_at,
                request_id=request_id, ticket_id=ticket["id"])
            review["pending_ticket_id"] = ticket["id"]
            review["cross_station_pending"] = True
            return _reject(
                review, "cross_station",
                f"重判单 {ticket['ticket_no']} 属于{ticket['station']}，"
                f"{station}不能受理该分站样本",
                ticket_sample,
            )
        if explicit_water_id and int(explicit_water_id) != int(ticket["water_id"]):
            review = _create_review(
                nutrient=nutrient, station=station, sample_date=sample_date,
                reviewer=reviewer, decision=decision, submitted_at=submitted_at,
                request_id=request_id, ticket_id=ticket["id"])
            return _reject(
                review, "sample_mismatch",
                "请求的水样与重判单登记的水样不是同一份",
                ticket_sample,
            )
        version = _find_version(ticket["correction_version_id"])
        review = _create_review(
            nutrient=nutrient, station=station, sample_date=ticket["sample_date"],
            reviewer=reviewer, decision=decision, submitted_at=submitted_at,
            request_id=request_id, ticket_id=ticket["id"])
        review.update({
            "status": "待重判" if ticket["status"] == "待重判" else "已受理",
            "accepted": True,
            "water_id": ticket["water_id"],
            "pair_water_id": ticket["water_id"],
            "pair_version_id": version["id"] if version else None,
            "applicable_version_id": version["id"] if version else None,
            "first_acceptance_sample": _acceptance_sample(version),
            "acceptance_basis": {
                "rule": "按重判单关联同站同次水样",
                "station": station,
                "sample_date": ticket["sample_date"],
                "water_id": ticket["water_id"],
                "version_id": version["id"] if version else None,
                "version_no": version["version_no"] if version else None,
                "exact_station_match": True,
                "same_sample_event": True,
                "ticket_no": ticket["ticket_no"],
                "accepted_at": _now(),
                "request_id": request_id,
            },
        })
        _record("nutrient_review", "复核受理",
                review_id=review["id"], ticket_id=ticket["id"],
                pair_version_id=review["pair_version_id"])
        detail = review_detail(review)
        detail.update({
            "ok": True,
            "duplicate": False,
            "message": f"复核已按重判单 {ticket['ticket_no']} 受理",
        })
        return detail

    # 未指定重判单：严格按「站名完整相等 + 同一次采样日期」找唯一水样。
    if explicit_water_id:
        water = _water_row(explicit_water_id)
        candidates = [water] if water is not None else []
    else:
        candidates = [
            row for row in store.rows(WATER_MODULE)
            if _text(row.get("监测站点")) == station
            and _text(row.get("监测时间")) == sample_date
        ]

    review = _create_review(
        nutrient=nutrient, station=station, sample_date=sample_date,
        reviewer=reviewer, decision=decision, submitted_at=submitted_at,
        request_id=request_id)

    if not candidates:
        # 展示真正应该处理的样本：优先同名日期的待重判单，其次同日其他站样本。
        pending_tickets = [
            item for item in _collection(TICKET_COLLECTION)
            if item.get("sample_date") == sample_date and item.get("status") == "待重判"
        ]
        expected = _ticket_sample(pending_tickets[-1]) if pending_tickets else None
        code = "no_paired_sample"
        message = f"没有找到{station}在{sample_date}的同次水样，复核未受理"
        if expected is not None:
            expected["ownership"] = "other_station"
            expected["must_not_mix"] = True
            message += f"；应处理样本在{expected['station']}，不能混入{station}"
        return _reject(review, code, message, expected)

    if len(candidates) > 1:
        options = [
            {
                "water_id": row["id"],
                "station": row.get("监测站点"),
                "sample_date": row.get("监测时间"),
                "version_id": _active_version(row)["id"],
            }
            for row in candidates
        ]
        return _reject(
            review, "ambiguous_sample",
            f"{station}在{sample_date}存在多份同次水样，请指定 water_id 或重判单",
            {"candidates": options},
        )

    water = candidates[0]
    if (_text(water.get("监测站点")) != station
            or _text(water.get("监测时间")) != sample_date):
        active = _active_version(water)
        return _reject(
            review, "sample_mismatch",
            "指定水样与复核站号或采样日期不一致，复核未受理",
            _sample_payload(active),
        )

    version = _active_version(water)
    pending_ticket = next(
        (item for item in _collection(TICKET_COLLECTION)
         if int(item.get("water_id") or 0) == int(water["id"])
         and item.get("status") == "待重判"),
        None,
    )
    if pending_ticket is not None:
        review["pending_ticket_id"] = pending_ticket["id"]
        if pending_ticket["station"] != station:
            review["cross_station_pending"] = True
            return _reject(
                review, "cross_station",
                f"该水样已跨站更正到{pending_ticket['station']}，{station}不能受理",
                _ticket_sample(pending_ticket),
            )
        review["status"] = "待重判"
    else:
        review["status"] = "已受理"

    review.update({
        "accepted": True,
        "water_id": water["id"],
        "pair_water_id": water["id"],
        "pair_version_id": version["id"],
        "applicable_version_id": version["id"],
        "first_acceptance_sample": _acceptance_sample(version),
        "acceptance_basis": {
            "rule": "同站同次水样精确匹配（站名完整相等，不做包含匹配）",
            "station": station,
            "sample_date": sample_date,
            "water_id": water["id"],
            "version_id": version["id"],
            "version_no": version["version_no"],
            "version_source": version["source"],
            "exact_station_match": True,
            "same_sample_event": True,
            "accepted_at": _now(),
            "request_id": request_id,
            "sample_event": f"{station}|{sample_date}",
        },
    })
    _record("nutrient_review", "复核受理", review_id=review["id"],
            water_id=water["id"], pair_version_id=version["id"])
    detail = review_detail(review)
    detail.update({
        "ok": True,
        "duplicate": False,
        "message": (
            f"复核已受理，配对水样 {water['id']}（{station} / {sample_date}）"
            f"版本 {version['version_no']}"
        ),
    })
    return detail


def reopen_review(review_id: Any, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """重新打开复核：恢复当时受理状态，并单独列出当前待重判样本。"""
    payload = payload or {}
    review = _find_review(review_id)
    if review is None:
        return {"ok": False, "code": "review_not_found",
                "message": f"复核 {review_id} 不存在"}
    actor_station = _text(
        payload.get("actor_station") or payload.get("station") or payload.get("操作站点")
    )
    review["reopen_count"] = int(review.get("reopen_count") or 0) + 1
    review["reopened_at"] = _now()
    detail = review_detail(review)
    detail.update({
        "ok": True,
        "state_restored": True,
        "actor_station": actor_station or review["station"],
        "message": "已恢复复核当时状态；第一次受理依据与当前待重判样本分别列出",
    })
    if actor_station and actor_station != review["station"]:
        detail["scope_warning"] = (
            f"该复核属于{review['station']}，{actor_station}仅可查看，"
            "不能把其他站样本并入受理结果"
        )
    first = detail.get("first_acceptance")
    detail["first_acceptance_legal"] = bool(first and first.get("accepted") and first.get("still_valid"))
    detail["current_sample_to_rejudge"] = detail.get("pending_rejudication_sample")
    return detail


def list_reviews(**filters: Any) -> list[dict[str, Any]]:
    rows = list(_collection(REVIEW_COLLECTION))
    nutrient_id = filters.get("nutrient_id")
    if nutrient_id not in (None, ""):
        rows = [row for row in rows
                if int(row.get("nutrient_id") or 0) == int(nutrient_id)]
    water_id = filters.get("water_id")
    if water_id not in (None, ""):
        rows = [row for row in rows
                if int(row.get("water_id") or 0) == int(water_id)]
    station = filters.get("station")
    if station:
        rows = [row for row in rows if row.get("station") == station]
    status = filters.get("status")
    if status:
        rows = [row for row in rows if row.get("status") == status]
    return [review_detail(row) for row in rows]


def list_corrections(**filters: Any) -> list[dict[str, Any]]:
    rows = list(_collection(CORRECTION_COLLECTION))
    water_id = filters.get("water_id")
    if water_id not in (None, ""):
        rows = [row for row in rows if int(row.get("water_id") or 0) == int(water_id)]
    return rows


def list_tickets(**filters: Any) -> list[dict[str, Any]]:
    rows = list(_collection(TICKET_COLLECTION))
    station = filters.get("station")
    if station:
        rows = [row for row in rows if row.get("station") == station]
    water_id = filters.get("water_id")
    if water_id not in (None, ""):
        rows = [row for row in rows if int(row.get("water_id") or 0) == int(water_id)]
    status = filters.get("status")
    if status:
        rows = [row for row in rows if row.get("status") == status]
    actor_station = filters.get("actor_station")
    return [
        _ticket_summary(row, actor_station=actor_station or station) for row in rows
    ]


def water_trace(water_id: Any) -> dict[str, Any] | None:
    water = _water_row(water_id)
    if water is None:
        return None
    original = _ensure_original(water)
    versions = _versions_for(int(water["id"]))
    corrections = list_corrections(water_id=water["id"])
    tickets = [
        ticket_detail(row["id"]) for row in _collection(TICKET_COLLECTION)
        if int(row.get("water_id") or 0) == int(water["id"])
    ]
    reviews = list_reviews(water_id=water["id"])
    return {
        "ok": True,
        "water_id": int(water["id"]),
        "water_record": dict(water),
        "original_reading": _version_payload(original),
        "current_version": _version_payload(_active_version(water)),
        "versions": [_version_payload(item) for item in versions],
        "corrections": corrections,
        "confirmed_corrections": [
            item for item in corrections if item.get("status") == "已确认"
        ],
        "tickets": tickets,
        "reviews": reviews,
        "traceable": True,
    }


# ---------------------------------------------------------------------------
# 工作台
# ---------------------------------------------------------------------------
def nutrient_workbench(nutrient_id: Any, *,
                       ticket_id: Any = None,
                       actor_station: str | None = None) -> dict[str, Any]:
    nutrient = _nutrient_row(nutrient_id)
    if nutrient is None:
        return {"ok": False, "code": "nutrient_not_found",
                "message": f"营养盐数据 {nutrient_id} 不存在"}

    station = _text(nutrient.get("监测站点"))
    sample_date = _text(nutrient.get("监测时间"))

    linked_ticket = _find_ticket(ticket_id) if ticket_id else None
    if ticket_id and linked_ticket is None:
        return {"ok": False, "code": "ticket_not_found",
                "message": f"勘误重判单 {ticket_id} 不存在"}

    tickets = [
        row for row in _collection(TICKET_COLLECTION)
        if row.get("sample_date") == sample_date
        and (linked_ticket is None or int(row["id"]) == int(linked_ticket["id"]))
    ]
    if linked_ticket is not None and linked_ticket not in tickets:
        tickets.append(linked_ticket)

    exact = [row for row in tickets if row.get("station") == station]
    cross = [row for row in tickets if row.get("station") != station]
    # 有同站重判单时优先同站；否则把同日其他站的重判单作为「应处理样本」展示，
    # 但明确标注不可并入当前站。
    target = linked_ticket or (exact[-1] if exact else (cross[-1] if cross else None))

    # 水样记录：优先重判单关联的那一份；否则按同站同日精确取唯一记录。
    water = None
    versions: list[dict[str, Any]] = []
    correction_version = None
    if target is not None:
        water = _water_row(target["water_id"])
        correction_version = _find_version(target["correction_version_id"])
        if water is not None:
            versions = _versions_for(int(water["id"]))
    else:
        candidates = [
            row for row in store.rows(WATER_MODULE)
            if _text(row.get("监测站点")) == station
            and _text(row.get("监测时间")) == sample_date
        ]
        if len(candidates) == 1:
            water = candidates[0]
            versions = _versions_for(int(water["id"]))
            correction_version = _active_version(water)

    expected_sample = (
        _ticket_sample(target) if target is not None
        else (_version_payload(correction_version) if correction_version else None)
    )
    if expected_sample is not None and target is not None and target["station"] != station:
        expected_sample["ownership"] = "other_station"
        expected_sample["must_not_mix"] = True

    # 当前营养盐站号自己的同日水样：即使本次读到的是其他站的重判单，也单独列出，
    # 方便主站人员看清「本站样本」与「应处理的分站样本」是两份，不能混用。
    # 跨站更正后，本站样本可能只存在于历史版本中，因此先查当前记录，再查版本。
    station_candidates = [
        row for row in store.rows(WATER_MODULE)
        if _text(row.get("监测站点")) == station
        and _text(row.get("监测时间")) == sample_date
    ]
    station_sample = None
    if len(station_candidates) == 1:
        station_version = _active_version(station_candidates[0])
        station_sample = _sample_payload(station_version, ownership="current_station")
        station_sample["values"] = dict(station_version["values"])
    else:
        historical = [
            item for item in _collection(VERSION_COLLECTION)
            if item.get("station") == station
            and item.get("sample_date") == sample_date
        ]
        if historical:
            historical.sort(key=lambda item: (bool(item.get("active")), int(item["version_no"])))
            station_version = historical[-1]
            station_sample = _sample_payload(station_version, ownership="current_station")
            station_sample["historical"] = not bool(station_version.get("active"))
            station_sample["note"] = (
                "该站样本现有记录已跨站更正，以下是本站当时登记的版本，仅用于核对，不并入他站重判"
                if station_sample["historical"] else "本站当前版本"
            )

    mismatch = None
    if target is not None and target["station"] != station:
        mismatch = {
            "code": "station_mismatch",
            "reason": (
                f"营养盐记录属于{station}，重判单属于{target['station']}；"
                "只关联同站同次水样，不能跨站受理"
            ),
            "requested": {"station": station, "sample_date": sample_date},
            "expected_sample": expected_sample,
            "station_sample": station_sample,
        }
    elif water is None:
        mismatch = {
            "code": "no_paired_sample",
            "reason": f"没有找到{station}在{sample_date}的同次水样",
            "requested": {"station": station, "sample_date": sample_date},
            "expected_sample": expected_sample,
            "candidates": [
                {
                    "water_id": row["id"],
                    "station": row.get("监测站点"),
                    "sample_date": row.get("监测时间"),
                }
                for row in store.rows(WATER_MODULE)
                if _text(row.get("监测时间")) == sample_date
            ],
        }

    return {
        "ok": True,
        "nutrient": dict(nutrient),
        "requested": {"station": station, "sample_date": sample_date},
        "actor_station": actor_station or station,
        "owner_station": target["station"] if target is not None else station,
        "tickets": [_ticket_summary(row, actor_station=actor_station or station) for row in tickets],
        "matching_tickets": [row["ticket_no"] for row in exact],
        "cross_station_tickets": [row["ticket_no"] for row in cross],
        "ticket": _ticket_summary(target, actor_station=actor_station or station) if target else None,
        "water_record": dict(water) if water is not None else None,
        "station_sample": station_sample,
        "correction_version": _version_payload(correction_version),
        "versions": [_version_payload(item) for item in versions],
        "correction": _find_correction(target["correction_id"]) if target else None,
        "original_reading": _version_payload(_find_version(target["original_version_id"])) if target else None,
        "mismatch": mismatch,
        "expected_sample": expected_sample,
        "reviews": [
            review_detail(row) for row in _collection(REVIEW_COLLECTION)
            if int(row.get("nutrient_id") or 0) == int(nutrient["id"])
        ],
        "actions": ["提交复核", "打开重判"],
        "reopen_hint": "同一页面参数（nutrient/ticket）可直接恢复当前工作台状态",
    }


def workspace(station: str | None = None) -> dict[str, Any]:
    rows = list_tickets(station=station, actor_station=station)
    reviews = list_reviews(station=station) if station else list_reviews()
    corrections = list_corrections()
    water_rows = [
        row for row in store.rows(WATER_MODULE)
        if not station or _text(row.get("监测站点")) == station
    ]
    return {
        "ok": True,
        "station": station,
        "samples": [
            {
                "water_id": row["id"],
                "station": row.get("监测站点"),
                "sample_date": row.get("监测时间"),
                "status": row.get("status"),
                "values": _snapshot(row),
                "current_version": _version_payload(_active_version(row)),
            }
            for row in water_rows
        ],
        "tickets": rows,
        "pending_tickets": [row for row in rows if row["status"] == "待重判"],
        "reviews": reviews,
        "corrections": corrections,
        "versions": [
            version for version in (
                _version_payload(item)
                for item in _collection(VERSION_COLLECTION)
                if not station or item.get("station") == station
                or any(int(t.get("water_id") or 0) == int(item["water_id"])
                       for t in rows)
            ) if version is not None
        ],
    }
