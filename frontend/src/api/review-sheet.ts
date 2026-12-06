/** 异文审校底稿接口封装：签发、下载、回传、确认与补审。 */
import { request } from './client'

export type SheetItem = {
  条目号: number
  异文标识: string
  页号: string
  底本原文: string
  对照原文: string
  内容指纹: string
  回传意见: string | null
  意见结论: string | null
  意见状态: string
  当前底本原文?: string | null
  当前对照原文?: string | null
  内容已更正?: boolean
  可确认性?: string
}

export type ReviewSheet = {
  底稿编号: string
  比对记录ID: number
  古籍编号: string
  对照版本: string
  校勘员: string
  释读人: string
  状态: string
  导出时间: string
  条目: SheetItem[]
}

/** 底稿列表返回的摘要行。 */
export type SheetSummary = Omit<ReviewSheet, '条目'> & { 条目数: number }

export type VariantRow = {
  id: number
  比对记录ID: number
  古籍编号: string
  对照版本: string
  页号: string
  异文标识: string
  底本原文: string
  对照原文: string
  校勘结论: string
  更新时间: string
  内容指纹: string
}

export type ReturnRecord = {
  id: number
  request_id: string
  底稿编号: string
  释读人: string
  回传时间: string
  意见: { 异文标识: string; 意见: string; 结论: string; 基于指纹: string }[]
}

export type FollowupRow = {
  id: number
  底稿编号: string
  异文标识: string
  页号: string
  原因: string
  原意见: string
  原结论: string
  原底本原文: string
  原对照原文: string
  当前底本原文: string
  当前对照原文: string
  状态: string
  创建时间: string
  补审意见: string | null
  补审人: string | null
  补审时间: string | null
}

export type ApiReply = { ok: boolean; message: string; entry?: any; created?: boolean }

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await request(path, init)
  if (!response.ok) {
    let detail = `接口返回 ${response.status}`
    try {
      const body = await response.json()
      if (body?.detail) detail = String(body.detail)
    } catch { /* 保留默认提示 */ }
    throw new Error(detail)
  }
  return (await response.json()) as T
}

export function listVariants(diffId: number): Promise<{ items: VariantRow[]; total: number }> {
  return call(`/api/version_diff/${diffId}/variants`)
}

export function addVariant(diffId: number, values: Record<string, string>): Promise<ApiReply> {
  return call(`/api/version_diff/${diffId}/variants`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
}

export function updateVariant(
  diffId: number, variantId: number, values: Record<string, string>,
): Promise<ApiReply> {
  return call(`/api/version_diff/${diffId}/variants/${variantId}`, {
    method: 'PUT',
    body: JSON.stringify({ values }),
  })
}

export function issueSheet(diffId: number, 校勘员: string, 释读人: string): Promise<ApiReply> {
  return call(`/api/version_diff/${diffId}/review_sheets`, {
    method: 'POST',
    body: JSON.stringify({ 校勘员, 释读人 }),
  })
}

export function listSheets(diffId: number): Promise<{ items: SheetSummary[]; total: number }> {
  return call(`/api/version_diff/${diffId}/review_sheets`)
}

export function getSheet(sheetNo: string): Promise<ReviewSheet> {
  return call(`/api/review_sheets/${sheetNo}`)
}

export async function downloadSheet(sheetNo: string): Promise<void> {
  const response = await request(`/api/review_sheets/${sheetNo}/download`)
  if (!response.ok) throw new Error('回填单下载失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${sheetNo}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export function submitReturn(
  sheetNo: string,
  payload: { request_id: string; 释读人: string; 意见: Record<string, string>[] },
): Promise<ApiReply> {
  return call(`/api/review_sheets/${sheetNo}/returns`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function listReturns(sheetNo: string): Promise<{ items: ReturnRecord[]; total: number }> {
  return call(`/api/review_sheets/${sheetNo}/returns`)
}

export function confirmSheet(
  sheetNo: string, 确认人: string, 仅确认?: string[],
): Promise<ApiReply> {
  return call(`/api/review_sheets/${sheetNo}/confirm`, {
    method: 'POST',
    body: JSON.stringify({ 确认人, 仅确认: 仅确认 ?? null }),
  })
}

export function listFollowups(sheetNo: string): Promise<{ items: FollowupRow[]; total: number }> {
  return call(`/api/review_sheets/${sheetNo}/followups`)
}

export function resolveFollowup(
  sheetNo: string, followupId: number,
  payload: { 审校人: string; 意见: string; 结论: string },
): Promise<ApiReply> {
  return call(`/api/review_sheets/${sheetNo}/followups/${followupId}/resolve`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}
