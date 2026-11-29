"""水质勘误、勘误重判单与营养盐复核重判接口。

固定前缀 /api/errata 与 /api/nutrient，避免被资源路由 /api/{module}/{entry_id} 抢占。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from app.services import errata

router = APIRouter(prefix="/api", tags=["水质勘误与重判"])


@router.post("/errata/corrections")
def create_correction(payload: dict[str, Any]) -> dict[str, Any]:
    """登记水质勘误：旧读数保留，新值进入勘误版本，并生成一张重判单。"""
    return errata.submit_correction(payload)


@router.get("/errata/corrections")
def list_corrections(water_id: int | None = Query(default=None)) -> dict[str, Any]:
    items = errata.list_corrections(water_id=water_id)
    return {"items": items, "total": len(items)}


@router.get("/errata/tickets")
def list_tickets(
    station: str | None = Query(default=None),
    water_id: int | None = Query(default=None),
    status: str | None = Query(default=None),
    actor_station: str | None = Query(default=None),
) -> dict[str, Any]:
    items = errata.list_tickets(
        station=station, water_id=water_id, status=status,
        actor_station=actor_station)
    return {"items": items, "total": len(items)}


@router.get("/errata/tickets/{ticket_id}")
def get_ticket(ticket_id: int) -> dict[str, Any]:
    detail = errata.ticket_detail(ticket_id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"勘误重判单 {ticket_id} 不存在")
    return detail


@router.post("/errata/tickets/{ticket_id}/open")
def open_ticket(ticket_id: int, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """打开重判：返回本次重判使用的勘误样本，并校验站号归属。"""
    result = errata.open_ticket(ticket_id, payload or {})
    if not result.get("ok") and result.get("code") == "ticket_not_found":
        raise HTTPException(status_code=404, detail=result["message"])
    return result


@router.post("/errata/tickets/{ticket_id}/confirm")
def confirm_ticket(ticket_id: int, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """确认重判：留下更正人、提交时间和新值，并让同站复核落到勘误版本。"""
    result = errata.confirm_ticket(ticket_id, payload or {})
    if not result.get("ok") and result.get("code") == "ticket_not_found":
        raise HTTPException(status_code=404, detail=result["message"])
    return result


@router.get("/errata/waters/{water_id}/trace")
def trace_water(water_id: int) -> dict[str, Any]:
    """水质读数追溯：原始读数、勘误版本、重判单与已确认复核。"""
    detail = errata.water_trace(water_id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"水质数据 {water_id} 不存在")
    return detail


@router.get("/errata/workspace")
def errata_workspace(station: str | None = Query(default=None)) -> dict[str, Any]:
    return errata.workspace(station=station)


@router.get("/nutrient/workbench")
def nutrient_workbench(
    nutrient_id: int = Query(...),
    ticket_id: int | None = Query(default=None),
    actor_station: str | None = Query(default=None),
) -> dict[str, Any]:
    """营养盐工作台：读取水样记录与更正版本，允许提交复核或打开重判。"""
    result = errata.nutrient_workbench(
        nutrient_id, ticket_id=ticket_id, actor_station=actor_station)
    if not result.get("ok") and result.get("code") == "nutrient_not_found":
        raise HTTPException(status_code=404, detail=result["message"])
    return result


@router.post("/nutrient/reviews")
def submit_review(payload: dict[str, Any]) -> dict[str, Any]:
    """提交营养盐复核：只关联同站同次水样，不匹配时返回应处理样本。"""
    nutrient_id = payload.get("nutrient_id") or payload.get("营养盐数据id")
    return errata.submit_review(nutrient_id, payload)


@router.get("/nutrient/reviews")
def list_reviews(
    nutrient_id: int | None = Query(default=None),
    water_id: int | None = Query(default=None),
    station: str | None = Query(default=None),
    status: str | None = Query(default=None),
) -> dict[str, Any]:
    items = errata.list_reviews(
        nutrient_id=nutrient_id, water_id=water_id, station=station, status=status)
    return {"items": items, "total": len(items)}


@router.get("/nutrient/reviews/{review_id}")
def get_review(review_id: int) -> dict[str, Any]:
    for detail in errata.list_reviews():
        if int(detail["review_id"]) == review_id:
            return detail
    raise HTTPException(status_code=404, detail=f"复核 {review_id} 不存在")


@router.post("/nutrient/reviews/{review_id}/reopen")
def reopen_review(review_id: int, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """重新打开复核：恢复当时受理状态，分别列出首次受理依据和当前待重判样本。"""
    result = errata.reopen_review(review_id, payload or {})
    if not result.get("ok") and result.get("code") == "review_not_found":
        raise HTTPException(status_code=404, detail=result["message"])
    return result


# ---------------------------------------------------------------------------
# 模块内的快捷别名：从水质/营养盐工作台直接进入同一套领域逻辑。
# ---------------------------------------------------------------------------
def _correction_payload(water_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    body = dict(payload)
    body.setdefault("water_id", water_id)
    return body


@router.post("/water_quality/{water_id}/errata")
def water_errata_entry(water_id: int, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """水质工作台的勘误入口：与 /api/errata/corrections 等价。"""
    result = errata.submit_correction(_correction_payload(water_id, payload or {}))
    if not result.get("ok") and result.get("code") == "water_not_found":
        raise HTTPException(status_code=404, detail=result["message"])
    return result


@router.get("/water_quality/{water_id}/trace")
def water_errata_trace(water_id: int) -> dict[str, Any]:
    detail = errata.water_trace(water_id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"水质数据 {water_id} 不存在")
    return detail


@router.get("/nutrient_monitor/{nutrient_id}/workbench")
def nutrient_workbench_alias(
    nutrient_id: int,
    ticket_id: int | None = Query(default=None),
    actor_station: str | None = Query(default=None),
) -> dict[str, Any]:
    result = errata.nutrient_workbench(
        nutrient_id, ticket_id=ticket_id, actor_station=actor_station)
    if not result.get("ok") and result.get("code") == "nutrient_not_found":
        raise HTTPException(status_code=404, detail=result["message"])
    return result


@router.post("/nutrient_monitor/{nutrient_id}/reviews")
def submit_review_alias(nutrient_id: int, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    return errata.submit_review(nutrient_id, payload or {})

