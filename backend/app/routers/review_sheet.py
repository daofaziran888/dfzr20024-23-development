"""异文审校底稿路由：异文明细、底稿签发/下载、回传、确认与补审。"""
from __future__ import annotations

import csv
import io
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.services.review_sheet import ReviewSheetService

router = APIRouter(prefix="/api", tags=["异文审校底稿"])
service = ReviewSheetService()


class VariantPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)


class IssuePayload(BaseModel):
    校勘员: str
    释读人: str = ""


class ReturnPayload(BaseModel):
    request_id: str | None = None
    释读人: str
    意见: list[dict[str, Any]] = Field(default_factory=list)


class ConfirmPayload(BaseModel):
    确认人: str
    仅确认: list[str] | None = None


class ResolvePayload(BaseModel):
    审校人: str
    意见: str
    结论: str


# ---------------------------------------------------------------- 异文明细

@router.get("/version_diff/{diff_id}/variants")
def list_variants(diff_id: int) -> dict[str, Any]:
    rows = service.list_variants(diff_id)
    if rows is None:
        raise HTTPException(status_code=404, detail=f"比对记录 {diff_id} 不存在或已归档")
    return {"items": rows, "total": len(rows)}


@router.post("/version_diff/{diff_id}/variants")
def add_variant(diff_id: int, payload: VariantPayload) -> dict[str, Any]:
    variant, message = service.add_variant(diff_id, payload.values)
    return {"ok": variant is not None, "message": message, "entry": variant}


@router.put("/version_diff/{diff_id}/variants/{variant_id}")
def update_variant(diff_id: int, variant_id: int, payload: VariantPayload) -> dict[str, Any]:
    variant, message = service.update_variant(diff_id, variant_id, payload.values)
    return {"ok": variant is not None, "message": message, "entry": variant}


# ---------------------------------------------------------------- 底稿签发

@router.post("/version_diff/{diff_id}/review_sheets")
def issue_sheet(diff_id: int, payload: IssuePayload) -> dict[str, Any]:
    sheet, message = service.issue_sheet(diff_id, payload.校勘员, payload.释读人)
    return {"ok": sheet is not None, "message": message, "entry": sheet}


@router.get("/version_diff/{diff_id}/review_sheets")
def list_sheets(diff_id: int) -> dict[str, Any]:
    sheets = service.list_sheets(diff_id)
    if sheets is None:
        raise HTTPException(status_code=404, detail=f"比对记录 {diff_id} 不存在或已归档")
    return {"items": sheets, "total": len(sheets)}


@router.get("/review_sheets/{sheet_no}")
def get_sheet(sheet_no: str) -> dict[str, Any]:
    sheet = service.get_sheet(sheet_no)
    if sheet is None:
        raise HTTPException(status_code=404, detail=f"审校底稿 {sheet_no} 不存在")
    return sheet


@router.get("/review_sheets/{sheet_no}/download")
def download_sheet(sheet_no: str) -> StreamingResponse:
    """下载异文审校回填单：含对照文段、异文标识与内容指纹，意见列留空待填。"""
    sheet = service.get_sheet(sheet_no)
    if sheet is None:
        raise HTTPException(status_code=404, detail=f"审校底稿 {sheet_no} 不存在")
    output = io.StringIO()
    output.write("﻿")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["底稿编号", "异文标识", "页号", "底本原文", "对照原文",
                     "内容指纹", "审校意见", "审校结论"])
    for item in sheet["条目"]:
        writer.writerow([
            sheet_no, item["异文标识"], item["页号"], item["底本原文"], item["对照原文"],
            item["内容指纹"], item.get("回传意见") or "", item.get("意见结论") or "",
        ])
    return StreamingResponse(
        iter([output.getvalue()]), media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{sheet_no}.csv"'},
    )


# ---------------------------------------------------------------- 回传与确认

@router.post("/review_sheets/{sheet_no}/returns")
def submit_return(sheet_no: str, payload: ReturnPayload) -> dict[str, Any]:
    """释读人上传原回填单。同一 request_id 重试按原申请返回，不重复写入。"""
    record, message, created = service.submit_return(
        sheet_no, payload.释读人, payload.意见, payload.request_id or "",
    )
    return {"ok": record is not None, "message": message, "entry": record, "created": created}


@router.get("/review_sheets/{sheet_no}/returns")
def list_returns(sheet_no: str) -> dict[str, Any]:
    rows = service.list_returns(sheet_no)
    if rows is None:
        raise HTTPException(status_code=404, detail=f"审校底稿 {sheet_no} 不存在")
    return {"items": rows, "total": len(rows)}


@router.post("/review_sheets/{sheet_no}/confirm")
def confirm_sheet(sheet_no: str, payload: ConfirmPayload) -> dict[str, Any]:
    """确认回传意见：逐条校验内容指纹，有效项先回收；冲突条目转补审。"""
    summary, message = service.confirm(sheet_no, payload.确认人, payload.仅确认)
    return {"ok": summary is not None, "message": message, "entry": summary}


@router.get("/review_sheets/{sheet_no}/followups")
def list_followups(sheet_no: str) -> dict[str, Any]:
    rows = service.list_followups(sheet_no)
    if rows is None:
        raise HTTPException(status_code=404, detail=f"审校底稿 {sheet_no} 不存在")
    return {"items": rows, "total": len(rows)}


@router.post("/review_sheets/{sheet_no}/followups/{followup_id}/resolve")
def resolve_followup(sheet_no: str, followup_id: int, payload: ResolvePayload) -> dict[str, Any]:
    followup, message = service.resolve_followup(
        sheet_no, followup_id, payload.审校人, payload.意见, payload.结论,
    )
    return {"ok": followup is not None, "message": message, "entry": followup}
