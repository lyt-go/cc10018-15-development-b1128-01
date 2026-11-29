<template>
  <section class="page errata-workbench" data-module="errata_workbench">
    <header class="page-head">
      <div>
        <h2>勘误工作台</h2>
        <p class="page-desc">
          水质勘误保存为勘误重判单；重判只关联同站同次水样，另一站同名日期的样本会被过滤。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn" data-testid="errata-refresh" type="button" @click="reload">刷新重判单</button>
      </div>
    </header>

    <div class="filter-bar">
      <label class="filter-item">
        <span>操作站号</span>
        <input v-model="actorStation" data-testid="errata-actor-station" placeholder="例如：黄海主站" />
      </label>
      <button class="btn primary" data-testid="errata-query" type="button" @click="reload">按站读取</button>
    </div>

    <div v-if="errorMessage" class="error-banner" data-testid="errata-error">{{ errorMessage }}</div>
    <div v-if="notice" class="notice-banner" data-testid="errata-notice">{{ notice }}</div>

    <div class="errata-grid">
      <table class="data-table">
        <thead>
          <tr>
            <th>重判单号</th><th>状态</th><th>归属站号</th><th>原站号</th>
            <th>采样日期</th><th>更正人</th><th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="ticket in tickets" :key="ticket.id" :data-testid="`errata-ticket-${ticket.id}`">
            <td>{{ ticket.ticket_no }}</td>
            <td>{{ ticket.status }}</td>
            <td>{{ ticket.station }}</td>
            <td>{{ ticket.original_station }}</td>
            <td>{{ ticket.sample_date }}</td>
            <td>{{ ticket.corrector }}</td>
            <td class="row-actions">
              <button class="link" type="button" :data-testid="`errata-open-${ticket.id}`" @click="openTicket(ticket.id)">
                打开重判
              </button>
            </td>
          </tr>
          <tr v-if="!tickets.length">
            <td colspan="7" class="empty-state">暂无勘误重判单</td>
          </tr>
        </tbody>
      </table>

      <aside v-if="detail" class="errata-detail" data-testid="errata-detail">
        <h3>{{ detail.ticket_no }}</h3>
        <p class="status-line" data-testid="errata-detail-status">
          状态：{{ detail.status }} ｜ 归属：{{ detail.owner_station }}
          ｜ 原站：{{ detail.original_station }}
        </p>
        <p v-if="detail.ticket?.cross_station" class="warn-line" data-testid="errata-cross-station">
          跨站更正：原{{ detail.original_station }}样本已更正到{{ detail.owner_station }}。
        </p>

        <div class="sample-pair">
          <article class="sample-card">
            <h4>上次受理依据</h4>
            <template v-if="detail.last_accepted_sample">
              <p>{{ detail.last_accepted_sample.station }} / {{ detail.last_accepted_sample.sample_date }}</p>
              <p class="muted">版本 {{ detail.last_accepted_sample.version_no }} · 水样 #{{ detail.last_accepted_sample.water_id }}</p>
              <p class="muted">{{ describeValues(detail.last_accepted_sample.values) }}</p>
            </template>
            <p v-else class="muted">该水样尚未有受理记录</p>
          </article>
          <article class="sample-card" data-testid="errata-current-sample">
            <h4>本次重判样本</h4>
            <template v-if="detail.current_rejudication_sample">
              <p>{{ detail.current_rejudication_sample.station }} / {{ detail.current_rejudication_sample.sample_date }}</p>
              <p class="muted">版本 {{ detail.current_rejudication_sample.version_no }} · 更正人 {{ detail.current_rejudication_sample.corrector }}</p>
              <p class="muted">{{ describeValues(detail.current_rejudication_sample.values) }}</p>
            </template>
            <p v-else class="muted">没有可用的勘误版本</p>
          </article>
        </div>

        <h4>版本轨迹</h4>
        <ul class="version-list" data-testid="errata-versions">
          <li v-for="version in detail.versions" :key="version.version_id">
            版本 {{ version.version_no }}（{{ version.source }}）· {{ version.station }} ·
            更正人 {{ version.corrector }} · 提交 {{ version.submitted_at }}
            <span v-if="version.confirmed_at"> · 确认 {{ version.confirmed_at }}</span>
            <span v-if="version.active"> · 当前</span>
          </li>
        </ul>

        <div class="confirm-bar">
          <label class="filter-item">
            <span>确认人</span>
            <input v-model="confirmer" data-testid="errata-confirmer" placeholder="更正确认人" />
          </label>
          <button
            class="btn primary"
            data-testid="errata-confirm"
            type="button"
            :disabled="detail.status === '已重判'"
            @click="confirmTicket"
          >
            {{ detail.status === '已重判' ? '已确认' : '确认重判' }}
          </button>
        </div>
      </aside>
    </div>

    <footer class="page-foot">
      <span>共 {{ tickets.length }} 张勘误重判单</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import {
  confirmErrataTicket,
  listErrataTickets,
  loadErrataTicket,
  openErrataTicket,
} from '@/api/backend-service'
import type { ErrataTicketDetail, ErrataTicket, LooseRecord } from '@/data/types'

