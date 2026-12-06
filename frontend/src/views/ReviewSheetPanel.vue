<template>
  <div class="modal-backdrop" data-testid="review-sheet-panel" @click.self="emit('close')">
    <div class="modal sheet-panel">
      <header class="panel-head">
        <div>
          <h3>异文审校底稿 · 比对记录 #{{ diff.id }}</h3>
          <p class="panel-sub">
            {{ diff['古籍编号'] }} ｜ 对照版本：{{ diff['对照版本'] }} ｜ 校勘人：{{ diff['校勘人'] || '—' }}
          </p>
        </div>
        <button class="btn ghost" type="button" @click="emit('close')">关闭</button>
      </header>

      <p v-if="errorMessage" class="error-text" data-testid="panel-error">{{ errorMessage }}</p>
      <p v-if="noticeMessage" class="notice-text" data-testid="panel-notice">{{ noticeMessage }}</p>

      <!-- 异文明细 -->
      <section class="panel-section">
        <header class="section-head">
          <h4>异文明细（{{ variants.length }} 条）</h4>
          <button class="btn" type="button" data-testid="toggle-add-variant" @click="showAddVariant = !showAddVariant">
            {{ showAddVariant ? '收起' : '登记异文' }}
          </button>
        </header>
        <form v-if="showAddVariant" class="inline-form" @submit.prevent="submitAddVariant">
          <input v-model="variantForm.页号" placeholder="页号" required data-testid="variant-page" />
          <input v-model="variantForm.异文标识" placeholder="异文标识（如 a1）" required data-testid="variant-marker" />
          <input v-model="variantForm.底本原文" placeholder="底本原文" required class="grow" />
          <input v-model="variantForm.对照原文" placeholder="对照原文" required class="grow" />
          <button class="btn primary" type="submit">登记</button>
        </form>
        <div class="table-scroll">
          <table class="data-table">
            <thead>
              <tr><th>标识</th><th>页号</th><th>底本原文</th><th>对照原文</th><th>校勘结论</th><th>操作</th></tr>
            </thead>
            <tbody>
              <tr v-for="v in variants" :key="v.id">
                <td>{{ v.异文标识 }}</td>
                <td>{{ v.页号 }}</td>
                <td>{{ v.底本原文 }}</td>
                <td>{{ v.对照原文 }}</td>
                <td>{{ v.校勘结论 || '—' }}</td>
                <td>
                  <button class="link" type="button" @click="openEditVariant(v)">更正</button>
                </td>
              </tr>
              <tr v-if="!variants.length">
                <td colspan="6" class="empty-state">尚未登记异文明细，请先登记</td>
              </tr>
            </tbody>
          </table>
        </div>
        <form v-if="editingVariant" class="inline-form" @submit.prevent="submitEditVariant">
          <span class="form-tag">更正 {{ editingVariant.异文标识 }}</span>
          <input v-model="editVariantForm.底本原文" placeholder="底本原文" class="grow" />
          <input v-model="editVariantForm.对照原文" placeholder="对照原文" class="grow" />
          <input v-model="editVariantForm.校勘结论" placeholder="校勘结论" class="grow" />
          <button class="btn primary" type="submit">保存更正</button>
          <button class="btn ghost" type="button" @click="editingVariant = null">取消</button>
        </form>
      </section>

      <!-- 签发底稿 -->
      <section class="panel-section">
        <header class="section-head">
          <h4>签发审校底稿</h4>
        </header>
        <form class="inline-form" @submit.prevent="submitIssue">
          <input v-model="issueForm.校勘员" placeholder="校勘员" required data-testid="issue-collator" />
          <input v-model="issueForm.释读人" placeholder="释读人（可后补）" data-testid="issue-reader" />
          <button class="btn primary" type="submit" data-testid="issue-sheet">签发审校底稿</button>
        </form>
      </section>

      <!-- 底稿列表 -->
      <section class="panel-section">
        <header class="section-head">
          <h4>已签发底稿（{{ sheets.length }} 份）</h4>
        </header>
        <p v-if="!sheets.length" class="empty-state">尚未签发底稿</p>
        <article v-for="s in sheets" :key="s.底稿编号" class="sheet-card" :data-testid="`sheet-${s.底稿编号}`">
          <header class="sheet-head">
            <strong>{{ s.底稿编号 }}</strong>
            <span class="badge" :data-status="s.状态">{{ s.状态 }}</span>
            <span class="sheet-meta">条目 {{ s.条目数 }} ｜ 校勘员 {{ s.校勘员 }} ｜ 释读人 {{ s.释读人 || '—' }} ｜ {{ s.导出时间 }}</span>
            <span class="sheet-ops">
              <button class="link" type="button" @click="toggleSheet(s.底稿编号)">
                {{ activeSheetNo === s.底稿编号 ? '收起' : '展开' }}
              </button>
              <button class="link" type="button" @click="downloadSheet(s.底稿编号)">下载回填单</button>
            </span>
          </header>

          <div v-if="activeSheetNo === s.底稿编号 && sheetDetail" class="sheet-body">
            <!-- 条目 -->
            <table class="data-table">
              <thead>
                <tr><th>标识</th><th>页号</th><th>底稿快照（底本/对照）</th><th>当前内容</th><th>回传意见</th><th>状态</th><th>可确认性</th></tr>
              </thead>
              <tbody>
                <tr v-for="item in sheetDetail.条目" :key="item.异文标识" :class="{ changed: item.内容已更正 }">
                  <td>{{ item.异文标识 }}</td>
                  <td>{{ item.页号 }}</td>
                  <td>
                    <div>{{ item.底本原文 }}</div>
                    <div class="muted">{{ item.对照原文 }}</div>
                  </td>
                  <td>
                    <template v-if="item.内容已更正">
                      <div>{{ item.当前底本原文 }}</div>
                      <div class="muted">{{ item.当前对照原文 }}</div>
                    </template>
                    <span v-else class="muted">与快照一致</span>
                  </td>
                  <td>
                    <template v-if="item.回传意见">
                      {{ item.回传意见 }}<span class="muted">（{{ item.意见结论 }}）</span>
                    </template>
                    <span v-else class="muted">—</span>
                  </td>
                  <td>{{ item.意见状态 }}</td>
                  <td class="verdict-cell">{{ item.可确认性 }}</td>
                </tr>
              </tbody>
            </table>

            <!-- 回传 -->
            <div class="op-block">
              <h5>上传回传</h5>
              <div class="inline-form">
                <input v-model="returnForm.释读人" placeholder="释读人" data-testid="return-reader" />
                <label class="btn">
                  选择已填回填单
                  <input type="file" accept=".csv" hidden @change="onReturnFile" />
                </label>
                <button class="btn ghost" type="button" @click="showReturnForm = !showReturnForm">
                  {{ showReturnForm ? '收起在线填写' : '在线填写' }}
                </button>
              </div>
              <form v-if="showReturnForm" class="return-form" @submit.prevent="submitOnlineReturn">
                <div v-for="item in returnableItems" :key="item.异文标识" class="return-row">
                  <span class="form-tag">{{ item.异文标识 }}</span>
                  <input v-model="returnOpinions[item.异文标识].意见" placeholder="审校意见" class="grow" />
                  <select v-model="returnOpinions[item.异文标识].结论">
                    <option value="">结论</option>
                    <option v-for="opt in verdictOptions" :key="opt" :value="opt">{{ opt }}</option>
                  </select>
                </div>
                <div class="inline-form">
                  <button class="btn primary" type="submit" data-testid="submit-return">提交回传</button>
                  <button v-if="lastReturnFailed" class="btn" type="button" data-testid="retry-return" @click="submitOnlineReturn">
                    按原申请重试
                  </button>
                  <span class="muted">申请号：{{ returnRequestId }}</span>
                </div>
              </form>
            </div>

            <!-- 确认 -->
            <div class="op-block">
              <h5>确认回传意见</h5>
              <div class="inline-form">
                <input v-model="confirmForm.确认人" placeholder="确认人" data-testid="confirmer" />
                <button class="btn primary" type="button" data-testid="confirm-sheet" @click="submitConfirm()">
                  确认有效意见
                </button>
                <button class="btn" type="button" @click="submitConfirm(validReturnedMarkers)">
                  仅确认当前有效项
                </button>
              </div>
              <ul v-if="confirmResults.length" class="result-list">
                <li v-for="r in confirmResults" :key="r.异文标识">
                  {{ r.异文标识 }}：{{ r.结果 }} — {{ r.说明 }}
                </li>
              </ul>
            </div>

            <!-- 回传记录 -->
            <div class="op-block">
              <h5>回传记录（{{ returns.length }}）</h5>
              <p v-if="!returns.length" class="empty-state">暂无回传</p>
              <div v-for="r in returns" :key="r.id" class="return-record">
                <div class="muted">申请号 {{ r.request_id }} ｜ {{ r.释读人 }} ｜ {{ r.回传时间 }}</div>
                <ul class="result-list">
                  <li v-for="o in r.意见" :key="o.异文标识">
                    {{ o.异文标识 }}：{{ o.意见 }}（{{ o.结论 }}）
                  </li>
                </ul>
              </div>
            </div>

            <!-- 补审事项 -->
            <div class="op-block">
              <h5>补审事项（{{ followups.length }}）</h5>
              <p v-if="!followups.length" class="empty-state">暂无补审事项</p>
              <div v-for="f in followups" :key="f.id" class="followup-card">
                <div>
                  <span class="badge" :data-status="f.状态">{{ f.状态 }}</span>
                  <strong>{{ f.异文标识 }}</strong>（第 {{ f.页号 }} 页）— {{ f.原因 }}
                </div>
                <dl class="followup-diff">
                  <dt>原意见</dt><dd>{{ f.原意见 }}（{{ f.原结论 }}）</dd>
                  <dt>原文段</dt><dd>{{ f.原底本原文 }} ／ {{ f.原对照原文 }}</dd>
                  <dt>当前文段</dt><dd>{{ f.当前底本原文 }} ／ {{ f.当前对照原文 }}</dd>
                  <template v-if="f.状态 === '已补审'">
                    <dt>补审</dt><dd>{{ f.补审意见 }} ｜ {{ f.补审人 }} ｜ {{ f.补审时间 }}</dd>
                  </template>
                </dl>
                <form v-if="f.状态 === '待补审'" class="inline-form" @submit.prevent="submitResolve(f)">
                  <input v-model="resolveForms[f.id].审校人" placeholder="补审人" required />
                  <input v-model="resolveForms[f.id].意见" placeholder="补审意见" required class="grow" />
                  <select v-model="resolveForms[f.id].结论" required>
                    <option value="">结论</option>
                    <option v-for="opt in verdictOptions" :key="opt" :value="opt">{{ opt }}</option>
                  </select>
                  <button class="btn primary" type="submit">提交补审</button>
                </form>
              </div>
            </div>
          </div>
        </article>
      </section>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'

