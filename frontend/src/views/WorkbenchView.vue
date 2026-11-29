<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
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

    <table class="data-table">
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
              v-if="meta.key === 'water_quality'"
              class="link"
              type="button"
              :data-testid="`errata-${row.id}`"
              @click="openErrata(row)"
            >
              勘误
            </button>
            <RouterLink
              v-if="meta.key === 'nutrient_monitor'"
              class="link"
              :data-testid="`review-${row.id}`"
              :to="{ path: '/nutrient-workbench', query: { nutrient: String(row.id) } }"
            >
              复核重判
            </RouterLink>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 2" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" required />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <div v-if="showErrata" class="modal-backdrop" data-testid="errata-modal">
      <form class="modal" @submit.prevent="submitErrata">
        <h3>登记{{ meta.entity }}勘误</h3>
        <p class="page-desc">
          旧读数会保留为原始版本；修正保存为勘误重判单，只关联同站同次水样。
        </p>
        <label class="create-field">
          <span>更正人</span>
          <input v-model="errataCorrector" data-testid="errata-corrector" required />
        </label>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="errataValues[field]" :data-testid="`errata-field-${field}`" />
        </label>
        <p v-if="errataMessage" class="error-text" data-testid="errata-message">{{ errataMessage }}</p>
        <div class="page-actions">
          <button class="btn" type="button" @click="showErrata = false">取消</button>
          <button class="btn primary" data-testid="submit-errata" type="submit" :disabled="creatingErrata">
            {{ creatingErrata ? '提交中…' : '保存勘误' }}
          </button>
        </div>
      </form>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  createEntry,
  downloadEntries,
  listEntries,
  moduleMeta,
  runAction as applyAction,
  submitWaterCorrection,
} from '@/api/backend-service'
import type { EntryRow } from '@/data/types'
import { useRouter } from 'vue-router'

const props = defineProps<{ moduleKey: string }>()
const meta = moduleMeta(props.moduleKey)
const router = useRouter()
const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const filters = ref<Record<string, string>>({})
const filterFields = meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})
const showErrata = ref(false)
const creatingErrata = ref(false)
const errataCorrector = ref('')
const errataMessage = ref('')
const errataValues = ref<Record<string, string>>({})
const errataTargetId = ref<number | null>(null)
const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
  {
    label: meta.metrics[2],
    value: rows.value.filter((row) => row.status === meta.statuses[meta.statuses.length - 1]).length,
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

function openErrata(row: EntryRow) {
  errataTargetId.value = Number(row.id)
  errataCorrector.value = ''
  errataMessage.value = ''
  errataValues.value = Object.fromEntries(
    meta.fields.map((field) => [field, String(row[field] ?? '')]),
  )
  showErrata.value = true
}

async function submitErrata() {
  if (errataTargetId.value === null) return
  creatingErrata.value = true
  errataMessage.value = ''
  try {
    const result = await submitWaterCorrection(
      errataTargetId.value,
      errataValues.value,
      errataCorrector.value,
    )
    if (!result.ok) throw new Error(result.message ?? '勘误登记失败')
    errataMessage.value = result.message
    showErrata.value = false
    await reload()
    router.push({ path: '/errata-workbench', query: { station: errataValues.value['监测站点'] ?? '' } })
  } catch (error) {
    errataMessage.value = error instanceof Error ? error.message : '勘误登记失败'
  } finally {
    creatingErrata.value = false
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

async function reload() {
  errorMessage.value = ''
  try {
    const payload = await listEntries(meta.key, filters.value)
    rows.value = payload.items
    total.value = payload.total
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

onMounted(reload)
</script>
