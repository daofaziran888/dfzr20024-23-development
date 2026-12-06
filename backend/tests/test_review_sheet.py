"""异文审校底稿（导出审校底稿）业务测试。

覆盖：签发绑定与隔离、回传幂等、指纹冲突检测、有效项先回收、
确认/释读稿最多写入一次、补审流程、历史快照与原意见追查。
"""
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

import uuid

from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)

A1_TEXT_V1 = "诸菩萨摩诃萨修行般若波罗蜜多时，于一切法不应住着"
A1_TEXT_V2 = "诸菩萨摩诃萨修行般若波罗蜜多时，于一切法不应住著"
A1_REF = "诸菩萨摩诃萨修行般若波罗蜜多时，于一切法不应著住"
A2_TEXT = "若菩萨摩诃萨于一切法无所住者，是则名为真净菩萨"
A2_REF = "若菩萨摩诃萨于一切法无所住者，是则名为清净菩萨"


def _new_diff() -> int:
    """创建一条独立比对记录，避免测试间互相污染。"""
    resp = client.post("/api/version_diff", json={
        "values": {
            "古籍编号": "BK-0001",
            "对照版本": f"高丽藏本大般若经（再校{uuid.uuid4().hex[:6]}）",
            "异文条数": "2",
            "校勘结论": "初校完成，第8页异文待审校",
            "比对日期": "2026-11-01",
            "校勘人": "刘研究员",
        }
    })
    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is True
    return data["entry"]["id"]


def _add_variant(diff_id: int, marker: str, base: str, ref: str, page: str = "8") -> dict:
    resp = client.post(f"/api/version_diff/{diff_id}/variants", json={
        "values": {"页号": page, "异文标识": marker, "底本原文": base, "对照原文": ref}
    })
    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is True, data["message"]
    return data["entry"]