import {
  addVariant,
  confirmSheet,
  downloadSheet,
  getSheet,
  issueSheet,
  listFollowups,
  listReturns,
  listSheets,
  listVariants,
  resolveFollowup,
  submitReturn,
  updateVariant,
  type FollowupRow,
  type ReturnRecord,
  type ReviewSheet,
  type SheetItem,
  type SheetSummary,
  type VariantRow,
} from '@/api/review-sheet'
import type { EntryRow } from '@/data/types'

const props = defineProps<{ diff: EntryRow }>()
const emit = defineEmits<{ close: [] }>()

const diffId = Number(props.diff.id)
const verdictOptions = ['采纳', '存疑', '否决']

const variants = ref<VariantRow[]>([])
const sheets = ref<SheetSummary[]>([])
const activeSheetNo = ref('')
const sheetDetail = ref<ReviewSheet | null>(null)
const returns = ref<ReturnRecord[]>([])
const followups = ref<FollowupRow[]>([])
const confirmResults = ref<{ 异文标识: string; 结果: string; 说明: string }[]>([])

const errorMessage = ref('')
const noticeMessage = ref('')

const showAddVariant = ref(false)
const variantForm = reactive({ 页号: '', 异文标识: '', 底本原文: '', 对照原文: '' })
const editingVariant = ref<VariantRow | null>(null)
const editVariantForm = reactive({ 底本原文: '', 对照原文: '', 校勘结论: '' })
const issueForm = reactive({ 校勘员: String(props.diff['校勘人'] || ''), 释读人: '' })
const returnForm = reactive({ 释读人: '' })
const confirmForm = reactive({ 确认人: '' })
const showReturnForm = ref(false)
const returnOpinions = ref<Record<string, { 意见: string; 结论: string }>>({})
const returnRequestId = ref(newRequestId())
const lastReturnFailed = ref(false)
const resolveForms = ref<Record<number, { 审校人: string; 意见: string; 结论: string }>>({})