const route = useRoute()
const router = useRouter()

const actorStation = ref<string>(String(route.query.station ?? ''))
const tickets = ref<ErrataTicket[]>([])
const detail = ref<ErrataTicketDetail | null>(null)
const confirmer = ref('')
const errorMessage = ref('')
const notice = ref('')

function describeValues(values?: LooseRecord | null): string {
  if (!values) return ''
  return ['水温读数', '盐度读数', '溶解氧', 'pH值', '浊度']
    .filter((field) => values[field] !== undefined && values[field] !== '')
    .map((field) => `${field} ${values[field]}`)
    .join(' / ')
}

async function reload() {
  errorMessage.value = ''
  try {
    tickets.value = await listErrataTickets(actorStation.value || undefined)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '重判单读取失败'
  }
}

async function openTicket(ticketId: number, quiet = false) {
  errorMessage.value = ''
  if (!quiet) notice.value = ''
  try {
    detail.value = await openErrataTicket(ticketId, actorStation.value)
    if (detail.value.status) {
      void router.replace({ query: { station: actorStation.value || undefined, ticket: String(ticketId) } })
    }
    if (!quiet) {
      notice.value = detail.value.message ?? `已打开重判单 ${detail.value.ticket_no}`
    }
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '打开重判失败'
  }
}

async function confirmTicket() {
  if (!detail.value) return
  errorMessage.value = ''
  try {
    const result = await confirmErrataTicket(
      detail.value.ticket.id, actorStation.value, confirmer.value)
    if (!result.ok) throw new Error(result.message ?? '重判确认失败')
    notice.value = result.message
    detail.value = await loadErrataTicket(detail.value.ticket.id)
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '重判确认失败'
  }
}

onMounted(async () => {
  await reload()
  const ticketParam = Number(route.query.ticket)
  if (ticketParam) {
    await openTicket(ticketParam, true)
  }
})
</script>

<style scoped>
.errata-grid { display: grid; grid-template-columns: minmax(420px, 1fr) minmax(320px, 420px); gap: 16px; align-items: start; }
.errata-detail { background: #fff; border: 1px solid var(--border); border-radius: 8px; padding: 14px; }
.errata-detail h3 { margin: 0 0 6px; }
.errata-detail h4 { margin: 14px 0 6px; font-size: 13px; color: var(--muted); }
.status-line { font-size: 12px; color: var(--muted); margin: 0 0 6px; }
.warn-line { font-size: 12px; color: #b45309; margin: 0 0 6px; }
.sample-pair { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
.sample-card { border: 1px solid var(--border); border-radius: 6px; padding: 10px; font-size: 13px; }
.sample-card p { margin: 0 0 4px; }
.muted { color: var(--muted); font-size: 12px; }
.version-list { margin: 0; padding-left: 18px; font-size: 12px; color: #334155; }
.version-list li { margin-bottom: 4px; }
.confirm-bar { display: flex; gap: 10px; align-items: flex-end; margin-top: 14px; }
.notice-banner { padding: 0.6rem 0.75rem; background: #e8f5e9; color: #2e7d32; border-radius: 6px; margin-bottom: 10px; font-size: 13px; }
.error-banner { padding: 0.6rem 0.75rem; background: #fde8e8; color: #c0392b; border-radius: 6px; margin-bottom: 10px; font-size: 13px; }
</style>