def _issue(diff_id: int) -> str:
    resp = client.post(f"/api/version_diff/{diff_id}/review_sheets",
                       json={"校勘员": "刘研究员", "释读人": "释慧明"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is True, data["message"]
    return data["entry"]["底稿编号"]


def _return(sheet_no: str, request_id: str, opinions: list[dict]) -> dict:
    resp = client.post(f"/api/review_sheets/{sheet_no}/returns",
                       json={"request_id": request_id, "释读人": "释慧明", "意见": opinions})
    assert resp.status_code == 200
    return resp.json()


def _prepare_sheet_with_return() -> tuple[int, str, str]:
    """建好 比对记录→异文a1/a2→底稿→回传 的完整前置，返回 (比对记录ID, 底稿编号, request_id)。"""
    diff_id = _new_diff()
    _add_variant(diff_id, "a1", A1_TEXT_V1, A1_REF)
    _add_variant(diff_id, "a2", A2_TEXT, A2_REF)
    sheet_no = _issue(diff_id)
    request_id = f"ret-{uuid.uuid4().hex[:12]}"
    result = _return(sheet_no, request_id, [
        {"异文标识": "a1", "意见": "「住着」当作「著住」，从高丽藏本", "结论": "采纳"},
        {"异文标识": "a2", "意见": "「真净」系宋本异文，建议保留底本", "结论": "否决"},
    ])
    assert result["ok"] is True and result["created"] is True
    return diff_id, sheet_no, request_id


# ---------------------------------------------------------------- 签发与隔离

def test_issue_sheet_binds_book_version_and_original_text():
    """底稿绑定古籍、对照版本与每条异文的原始原文；另一册同位置异文不得进入。"""
    diff_id = _new_diff()
    _add_variant(diff_id, "a1", A1_TEXT_V1, A1_REF)
    _add_variant(diff_id, "a2", A2_TEXT, A2_REF)
    sheet_no = _issue(diff_id)

    resp = client.get(f"/api/review_sheets/{sheet_no}")
    assert resp.status_code == 200
    sheet = resp.json()
    assert sheet["古籍编号"] == "BK-0001"
    assert sheet["对照版本"].startswith("高丽藏本大般若经")
    assert sheet["状态"] == "已发出"
    assert sheet["比对记录ID"] == diff_id
    markers = [item["异文标识"] for item in sheet["条目"]]
    assert markers == ["a1", "a2"]
    a1 = sheet["条目"][0]
    assert a1["页号"] == "8"
    assert a1["底本原文"] == A1_TEXT_V1
    assert a1["对照原文"] == A1_REF
    assert a1["内容指纹"]
    # 种子数据中另一册 BK-0003 在第8页也有异文 a1（元圃/玄圃），不得混入本底稿。
    for item in sheet["条目"]:
        assert "元圃" not in item["底本原文"]
        assert "玄圃" not in item["对照原文"]
        assert item["意见状态"] == "待回传"


def test_issue_sheet_requires_variants():
    """未登记异文明细的比对记录不能签发底稿。"""
    diff_id = _new_diff()
    resp = client.post(f"/api/version_diff/{diff_id}/review_sheets",
                       json={"校勘员": "刘研究员"})
    assert resp.status_code == 200
    assert resp.json()["ok"] is False


def test_issue_sheet_missing_diff():
    resp = client.post("/api/version_diff/999999/review_sheets",
                       json={"校勘员": "刘研究员"})
    assert resp.status_code == 200
    assert resp.json()["ok"] is False


def test_download_sheet_csv():
    """回填单文件含对照文段、异文标识与内容指纹，意见列待填。"""
    diff_id = _new_diff()
    _add_variant(diff_id, "a1", A1_TEXT_V1, A1_REF)
    sheet_no = _issue(diff_id)
    resp = client.get(f"/api/review_sheets/{sheet_no}/download")
    assert resp.status_code == 200
    assert "text/csv" in resp.headers["content-type"]
    body = resp.text
    assert "底稿编号" in body and "内容指纹" in body and "审校意见" in body
    assert "a1" in body and A1_TEXT_V1 in body


# ---------------------------------------------------------------- 异文登记

def test_add_variant_binds_diff_book_and_version():
    """异文的古籍编号/对照版本以比对记录为准，防止他册异文混入。"""
    diff_id = _new_diff()
    variant = _add_variant(diff_id, "a1", A1_TEXT_V1, A1_REF)
    assert variant["古籍编号"] == "BK-0001"
    assert variant["对照版本"].startswith("高丽藏本大般若经")
    # 重复标识拒绝
    resp = client.post(f"/api/version_diff/{diff_id}/variants", json={
        "values": {"页号": "9", "异文标识": "a1", "底本原文": "x", "对照原文": "y"}
    })
    assert resp.json()["ok"] is False
    # 缺字段拒绝
    resp = client.post(f"/api/version_diff/{diff_id}/variants", json={
        "values": {"页号": "9", "异文标识": "a3"}
    })
    assert resp.json()["ok"] is False


# ---------------------------------------------------------------- 回传

def test_return_validation_rejects_foreign_marker_and_bad_fields():
    """回传校验：非本底稿标识、空意见、非法结论、错误指纹均拒收。"""
    diff_id = _new_diff()
    _add_variant(diff_id, "a1", A1_TEXT_V1, A1_REF)
    sheet_no = _issue(diff_id)
    rid = f"ret-{uuid.uuid4().hex[:12]}"
    # 非本底稿的异文标识（如另一册的 b9）
    result = _return(sheet_no, rid, [{"异文标识": "b9", "意见": "x", "结论": "采纳"}])
    assert result["ok"] is False and "不属于本底稿" in result["message"]
    # 空意见
    result = _return(sheet_no, rid, [{"异文标识": "a1", "意见": " ", "结论": "采纳"}])
    assert result["ok"] is False and "缺少明确审校意见" in result["message"]
    # 非法结论
    result = _return(sheet_no, rid, [{"异文标识": "a1", "意见": "x", "结论": "通过"}])
    assert result["ok"] is False and "结论" in result["message"]
    # 错误指纹
    result = _return(sheet_no, rid, [
        {"异文标识": "a1", "意见": "x", "结论": "采纳", "基于指纹": "deadbeef"}])
    assert result["ok"] is False and "指纹" in result["message"]
    # 全部拒收后底稿状态不变
    sheet = client.get(f"/api/review_sheets/{sheet_no}").json()
    assert sheet["状态"] == "已发出"
    assert sheet["条目"][0]["意见状态"] == "待回传"


def test_return_idempotent_retry():
    """同一回填单提交中断后按原申请重试：不重复写入，返回首次结果。"""
    diff_id = _new_diff()
    _add_variant(diff_id, "a1", A1_TEXT_V1, A1_REF)
    sheet_no = _issue(diff_id)
    rid = f"ret-{uuid.uuid4().hex[:12]}"
    opinions = [{"异文标识": "a1", "意见": "从高丽藏本", "结论": "采纳"}]
    first = _return(sheet_no, rid, opinions)
    assert first["ok"] is True and first["created"] is True
    # 中断后按原 request_id 重试
    retry = _return(sheet_no, rid, opinions)
    assert retry["ok"] is True and retry["created"] is False
    assert "未重复写入" in retry["message"]
    returns = client.get(f"/api/review_sheets/{sheet_no}/returns").json()
    assert returns["total"] == 1


# ---------------------------------------------------------------- 确认与冲突

def test_confirm_valid_items_first_and_conflict_to_followup():
    """a1更正与回传确认相遇：a2有效项先确认回收，a1冲突转补审，历史可查。"""
    diff_id, sheet_no, _ = _prepare_sheet_with_return()

    # 校勘员更正对照：a1 底本原文更新（指纹变化）
    variants = client.get(f"/api/version_diff/{diff_id}/variants").json()["items"]
    a1_id = next(v["id"] for v in variants if v["异文标识"] == "a1")
    resp = client.put(f"/api/version_diff/{diff_id}/variants/{a1_id}",
                      json={"values": {"底本原文": A1_TEXT_V2}})
    assert resp.json()["ok"] is True

    # 已领取底稿的历史内容在校勘结论更新后仍能查回
    sheet = client.get(f"/api/review_sheets/{sheet_no}").json()
    a1, a2 = sheet["条目"]
    assert a1["底本原文"] == A1_TEXT_V1  # 快照不变
    assert a1["当前底本原文"] == A1_TEXT_V2
    assert a1["内容已更正"] is True
    assert a2["内容已更正"] is False
    # 释读员可查明：a2 可先确认，a1 需补审
    assert a2["可确认性"].startswith("可确认")
    assert a1["可确认性"].startswith("需补审")

    # 确认：a2 有效项先回收，a1 冲突不得静默套用
    resp = client.post(f"/api/review_sheets/{sheet_no}/confirm",
                       json={"确认人": "何教授"})
    summary = resp.json()
    assert summary["ok"] is True
    results = {r["异文标识"]: r["结果"] for r in summary["entry"]["处理结果"]}
    assert results["a2"] == "已确认"
    assert results["a1"] == "冲突"
    assert summary["entry"]["状态"] == "有冲突待补审"

    # a2 生成已确认释读稿并关联底稿编号；a1 未生成
    resp = client.get(f"/api/transcript?底稿编号={sheet_no}")
    rows = resp.json()["items"]
    assert len(rows) == 1
    assert rows[0]["异文标识"] == "a2"
    assert rows[0]["底稿编号"] == sheet_no
    assert rows[0]["status"] == "已确认"
    assert rows[0]["原文段落"] == A2_TEXT  # 这轮意见适用的文段明确
    assert rows[0]["释读结果"] == "「真净」系宋本异文，建议保留底本"

    # a1 形成补审事项：原意见、原快照、当前内容均可查
    followups = client.get(f"/api/review_sheets/{sheet_no}/followups").json()["items"]
    assert len(followups) == 1
    followup = followups[0]
    assert followup["异文标识"] == "a1"
    assert followup["状态"] == "待补审"
    assert followup["原意见"] == "「住着」当作「著住」，从高丽藏本"
    assert followup["原底本原文"] == A1_TEXT_V1
    assert followup["当前底本原文"] == A1_TEXT_V2

    # 确认幂等：重复确认不重复写释读稿与补审事项
    resp = client.post(f"/api/review_sheets/{sheet_no}/confirm",
                       json={"确认人": "何教授"})
    assert resp.json()["ok"] is True
    rows = client.get(f"/api/transcript?底稿编号={sheet_no}").json()["items"]
    assert len(rows) == 1
    followups = client.get(f"/api/review_sheets/{sheet_no}/followups").json()["items"]
    assert len(followups) == 1

    # 原 a1 回传意见留痕可追查
    returns = client.get(f"/api/review_sheets/{sheet_no}/returns").json()["items"]
    assert len(returns) == 1
    a1_opinion = next(o for o in returns[0]["意见"] if o["异文标识"] == "a1")
    assert a1_opinion["意见"] == "「住着」当作「著住」，从高丽藏本"


def test_followup_resolve_then_confirm():
    """补审后 a1 可再确认：释读稿按新文段生成，底稿全部确认。"""
    diff_id, sheet_no, _ = _prepare_sheet_with_return()
    variants = client.get(f"/api/version_diff/{diff_id}/variants").json()["items"]
    a1_id = next(v["id"] for v in variants if v["异文标识"] == "a1")
    client.put(f"/api/version_diff/{diff_id}/variants/{a1_id}",
               json={"values": {"底本原文": A1_TEXT_V2}})
    client.post(f"/api/review_sheets/{sheet_no}/confirm", json={"确认人": "何教授"})

    followups = client.get(f"/api/review_sheets/{sheet_no}/followups").json()["items"]
    resp = client.post(
        f"/api/review_sheets/{sheet_no}/followups/{followups[0]['id']}/resolve",
        json={"审校人": "沈教授", "意见": "更正后「住著」与藏本合，可从", "结论": "采纳"})
    assert resp.json()["ok"] is True
    # 补审事项不可重复提交
    resp = client.post(
        f"/api/review_sheets/{sheet_no}/followups/{followups[0]['id']}/resolve",
        json={"审校人": "沈教授", "意见": "重复提交", "结论": "采纳"})
    assert resp.json()["ok"] is False

    resp = client.post(f"/api/review_sheets/{sheet_no}/confirm",
                       json={"确认人": "何教授"})
    summary = resp.json()["entry"]
    assert summary["状态"] == "已确认"
    results = {r["异文标识"]: r["结果"] for r in summary["处理结果"]}
    assert results["a1"] == "已确认"

    rows = client.get(f"/api/transcript?底稿编号={sheet_no}").json()["items"]
    assert len(rows) == 2
    a1_row = next(r for r in rows if r["异文标识"] == "a1")
    assert a1_row["原文段落"] == A1_TEXT_V2  # 补审意见适用于更正后的文段
    assert a1_row["释读结果"] == "更正后「住著」与藏本合，可从"
    assert a1_row["审校人"] == "何教授"


def test_confirm_partial_only():
    """支持按异文标识部分确认：未指定条目保持已回传。"""
    _, sheet_no, _ = _prepare_sheet_with_return()
    resp = client.post(f"/api/review_sheets/{sheet_no}/confirm",
                       json={"确认人": "何教授", "仅确认": ["a2"]})
    summary = resp.json()["entry"]
    assert summary["状态"] == "部分确认"
    results = {r["异文标识"]: r["结果"] for r in summary["处理结果"]}
    assert results == {"a2": "已确认"}
    sheet = client.get(f"/api/review_sheets/{sheet_no}").json()
    states = {it["异文标识"]: it["意见状态"] for it in sheet["条目"]}
    assert states == {"a1": "已回传", "a2": "已确认"}
    rows = client.get(f"/api/transcript?底稿编号={sheet_no}").json()["items"]
    assert len(rows) == 1 and rows[0]["异文标识"] == "a2"


def test_confirmed_item_rejects_new_return():
    """已确认条目不再接受回传覆盖。"""
    _, sheet_no, _ = _prepare_sheet_with_return()
    client.post(f"/api/review_sheets/{sheet_no}/confirm",
                json={"确认人": "何教授", "仅确认": ["a2"]})
    result = _return(sheet_no, f"ret-{uuid.uuid4().hex[:12]}", [
        {"异文标识": "a2", "意见": "反悔意见", "结论": "采纳"}])
    assert result["ok"] is False and "已确认" in result["message"]


def test_transcript_filter_by_sheet_no():
    """释读记录页按底稿编号检索实际已确认的释读稿。"""
    _, sheet_no, _ = _prepare_sheet_with_return()
    client.post(f"/api/review_sheets/{sheet_no}/confirm",
                json={"确认人": "何教授", "仅确认": ["a2"]})
    resp = client.get(f"/api/transcript?底稿编号={sheet_no}")
    assert resp.status_code == 200
    rows = resp.json()["items"]
    assert len(rows) == 1
    assert rows[0]["底稿编号"] == sheet_no
    # 不存在的底稿编号查不到记录
    resp = client.get("/api/transcript?底稿编号=RS-0-000")
    assert resp.json()["total"] == 0