const returnableItems = computed<SheetItem[]>(() =>
  (sheetDetail.value?.条目 ?? []).filter((item) =>
    item.意见状态 === '待回传' || item.意见状态 === '已回传'),
)

const validReturnedMarkers = computed(() =>
  (sheetDetail.value?.条目 ?? [])
    .filter((item) => item.意见状态 === '已回传' && (item.可确认性 ?? '').startsWith('可确认'))
    .map((item) => item.异文标识),
)

function newRequestId(): string {
  return `req-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`
}

function textHash(text: string): string {
  let hash = 0
  for (let i = 0; i < text.length; i++) {
    hash = (hash * 31 + text.charCodeAt(i)) >>> 0
  }
  return hash.toString(36)
}

function fail(error: unknown, fallback: string) {
  errorMessage.value = error instanceof Error ? error.message : fallback
  noticeMessage.value = ''
}

function ok(message: string) {
  noticeMessage.value = message
  errorMessage.value = ''
}

async function reloadVariants() {
  variants.value = (await listVariants(diffId)).items
}

async function reloadSheets() {
  sheets.value = (await listSheets(diffId)).items
}

async function reloadSheetDetail() {
  if (!activeSheetNo.value) return
  sheetDetail.value = await getSheet(activeSheetNo.value)
  returns.value = (await listReturns(activeSheetNo.value)).items
  followups.value = (await listFollowups(activeSheetNo.value)).items
  for (const f of followups.value) {
    if (!resolveForms.value[f.id]) {
      resolveForms.value[f.id] = { 审校人: '', 意见: '', 结论: '' }
    }
  }
  for (const item of returnableItems.value) {
    if (!returnOpinions.value[item.异文标识]) {
      returnOpinions.value[item.异文标识] = { 意见: '', 结论: '' }
    }
  }
  await reloadSheets()
}

