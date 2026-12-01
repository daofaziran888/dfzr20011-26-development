<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <span v-if="!onlineStatus" class="offline-badge" data-testid="offline-indicator">离线模式</span>
        <button v-if="!onlineStatus && hasOfflineQueue" class="btn" data-testid="sync-now" type="button" @click="triggerSync">
          同步离线数据({{ offlineQueueCount }})
        </button>
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td>{{ row.status }}</td>
          <td class="row-actions">
            <button
              v-for="action in meta.actions"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="runAction(action, row)"
            >
              {{ action }}
            </button>
            <button
              v-if="meta.feedback"
              class="link"
              type="button"
              :data-testid="`feedback-${row.id}`"
              @click="openFeedback(row)"
            >
              {{ meta.feedback.label }}
            </button>
            <button
              v-if="meta.reference"
              class="link"
              type="button"
              :data-testid="`reference-${row.id}`"
              @click="openReference(row)"
            >
              参照确认
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 2" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table></div>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" :required="meta.fields.slice(0, 3).includes(field)" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <div v-if="showFeedback && meta.feedback && feedbackMeta" class="modal-backdrop" data-testid="feedback-modal">
      <form class="modal" @submit.prevent="submitFeedback">
        <h3>{{ meta.feedback.label }}·登记{{ feedbackMeta.entity }}</h3>
        <p class="modal-desc">调查点未取得参照时登记复核单，按暂无底图、定位失败、现场无原桩分别处理。</p>
        <label v-for="field in feedbackMeta.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input
            v-model="feedbackValues[field]"
            :data-testid="`feedback-${field}`"
            :required="feedbackMeta.fields.slice(0, 3).includes(field)"
            :placeholder="field === '无参照原因' ? '暂无底图 / 定位失败 / 现场无原桩' : ''"
          />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showFeedback = false">取消</button>
          <button class="btn primary" data-testid="submit-feedback" type="submit" :disabled="submittingFeedback">
            {{ submittingFeedback ? '提交中…' : '确认提交' }}
          </button>
        </div>
      </form>
    </div>

    <div v-if="showReference" class="modal-backdrop" data-testid="reference-modal">
      <div class="modal">
        <h3>调查参照确认·{{ referenceDetail?.调查点名称 || '复核单' }}</h3>
        <template v-if="referenceDetail">
          <p class="modal-desc">
            调查范围：{{ referenceDetail.调查范围 }}　无参照原因：{{ referenceDetail.无参照原因 }}　当前状态：{{ referenceDetail.status }}
          </p>
          <h4 class="modal-subhead">候选参照</h4>
          <ul class="candidate-list">
            <li v-for="cand in referenceDetail.candidates" :key="cand.type" class="candidate-item">
              <strong>{{ cand.type }}</strong>
              <span v-if="cand.界桩编号">（{{ cand.界桩编号 }}）</span>
              ：{{ cand.位置 || '—' }}　签认：{{ cand.签认 || '无' }}
              <em :class="cand.可用 ? 'candidate-ok' : 'candidate-block'">{{ cand.可用 ? '具备现场签认' : '缺少现场签认' }}</em>
              <span v-if="cand.说明">（{{ cand.说明 }}）</span>
            </li>
            <li v-if="!referenceDetail.candidates.length" class="candidate-item">暂无候选参照</li>
          </ul>
          <p>本轮参照：{{ referenceDetail.本轮参照 || '尚未确定' }}　下轮补查：{{ referenceDetail.下轮补查 || '无' }}　同址核验：{{ referenceDetail.同址核验 }}</p>
          <h4 class="modal-subhead">采集信息（带回的手工记录）</h4>
          <p>证据：{{ referenceDetail.采集证据 || '—' }}　地点：{{ referenceDetail.手工位置 || '—' }}　人员：{{ referenceDetail.采集人员 || '—' }}　到场签认：{{ referenceDetail.到场签认 || '—' }}</p>
          <div class="page-actions">
            <button
              v-for="act in referenceDetail.available_actions"
              :key="act"
              class="btn"
              type="button"
              :data-testid="`reference-action-${act}`"
              @click="runReferenceAction(act)"
            >
              {{ act }}
            </button>
            <button class="btn ghost" type="button" data-testid="reference-close" @click="showReference = false">关闭</button>
          </div>
        </template>
        <p v-if="referenceError" class="error-text">{{ referenceError }}</p>
      </div>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'

import {
  createEntry,
  createLinkedReview,
  downloadEntries,
  getReviewReference,
  listEntries,
  moduleMeta,
  runAction as applyAction,
} from '@/api/backend-service'
import type { EntryRow, ReviewReference } from '@/data/types'
import { enqueueOffline, isOnline, getOfflineQueue, syncOfflineQueue } from '@/utils/offline-queue'

