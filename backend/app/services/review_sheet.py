"""异文审校底稿领域服务。

业务流程：
1. 校勘员在比对记录上登记/更正异文明细（绑定古籍编号与对照版本）；
2. 校勘员签发审校底稿（异文审校回填单），对每条异文做内容快照并计算内容指纹；
3. 释读人下载回填单，按异文标识填写意见后上传原回填单（按 request_id 幂等）；
4. 校勘员确认回传意见：意见基于指纹与当前异文指纹一致的逐条确认并生成释读稿
   （每条最多写入一次）；异文已更正的条目标记冲突、生成补审事项，绝不把旧意见
   静默套到新的异文内容上；
5. 补审完成后可再次确认。已发出底稿的快照、原回传意见全程留痕可查。
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime
from typing import Any

from app.store import store

VARIANT_TABLE = "diff_variant"
SHEET_TABLE = "review_sheet"
RETURN_TABLE = "review_return"
FOLLOWUP_TABLE = "review_followup"
TRANSCRIPT_TABLE = "transcript"
DIFF_TABLE = "version_diff"

ALLOWED_VERDICTS = ("采纳", "存疑", "否决")

# 底稿状态
SHEET_ISSUED = "已发出"
SHEET_RETURNED = "已回传"
SHEET_PARTIAL = "部分确认"
SHEET_CONFIRMED = "已确认"
SHEET_CONFLICT = "有冲突待补审"

# 条目意见状态
ITEM_PENDING = "待回传"
ITEM_RETURNED = "已回传"
ITEM_CONFIRMED = "已确认"
ITEM_CONFLICT = "冲突待补审"


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _today() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def content_fingerprint(
    古籍编号: str, 对照版本: str, 页号: str, 异文标识: str, 底本原文: str, 对照原文: str,
) -> str:
    """异文内容指纹：绑定古籍、对照版本与每条异文的原始原文。

    任一内容字段变化（含更正对照）都会改变指纹；另一册同位置异文因
    古籍编号/对照版本不同，指纹必然不同，不会混入本底稿。
    """
    raw = "␟".join([古籍编号, 对照版本, 页号, 异文标识, 底本原文, 对照原文])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _variant_fingerprint(variant: dict[str, Any]) -> str:
    return content_fingerprint(
        str(variant.get("古籍编号", "")), str(variant.get("对照版本", "")),
        str(variant.get("页号", "")), str(variant.get("异文标识", "")),
        str(variant.get("底本原文", "")), str(variant.get("对照原文", "")),
    )


def _next_id(rows: list[dict[str, Any]]) -> int:
    return max((int(row.get("id", 0)) for row in rows), default=0) + 1


def _variant_sort_key(variant: dict[str, Any]) -> tuple:
    """页号按数值排序（第8页在第12页之前），非数字页号按字符串。"""
    page = str(variant.get("页号", ""))
    page_key: tuple = (0, int(page)) if page.isdigit() else (1, page)
    return (page_key, str(variant.get("异文标识", "")))


class ReviewSheetService:
    """异文审校底稿的全部领域操作；路由层不做业务判断。"""

    # ------------------------------------------------------------------
    # 异文明细
    # ------------------------------------------------------------------
    def list_variants(self, diff_id: int) -> list[dict[str, Any]] | None:
        if store.find(DIFF_TABLE, diff_id) is None:
            return None
        rows = [
            {**v, "内容指纹": _variant_fingerprint(v)}
            for v in store.rows(VARIANT_TABLE)
            if int(v.get("比对记录ID", 0)) == diff_id
        ]
        rows.sort(key=_variant_sort_key)
        return rows

    def add_variant(self, diff_id: int, values: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        diff = store.find(DIFF_TABLE, diff_id)
        if diff is None:
            return None, f"比对记录 {diff_id} 不存在或已归档"
        missing = [
            field for field in ("页号", "异文标识", "底本原文", "对照原文")
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, f"缺少必填字段：{'、'.join(missing)}"
        marker = str(values["异文标识"]).strip()
        with store.edit_many(VARIANT_TABLE):
            rows = store.rows(VARIANT_TABLE)
            if any(
                int(v.get("比对记录ID", 0)) == diff_id and str(v.get("异文标识")) == marker
                for v in rows
            ):
                return None, f"异文标识「{marker}」在本比对记录中已存在"
            variant = {
                "id": _next_id(rows),
                "比对记录ID": diff_id,
                # 古籍编号与对照版本以比对记录为准，防止他册异文混入。
                "古籍编号": diff.get("古籍编号", ""),
                "对照版本": diff.get("对照版本", ""),
                "页号": str(values["页号"]).strip(),
                "异文标识": marker,
                "底本原文": str(values["底本原文"]).strip(),
                "对照原文": str(values["对照原文"]).strip(),
                "校勘结论": str(values.get("校勘结论") or "").strip(),
                "更新时间": _now(),
            }
            rows.append(variant)
        return {**variant, "内容指纹": _variant_fingerprint(variant)}, "异文已登记"

    def update_variant(
        self, diff_id: int, variant_id: int, values: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, str]:
        """更正异文内容/校勘结论；已发出底稿的快照不受影响，历史仍可查回。"""
        with store.edit_many(VARIANT_TABLE):
            variant = next(
                (v for v in store.rows(VARIANT_TABLE)
                 if int(v.get("比对记录ID", 0)) == diff_id and int(v.get("id", 0)) == variant_id),
                None,
            )
            if variant is None:
                return None, f"比对记录 {diff_id} 下不存在异文 {variant_id}"
            for field in ("页号", "底本原文", "对照原文", "校勘结论"):
                if field in values and values[field] is not None:
                    text = str(values[field]).strip()
                    if field in ("底本原文", "对照原文") and not text:
                        return None, f"{field}不能为空"
                    variant[field] = text
            variant["更新时间"] = _now()
        return {**variant, "内容指纹": _variant_fingerprint(variant)}, "异文已更正"

    # ------------------------------------------------------------------
    # 签发审校底稿
    # ------------------------------------------------------------------
    def issue_sheet(
        self, diff_id: int, collator: str, reader: str = ""
    ) -> tuple[dict[str, Any] | None, str]:
        diff = store.find(DIFF_TABLE, diff_id)
        if diff is None:
            return None, f"比对记录 {diff_id} 不存在或已归档"
        if not collator.strip():
            return None, "缺少校勘员，无法签发审校底稿"
        with store.edit_many(SHEET_TABLE, VARIANT_TABLE):
            variants = [
                v for v in store.rows(VARIANT_TABLE)
                if int(v.get("比对记录ID", 0)) == diff_id
            ]
            if not variants:
                return None, "该比对记录尚未登记异文明细，无法签发审校底稿"
            variants.sort(key=_variant_sort_key)
            sheets = store.rows(SHEET_TABLE)
            seq = sum(1 for s in sheets if int(s.get("比对记录ID", 0)) == diff_id) + 1
            sheet_no = f"RS-{diff_id}-{seq:03d}"
            items = []
            for index, variant in enumerate(variants, start=1):
                items.append({
                    "条目号": index,
                    "异文标识": variant["异文标识"],
                    "页号": variant["页号"],
                    # 快照：签发时刻的原始原文，之后更正不影响本底稿。
                    "底本原文": variant["底本原文"],
                    "对照原文": variant["对照原文"],
                    "内容指纹": _variant_fingerprint(variant),
                    "回传意见": None,
                    "意见结论": None,
                    "意见基于指纹": None,
                    "意见针对文段": None,
                    "意见状态": ITEM_PENDING,
                    "回传时间": None,
                    "确认人": None,
                    "确认时间": None,
                })
            sheet = {
                "id": _next_id(sheets),
                "底稿编号": sheet_no,
                "比对记录ID": diff_id,
                "古籍编号": diff.get("古籍编号", ""),
                "对照版本": diff.get("对照版本", ""),
                "校勘员": collator.strip(),
                "释读人": reader.strip(),
                "状态": SHEET_ISSUED,
                "导出时间": _now(),
                "条目": items,
            }
            sheets.append(sheet)
        return sheet, f"审校底稿 {sheet_no} 已签发，含 {len(items)} 条异文"

    def list_sheets(self, diff_id: int) -> list[dict[str, Any]] | None:
        if store.find(DIFF_TABLE, diff_id) is None:
            return None
        return [
            self._sheet_summary(sheet)
            for sheet in store.rows(SHEET_TABLE)
            if int(sheet.get("比对记录ID", 0)) == diff_id
        ]

    @staticmethod
    def _sheet_summary(sheet: dict[str, Any]) -> dict[str, Any]:
        return {
            "底稿编号": sheet["底稿编号"],
            "比对记录ID": sheet["比对记录ID"],
            "古籍编号": sheet["古籍编号"],
            "对照版本": sheet["对照版本"],
            "校勘员": sheet["校勘员"],
            "释读人": sheet.get("释读人", ""),
            "状态": sheet["状态"],
            "导出时间": sheet["导出时间"],
            "条目数": len(sheet.get("条目", [])),
        }

    # ------------------------------------------------------------------
    # 底稿详情（含每条可确认性，供释读员判断先确认还是等补审）
    # ------------------------------------------------------------------
    def get_sheet(self, sheet_no: str) -> dict[str, Any] | None:
        sheet = self._find_sheet(sheet_no)
        if sheet is None:
            return None
        variants = {
            str(v.get("异文标识")): v
            for v in store.rows(VARIANT_TABLE)
            if int(v.get("比对记录ID", 0)) == int(sheet.get("比对记录ID", 0))
        }
        detail = {k: v for k, v in sheet.items() if k != "条目"}
        detail["条目"] = [
            self._item_detail(item, variants.get(str(item.get("异文标识"))))
            for item in sheet.get("条目", [])
        ]
        return detail

    @staticmethod
    def _item_detail(item: dict[str, Any], variant: dict[str, Any] | None) -> dict[str, Any]:
        row = dict(item)
        current_fp = _variant_fingerprint(variant) if variant else None
        row["当前底本原文"] = variant.get("底本原文") if variant else None
        row["当前对照原文"] = variant.get("对照原文") if variant else None
        row["当前内容指纹"] = current_fp
        row["内容已更正"] = bool(current_fp and current_fp != item.get("内容指纹"))
        status = item.get("意见状态")
        if status == ITEM_CONFIRMED:
            row["可确认性"] = "已确认：意见与释读稿已生效"
        elif status == ITEM_RETURNED:
            if current_fp and current_fp == item.get("意见基于指纹"):
                row["可确认性"] = "可确认：意见与当前异文内容一致，可先确认回收"
            else:
                row["可确认性"] = "需补审：异文内容已更正，原意见不适用新内容"
        elif status == ITEM_CONFLICT:
            row["可确认性"] = "待补审：意见与更正后内容冲突，补审通过后方可确认"
        else:
            row["可确认性"] = "待回传：释读人尚未提交本条意见"
        return row

    # ------------------------------------------------------------------
    # 回传（幂等：同一 request_id 重试按原申请返回，不重复写入）
    # ------------------------------------------------------------------
    def submit_return(
        self, sheet_no: str, reader: str, opinions: list[dict[str, Any]], request_id: str = ""
    ) -> tuple[dict[str, Any] | None, str, bool]:
        """返回 (回传记录, 消息, 是否新写入)。"""
        reader = (reader or "").strip()
        if not reader:
            return None, "缺少释读人，无法接收回传", False
        if not opinions:
            return None, "回传意见为空，请按异文标识逐条填写", False
        with store.edit_many(SHEET_TABLE, RETURN_TABLE):
            sheet = self._find_sheet(sheet_no)
            if sheet is None:
                return None, f"审校底稿 {sheet_no} 不存在", False
            if sheet["状态"] not in (SHEET_ISSUED, SHEET_RETURNED, SHEET_PARTIAL, SHEET_CONFLICT):
                return None, f"底稿当前状态「{sheet['状态']}」不再接受回传", False
            if not request_id.strip():
                request_id = "auto-" + hashlib.sha256(
                    json.dumps([sheet_no, reader, opinions], ensure_ascii=False, sort_keys=True)
                    .encode("utf-8")
                ).hexdigest()[:16]
            request_id = request_id.strip()
            returns = store.rows(RETURN_TABLE)
            existing = next(
                (r for r in returns if r.get("request_id") == request_id), None,
            )
            if existing is not None:
                # 提交中断后按原申请重试：直接返回首次结果，不产生新记录。
                return existing, "该回传此前已接收，本次按原申请返回，未重复写入", False

            item_map = {str(it.get("异文标识")): it for it in sheet.get("条目", [])}
            errors: list[str] = []
            for op in opinions:
                marker = str(op.get("异文标识") or "").strip()
                item = item_map.get(marker)
                if item is None:
                    errors.append(
                        f"异文标识「{marker or '空'}」不属于本底稿（本底稿仅含："
                        f"{'、'.join(sorted(item_map))}），已拒收"
                    )
                    continue
                if item.get("意见状态") == ITEM_CONFIRMED:
                    errors.append(f"异文「{marker}」意见已确认，不可再回传覆盖")
                    continue
                if item.get("意见状态") == ITEM_CONFLICT:
                    errors.append(f"异文「{marker}」存在内容冲突，请通过补审事项提交新意见")
                    continue
                if not str(op.get("意见") or "").strip():
                    errors.append(f"异文「{marker}」缺少明确审校意见")
                    continue
                verdict = str(op.get("结论") or "").strip()
                if verdict not in ALLOWED_VERDICTS:
                    errors.append(
                        f"异文「{marker}」结论须为 {'/'.join(ALLOWED_VERDICTS)} 之一"
                    )
                    continue
                based_fp = str(op.get("基于指纹") or "").strip()
                if based_fp and based_fp != item.get("内容指纹"):
                    errors.append(
                        f"异文「{marker}」意见所基于的内容指纹与本底稿快照不符，"
                        "可能取自其他底稿，已拒收"
                    )
            if errors:
                return None, "；".join(errors), False

            now = _now()
            record = {
                "id": _next_id(returns),
                "request_id": request_id,
                "底稿编号": sheet_no,
                "比对记录ID": sheet["比对记录ID"],
                "古籍编号": sheet["古籍编号"],
                "释读人": reader,
                "回传时间": now,
                "意见": [],
            }
            for op in opinions:
                marker = str(op.get("异文标识") or "").strip()
                item = item_map[marker]
                record["意见"].append({
                    "异文标识": marker,
                    "意见": str(op["意见"]).strip(),
                    "结论": str(op["结论"]).strip(),
                    "基于指纹": item["内容指纹"],
                })
                item["回传意见"] = str(op["意见"]).strip()
                item["意见结论"] = str(op["结论"]).strip()
                # 回传意见针对的是底稿快照文段；确认时据此与当前异文比对。
                item["意见基于指纹"] = item["内容指纹"]
                item["意见针对文段"] = {
                    "底本原文": item["底本原文"],
                    "对照原文": item["对照原文"],
                }
                item["意见状态"] = ITEM_RETURNED
                item["回传时间"] = now
            returns.append(record)
            sheet["释读人"] = reader
            sheet["状态"] = SHEET_RETURNED
        return record, f"回传意见已接收（{len(record['意见'])} 条），待校勘员确认", True

    def list_returns(self, sheet_no: str) -> list[dict[str, Any]] | None:
        if self._find_sheet(sheet_no) is None:
            return None
        return [r for r in store.rows(RETURN_TABLE) if r.get("底稿编号") == sheet_no]

    # ------------------------------------------------------------------
    # 确认（逐条指纹校验；确认意见与释读稿最多写入一次）
    # ------------------------------------------------------------------
    def confirm(
        self, sheet_no: str, confirmer: str, only: list[str] | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        confirmer = (confirmer or "").strip()
        if not confirmer:
            return None, "缺少确认人，无法确认回传意见"
        with store.edit_many(SHEET_TABLE, VARIANT_TABLE, TRANSCRIPT_TABLE, FOLLOWUP_TABLE):
            sheet = self._find_sheet(sheet_no)
            if sheet is None:
                return None, f"审校底稿 {sheet_no} 不存在"
            variants = {
                str(v.get("异文标识")): v
                for v in store.rows(VARIANT_TABLE)
                if int(v.get("比对记录ID", 0)) == int(sheet.get("比对记录ID", 0))
            }
            transcripts = store.rows(TRANSCRIPT_TABLE)
            followups = store.rows(FOLLOWUP_TABLE)
            only_set = {m.strip() for m in only} if only else None
            results: list[dict[str, Any]] = []
            for item in sheet.get("条目", []):
                marker = str(item.get("异文标识"))
                if only_set is not None and marker not in only_set:
                    continue
                status = item.get("意见状态")
                if status == ITEM_CONFIRMED:
                    results.append({
                        "异文标识": marker, "结果": "已确认",
                        "说明": "该条目此前已确认，本次跳过（确认意见最多写入一次）",
                    })
                    continue
                if status == ITEM_PENDING:
                    results.append({
                        "异文标识": marker, "结果": "跳过", "说明": "尚无回传意见",
                    })
                    continue
                if status == ITEM_CONFLICT:
                    results.append({
                        "异文标识": marker, "结果": "待补审",
                        "说明": "意见与更正后的异文内容冲突，待补审后再确认",
                    })
                    continue
                # 已回传：校验意见基于的指纹与当前异文指纹。
                variant = variants.get(marker)
                if variant is None:
                    results.append({
                        "异文标识": marker, "结果": "异常",
                        "说明": "对应异文明细已不存在，请人工核查",
                    })
                    continue
                current_fp = _variant_fingerprint(variant)
                if current_fp != item.get("意见基于指纹"):
                    # 更正对照与回传确认相遇：旧意见不得静默套到新的异文内容上。
                    item["意见状态"] = ITEM_CONFLICT
                    open_followup = next(
                        (f for f in followups
                         if f.get("底稿编号") == sheet_no
                         and f.get("异文标识") == marker
                         and f.get("状态") == "待补审"),
                        None,
                    )
                    if open_followup is None:
                        passage = item.get("意见针对文段") or {}
                        followups.append({
                            "id": _next_id(followups),
                            "底稿编号": sheet_no,
                            "比对记录ID": sheet["比对记录ID"],
                            "古籍编号": sheet["古籍编号"],
                            "异文标识": marker,
                            "页号": item.get("页号", ""),
                            "原因": "异文内容在回传后已更正，原意见不适用新内容",
                            "原意见": item.get("回传意见"),
                            "原结论": item.get("意见结论"),
                            "原底本原文": passage.get("底本原文", item.get("底本原文")),
                            "原对照原文": passage.get("对照原文", item.get("对照原文")),
                            "当前底本原文": variant.get("底本原文"),
                            "当前对照原文": variant.get("对照原文"),
                            "状态": "待补审",
                            "创建时间": _now(),
                            "补审意见": None,
                            "补审结论": None,
                            "补审人": None,
                            "补审时间": None,
                        })
                    results.append({
                        "异文标识": marker, "结果": "冲突",
                        "说明": "异文内容已更正，原意见未套用，已形成补审事项",
                    })
                    continue
                # 指纹一致：确认并生成释读稿（按 底稿编号+异文标识 查重，最多写入一次）。
                item["意见状态"] = ITEM_CONFIRMED
                item["确认人"] = confirmer
                item["确认时间"] = _now()
                duplicate = next(
                    (t for t in transcripts
                     if t.get("底稿编号") == sheet_no and t.get("异文标识") == marker),
                    None,
                )
                if duplicate is None:
                    passage = item.get("意见针对文段") or {}
                    transcripts.append({
                        "id": _next_id(transcripts),
                        "古籍编号": sheet["古籍编号"],
                        "底稿编号": sheet_no,
                        "异文标识": marker,
                        "原文段落": passage.get("底本原文", item.get("底本原文")),
                        "释读结果": item.get("回传意见"),
                        "释读人": sheet.get("释读人", ""),
                        "释读日期": _today(),
                        "审校人": confirmer,
                        "备注": f"异文审校回填单{sheet_no}·{marker}确认生成"
                                f"（结论：{item.get('意见结论')}）",
                        "status": "已确认",
                        "pending": False,
                        "abnormal": False,
                    })
                    note = "已确认并生成释读稿"
                else:
                    note = "已确认（对应释读稿已存在，未重复写入）"
                results.append({"异文标识": marker, "结果": "已确认", "说明": note})
            self._refresh_sheet_status(sheet)
            summary = {
                "底稿编号": sheet_no,
                "状态": sheet["状态"],
                "确认人": confirmer,
                "处理结果": results,
            }
        return summary, "回传意见确认处理完成"

    @staticmethod
    def _refresh_sheet_status(sheet: dict[str, Any]) -> None:
        statuses = [str(it.get("意见状态")) for it in sheet.get("条目", [])]
        if statuses and all(s == ITEM_CONFIRMED for s in statuses):
            sheet["状态"] = SHEET_CONFIRMED
        elif any(s == ITEM_CONFLICT for s in statuses):
            sheet["状态"] = SHEET_CONFLICT
        elif any(s == ITEM_CONFIRMED for s in statuses):
            sheet["状态"] = SHEET_PARTIAL
        elif any(s == ITEM_RETURNED for s in statuses):
            sheet["状态"] = SHEET_RETURNED
        else:
            sheet["状态"] = SHEET_ISSUED

    # ------------------------------------------------------------------
    # 补审
    # ------------------------------------------------------------------
    def list_followups(self, sheet_no: str) -> list[dict[str, Any]] | None:
        if self._find_sheet(sheet_no) is None:
            return None
        return [f for f in store.rows(FOLLOWUP_TABLE) if f.get("底稿编号") == sheet_no]

    def resolve_followup(
        self, sheet_no: str, followup_id: int, reviewer: str, opinion: str, verdict: str
    ) -> tuple[dict[str, Any] | None, str]:
        reviewer = (reviewer or "").strip()
        opinion = (opinion or "").strip()
        verdict = (verdict or "").strip()
        if not reviewer:
            return None, "缺少补审人"
        if not opinion:
            return None, "补审意见不能为空"
        if verdict not in ALLOWED_VERDICTS:
            return None, f"补审结论须为 {'/'.join(ALLOWED_VERDICTS)} 之一"
        with store.edit_many(SHEET_TABLE, FOLLOWUP_TABLE, VARIANT_TABLE):
            sheet = self._find_sheet(sheet_no)
            if sheet is None:
                return None, f"审校底稿 {sheet_no} 不存在"
            followup = next(
                (f for f in store.rows(FOLLOWUP_TABLE)
                 if f.get("底稿编号") == sheet_no and int(f.get("id", 0)) == followup_id),
                None,
            )
            if followup is None:
                return None, f"补审事项 {followup_id} 不属于底稿 {sheet_no}"
            if followup.get("状态") != "待补审":
                return None, "该补审事项已处理，不可重复提交"
            marker = str(followup.get("异文标识"))
            variant = next(
                (v for v in store.rows(VARIANT_TABLE)
                 if int(v.get("比对记录ID", 0)) == int(sheet.get("比对记录ID", 0))
                 and str(v.get("异文标识")) == marker),
                None,
            )
            if variant is None:
                return None, "对应异文明细已不存在，无法完成补审"
            now = _now()
            followup["状态"] = "已补审"
            followup["补审意见"] = opinion
            followup["补审结论"] = verdict
            followup["补审人"] = reviewer
            followup["补审时间"] = now
            # 补审意见针对更正后的当前内容，基于新指纹，可再次进入确认。
            item = next(
                (it for it in sheet.get("条目", []) if str(it.get("异文标识")) == marker),
                None,
            )
            if item is not None:
                item["回传意见"] = opinion
                item["意见结论"] = verdict
                item["意见基于指纹"] = _variant_fingerprint(variant)
                item["意见针对文段"] = {
                    "底本原文": variant.get("底本原文"),
                    "对照原文": variant.get("对照原文"),
                }
                item["意见状态"] = ITEM_RETURNED
                item["回传时间"] = now
            self._refresh_sheet_status(sheet)
        return followup, "补审意见已提交，可对该条目再次执行确认"

    # ------------------------------------------------------------------
    def _find_sheet(self, sheet_no: str) -> dict[str, Any] | None:
        return next(
            (s for s in store.rows(SHEET_TABLE) if s.get("底稿编号") == sheet_no),
            None,
        )