async function toggleSheet(sheetNo: string) {
  if (activeSheetNo.value === sheetNo) {
    activeSheetNo.value = ''
    sheetDetail.value = null
    return
  }
  activeSheetNo.value = sheetNo
  confirmResults.value = []
  try {
    await reloadSheetDetail()
  } catch (error) {
    fail(error, '底稿详情读取失败')
  }
}

async function submitAddVariant() {
  try {
    const result = await addVariant(diffId, { ...variantForm })
    if (!result.ok) throw new Error(result.message)
    ok(result.message)
    Object.assign(variantForm, { 页号: '', 异文标识: '', 底本原文: '', 对照原文: '' })
    showAddVariant.value = false
    await reloadVariants()
  } catch (error) {
    fail(error, '异文登记失败')
  }
}

function openEditVariant(v: VariantRow) {
  editingVariant.value = v
  Object.assign(editVariantForm, {
    底本原文: v.底本原文, 对照原文: v.对照原文, 校勘结论: v.校勘结论 || '',
  })
}

async function submitEditVariant() {
  if (!editingVariant.value) return
  try {
    const result = await updateVariant(diffId, editingVariant.value.id, { ...editVariantForm })
    if (!result.ok) throw new Error(result.message)
    ok(`${result.message}（已签发底稿的快照不受影响）`)
    editingVariant.value = null
    await reloadVariants()
    await reloadSheetDetail()
  } catch (error) {
    fail(error, '异文更正失败')
  }
}

async function submitIssue() {
  try {
    const result = await issueSheet(diffId, issueForm.校勘员, issueForm.释读人)
    if (!result.ok) throw new Error(result.message)
    ok(result.message)
    await reloadSheets()
  } catch (error) {
    fail(error, '底稿签发失败')
  }
}

function collectOnlineOpinions(): Record<string, string>[] {
  const opinions: Record<string, string>[] = []
  for (const item of returnableItems.value) {
    const draft = returnOpinions.value[item.异文标识]
    if (!draft || (!draft.意见.trim() && !draft.结论)) continue
    opinions.push({
      异文标识: item.异文标识,
      意见: draft.意见.trim(),
      结论: draft.结论,
      基于指纹: item.内容指纹,
    })
  }
  return opinions
}