const props = defineProps<{ moduleKey: string }>()
const meta = moduleMeta(props.moduleKey)
const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const filters = ref<Record<string, string>>({})
const filterFields = meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})
const onlineStatus = ref(isOnline())
const offlineQueueCount = ref(0)
const hasOfflineQueue = computed(() => offlineQueueCount.value > 0)
const feedbackMeta = meta.feedback ? moduleMeta(meta.feedback.targetModule) : null
const showFeedback = ref(false)
const submittingFeedback = ref(false)
const feedbackValues = ref<Record<string, string>>({})
const feedbackRowId = ref<number | null>(null)
const showReference = ref(false)
const referenceDetail = ref<ReviewReference | null>(null)
const referenceRowId = ref<number | null>(null)
const referenceError = ref('')
const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
  {
    label: meta.metrics[2],
    value: rows.value.filter((row) => row.status === (meta.statuses.includes('已确认') ? '已确认' : meta.statuses[meta.statuses.length - 1])).length,
  },
])
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)

function resetFilters() {
  filters.value = {}
  void reload()
}

async function exportRows() {
  errorMessage.value = ''
  try {
    await downloadEntries(meta.key, filters.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  }
}

function openCreate() {
  createValues.value = Object.fromEntries(meta.fields.map((field) => [field, '']))
  errorMessage.value = ''
  showCreate.value = true
}

async function submitCreate() {
  creating.value = true
  errorMessage.value = ''
  try {
    // 离线模式：暂存到本地队列
    if (!onlineStatus.value) {
      enqueueOffline({
        module: meta.key,
        values: { ...createValues.value },
      })
      showCreate.value = false
      offlineQueueCount.value = getOfflineQueue().length
      errorMessage.value = '已暂存至离线队列，恢复网络后自动同步'
      creating.value = false
      return
    }
    const result = await createEntry(meta.key, createValues.value)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

async function runAction(action: string, row: EntryRow) {
  errorMessage.value = ''
  try {
    const result = await applyAction(meta.key, Number(row.id), action)
    if (!result.ok) throw new Error(result.message)
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  }
}

function openFeedback(row: EntryRow) {
  if (!meta.feedback || !feedbackMeta) return
  const values: Record<string, string> = Object.fromEntries(feedbackMeta.fields.map((field) => [field, '']))
  for (const [target, source] of Object.entries(meta.feedback.prefill)) {
    values[target] = String(row[source] ?? '')
  }
  feedbackValues.value = values
  feedbackRowId.value = Number(row.id)
  errorMessage.value = ''
  showFeedback.value = true
}

async function submitFeedback() {
  if (!meta.feedback || feedbackRowId.value == null) return
  submittingFeedback.value = true
  errorMessage.value = ''
  try {
    // 离线模式：复核单暂存本地队列，恢复网络后随批量回传
    if (!onlineStatus.value) {
      enqueueOffline({
        module: meta.feedback.targetModule,
        values: { ...feedbackValues.value },
      })
      showFeedback.value = false
      offlineQueueCount.value = getOfflineQueue().length
      errorMessage.value = '已暂存至离线队列，恢复网络后自动同步'
      return
    }
    const result = await createLinkedReview(meta.feedback.endpoint, feedbackRowId.value, feedbackValues.value)
    if (!result.ok) throw new Error(result.message)
    showFeedback.value = false
    errorMessage.value = result.message
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '无参照反馈提交失败'
  } finally {
    submittingFeedback.value = false
  }
}

async function openReference(row: EntryRow) {
  referenceRowId.value = Number(row.id)
  referenceDetail.value = null
  referenceError.value = ''
  showReference.value = true
  await loadReference()
}

async function loadReference() {
  if (referenceRowId.value == null) return
  try {
    referenceDetail.value = await getReviewReference(referenceRowId.value)
  } catch (error) {
    referenceError.value = error instanceof Error ? error.message : '参照确认信息读取失败'
  }
}

async function runReferenceAction(action: string) {
  if (referenceRowId.value == null) return
  referenceError.value = ''
  try {
    const result = await applyAction(meta.key, referenceRowId.value, action)
    if (!result.ok) throw new Error(result.message)
    await loadReference()
    await reload()
  } catch (error) {
    referenceError.value = error instanceof Error ? error.message : '操作失败'
  }
}

let requestNumber = 0
async function reload() {
  const current = ++requestNumber
  errorMessage.value = ''
  try {
    const payload = await listEntries(meta.key, filters.value)
    if (current !== requestNumber) return
    rows.value = payload.items
    total.value = payload.total
  } catch (error) {
    if (current === requestNumber) errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

async function triggerSync() {
  errorMessage.value = ''
  try {
    const result = await syncOfflineQueue()
    offlineQueueCount.value = getOfflineQueue().length
    if (result.synced > 0) {
      await reload()
    }
    if (result.failed > 0) {
      errorMessage.value = `同步完成：成功${result.synced}条，失败${result.failed}条`
    }
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '同步失败'
  }
}

let checkInterval: ReturnType<typeof setInterval> | null = null

onMounted(() => {
  reload()
  offlineQueueCount.value = getOfflineQueue().length
  // 定期检查在线状态和队列
  checkInterval = setInterval(() => {
    onlineStatus.value = isOnline()
    offlineQueueCount.value = getOfflineQueue().length
  }, 3000)
})

onUnmounted(() => {
  if (checkInterval) {
    clearInterval(checkInterval)
    checkInterval = null
  }
})
</script>