async function submitOnlineReturn() {
  const opinions = collectOnlineOpinions()
  if (!opinions.length) {
    fail(new Error('请至少填写一条审校意见'), '回传意见为空')
    return
  }
  try {
    const result = await submitReturn(activeSheetNo.value, {
      request_id: returnRequestId.value,
      释读人: returnForm.释读人 || String(sheetDetail.value?.释读人 || ''),
      意见: opinions,
    })
    if (!result.ok) throw new Error(result.message)
    ok(result.message)
    lastReturnFailed.value = false
    returnRequestId.value = newRequestId()
    returnOpinions.value = {}
    await reloadSheetDetail()
  } catch (error) {
    // 提交中断/失败：保留原申请号，可点“按原申请重试”。
    lastReturnFailed.value = true
    fail(error, '回传提交失败')
  }
}

/** 简易 CSV 解析：支持引号包裹与转义。 */
function parseCsv(text: string): string[][] {
  const rows: string[][] = []
  let field = ''
  let row: string[] = []
  let quoted = false
  const pushField = () => { row.push(field); field = '' }
  const pushRow = () => { pushField(); rows.push(row); row = [] }
  for (let i = 0; i < text.length; i++) {
    const ch = text[i]
    if (quoted) {
      if (ch === '"') {
        if (text[i + 1] === '"') { field += '"'; i++ } else { quoted = false }
      } else field += ch
    } else if (ch === '"') quoted = true
    else if (ch === ',') pushField()
    else if (ch === '\n') pushRow()
    else if (ch !== '\r') field += ch
  }
  if (field || row.length) pushRow()
  return rows
}

async function onReturnFile(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  try {
    const text = (await file.text()).replace(/^﻿/, '')
    const rows = parseCsv(text).filter((r) => r.some((c) => c.trim()))
    const header = rows[0] ?? []
    const col = (name: string) => header.indexOf(name)
    if (col('异文标识') < 0 || col('审校意见') < 0) {
      throw new Error('文件缺少「异文标识」或「审校意见」列，请使用下载的回填单填写')
    }
    if ((rows[1]?.[col('底稿编号')] ?? activeSheetNo.value) !== activeSheetNo.value) {
      throw new Error('回填单底稿编号与当前底稿不符')
    }
    const opinions = rows.slice(1)
      .filter((r) => (r[col('审校意见')] ?? '').trim())
      .map((r) => ({
        异文标识: (r[col('异文标识')] ?? '').trim(),
        意见: (r[col('审校意见')] ?? '').trim(),
        结论: (r[col('审校结论')] ?? '').trim(),
        基于指纹: (r[col('内容指纹')] ?? '').trim(),
      }))
    if (!opinions.length) throw new Error('回填单中未填写任何审校意见')
    // 同一文件重复上传按同一申请处理（幂等）。
    const requestId = `file-${textHash(file.name + text)}`
    const result = await submitReturn(activeSheetNo.value, {
      request_id: requestId,
      释读人: returnForm.释读人 || String(sheetDetail.value?.释读人 || ''),
      意见: opinions,
    })
    if (!result.ok) throw new Error(result.message)
    ok(result.message)
    await reloadSheetDetail()
  } catch (error) {
    fail(error, '回传文件处理失败')
  }
}

async function submitConfirm(only?: string[]) {
  try {
    const result = await confirmSheet(activeSheetNo.value, confirmForm.确认人, only)
    if (!result.ok) throw new Error(result.message)
    confirmResults.value = result.entry?.处理结果 ?? []
    ok(result.message)
    await reloadSheetDetail()
  } catch (error) {
    fail(error, '确认失败')
  }
}

async function submitResolve(f: FollowupRow) {
  try {
    const form = resolveForms.value[f.id]
    const result = await resolveFollowup(activeSheetNo.value, f.id, { ...form })
    if (!result.ok) throw new Error(result.message)
    ok(result.message)
    await reloadSheetDetail()
  } catch (error) {
    fail(error, '补审提交失败')
  }
}

onMounted(async () => {
  try {
    await Promise.all([reloadVariants(), reloadSheets()])
  } catch (error) {
    fail(error, '面板数据读取失败')
  }
})
</script>
