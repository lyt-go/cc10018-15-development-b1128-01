<template>
  <section class="page nutrient-workbench" data-module="nutrient_workbench">
    <header class="page-head">
      <div>
        <h2>营养盐复核重判</h2>
        <p class="page-desc">
          读取勘误重判单对应水样与更正版本，提交复核或打开重判；不匹配时展示应处理的样本。
        </p>
      </div>
    </header>

    <form class="filter-bar" @submit.prevent="loadWorkbench()">
      <label class="filter-item">
        <span>营养盐记录 id</span>
        <input v-model="nutrientId" data-testid="nutrient-id" placeholder="例如：1" />
      </label>
      <label class="filter-item">
        <span>重判单 id（可空）</span>
        <input v-model="ticketId" data-testid="nutrient-ticket-id" placeholder="例如：1" />
      </label>
      <label class="filter-item">
        <span>操作站号</span>
        <input v-model="actorStation" data-testid="nutrient-actor-station" placeholder="例如：黄海主站" />
      </label>
      <button class="btn primary" data-testid="nutrient-load" type="submit">读取水样与更正版本</button>
    </form>

    <div v-if="errorMessage" class="error-banner" data-testid="nutrient-error">{{ errorMessage }}</div>
    <div v-if="notice" class="notice-banner" data-testid="nutrient-notice">{{ notice }}</div>

    <template v-if="workbench">
      <div class="stat-row">
        <article class="stat-card">
          <span class="stat-label">请求样本</span>
          <strong class="stat-value small">
            {{ workbench.requested.station }} / {{ workbench.requested.sample_date }}
          </strong>
        </article>
        <article class="stat-card">
          <span class="stat-label">当前重判单</span>
          <strong class="stat-value small">{{ workbench.ticket?.ticket_no ?? '—' }}</strong>
        </article>
        <article class="stat-card">
          <span class="stat-label">样本归属</span>
          <strong class="stat-value small">{{ workbench.owner_station }}</strong>
        </article>
      </div>

      <div v-if="workbench.mismatch" class="mismatch-card" data-testid="nutrient-mismatch">
        <h3>样本不匹配：{{ workbench.mismatch.code }}</h3>
        <p>{{ workbench.mismatch.reason }}</p>
        <template v-if="workbench.expected_sample">
          <h4>应处理的样本</h4>
          <p data-testid="nutrient-expected-sample">
            {{ workbench.expected_sample.station }} / {{ workbench.expected_sample.sample_date }}
            · 版本 {{ workbench.expected_sample.version_no }}
            · 水样 #{{ workbench.expected_sample.water_id }}
            <span v-if="workbench.expected_sample.must_not_mix" class="warn-line">
              （他站样本，不能并入当前站复核）
            </span>
          </p>
        </template>
      </div>

      <div class="workbench-grid">
        <article class="panel" data-testid="nutrient-water-record">
          <h3>水样记录</h3>
          <template v-if="workbench.water_record">
            <p>{{ workbench.water_record['监测站点'] }} / {{ workbench.water_record['监测时间'] }}</p>
            <p class="muted">水样 #{{ workbench.water_record.id }} · 当前读数 {{ workbench.water_record['盐度读数'] }}</p>
            <h4>更正版本</h4>
            <ul class="version-list">
              <li v-for="version in workbench.versions" :key="version.version_id">
                版本 {{ version.version_no }}（{{ version.source }}）· {{ version.station }} ·
                更正人 {{ version.corrector }} · 提交 {{ version.submitted_at }}
                <span v-if="version.confirmed_at"> · 确认 {{ version.confirmed_at }}</span>
              </li>
            </ul>
            <p v-if="workbench.correction_version" class="muted" data-testid="nutrient-correction-version">
              更正版本：{{ workbench.correction_version.version_no }}
              （{{ workbench.correction_version.corrector }} / {{ workbench.correction_version.submitted_at }}）
            </p>
            <div
              v-if="workbench.station_sample && workbench.station_sample.water_id !== workbench.water_record.id"
              class="own-sample"
              data-testid="nutrient-station-sample"
            >
              <h4>本站样本（核对用，不并入重判）</h4>
              <p>
                {{ workbench.station_sample.station }} / {{ workbench.station_sample.sample_date }}
                · 版本 {{ workbench.station_sample.version_no }}
              </p>
              <p v-if="workbench.station_sample.note" class="muted">{{ workbench.station_sample.note }}</p>
            </div>
          </template>
          <p v-else class="muted">没有匹配到同站同次水样</p>
        </article>

        <article class="panel">
          <h3>复核</h3>
          <label class="filter-item">
            <span>复核人</span>
            <input v-model="reviewer" data-testid="nutrient-reviewer" placeholder="分析员" />
          </label>
          <label class="filter-item checkbox-line">
            <input v-model="useTicket" data-testid="nutrient-use-ticket" type="checkbox" />
            <span>按当前重判单提交</span>
          </label>
          <div class="page-actions">
            <button class="btn primary" data-testid="nutrient-submit-review" type="button" :disabled="submitting" @click="submitReview">
              {{ submitting ? '提交中…' : '提交复核' }}
            </button>
            <button
              class="btn"
              data-testid="nutrient-open-ticket"
              type="button"
              :disabled="!workbench.ticket"
              @click="openTicket"
            >
              打开重判
            </button>
          </div>

          <h4>已受理复核</h4>
          <ul class="review-list" data-testid="nutrient-review-list">
            <li v-for="review in workbench.reviews" :key="review.review_id">
              复核 #{{ review.review_id }} · {{ review.status }} ·
              配对 {{ review.pairing?.water_id ?? '—' }} / 版本 {{ review.pairing?.version_no ?? '—' }}
              <button class="link" type="button" :data-testid="`nutrient-reopen-${review.review_id}`" @click="reopen(review.review_id)">
                重开
              </button>
            </li>
          </ul>
        </article>
      </div>

      <div v-if="reviewState" class="state-card" data-testid="nutrient-review-state">
        <h3>复核 #{{ reviewState.review_id }} 重开状态</h3>
        <p data-testid="nutrient-first-acceptance-legal">
          第一次受理是否合法：{{ reviewState.first_acceptance_legal ? '是' : '否' }}
        </p>
        <template v-if="reviewState.first_acceptance">
          <h4>第一次受理依据</h4>
          <p data-testid="nutrient-first-acceptance">
            {{ reviewState.first_acceptance.sample.station }} /
            {{ reviewState.first_acceptance.sample.sample_date }}
            · 水样 #{{ reviewState.first_acceptance.sample.water_id }}
            · 版本 {{ reviewState.first_acceptance.sample.version_no }}
            · {{ reviewState.first_acceptance.basis.rule }}
          </p>
        </template>
        <h4>当前待重判样本</h4>
        <p v-if="reviewState.current_sample_to_rejudge" data-testid="nutrient-current-sample">
          {{ reviewState.current_sample_to_rejudge.station }} /
          {{ reviewState.current_sample_to_rejudge.sample_date }}
          · 水样 #{{ reviewState.current_sample_to_rejudge.water_id }}
          · 版本 {{ reviewState.current_sample_to_rejudge.version_no }}
          <span v-if="reviewState.current_sample_to_rejudge.must_not_mix" class="warn-line">
            （他站样本，不能并入本站）
          </span>
        </p>
        <p v-else class="muted">当前没有待重判样本</p>
      </div>
    </template>

    <footer class="page-foot">
      <span>同一水样连续提交两次只保留一份重判单</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import {
  loadNutrientWorkbench,
  reopenNutrientReview,
  submitNutrientReview,
} from '@/api/backend-service'
import type { NutrientWorkbench, ReviewDetail } from '@/data/types'

const route = useRoute()
const router = useRouter()

const nutrientId = ref(String(route.query.nutrient ?? '1'))
const ticketId = ref(String(route.query.ticket ?? ''))
const actorStation = ref(String(route.query.station ?? ''))
const reviewer = ref('王分析')
const useTicket = ref(true)
const workbench = ref<NutrientWorkbench | null>(null)
const reviewState = ref<ReviewDetail | null>(null)
const errorMessage = ref('')
const notice = ref('')
const submitting = ref(false)

async function loadWorkbench(quiet = false) {
  errorMessage.value = ''
  if (!quiet) notice.value = ''
  try {
    workbench.value = await loadNutrientWorkbench(Number(nutrientId.value), {
      ticketId: ticketId.value ? Number(ticketId.value) : undefined,
      actorStation: actorStation.value || undefined,
    })
    void router.replace({
      query: {
        nutrient: nutrientId.value,
        ticket: ticketId.value || undefined,
        station: actorStation.value || undefined,
      },
    })
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '工作台读取失败'
  }
}

async function submitReview() {
  if (!workbench.value) return
  submitting.value = true
  errorMessage.value = ''
  notice.value = ''
  try {
    const payload: Record<string, unknown> = {
      nutrient_id: workbench.value.nutrient.id,
      station: workbench.value.requested.station,
      sample_date: workbench.value.requested.sample_date,
      reviewer: reviewer.value,
      decision: '复核通过',
    }
    if (useTicket.value && workbench.value.ticket) {
      payload.ticket_id = workbench.value.ticket.id
    }
    const result = await submitNutrientReview(payload)
    reviewState.value = result
    notice.value = result.message ?? (result.ok ? '复核已受理' : '复核未受理')
    if (!result.ok) {
      errorMessage.value = result.message ?? '复核未受理'
    }
    await loadWorkbench(true)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '复核提交失败'
  } finally {
    submitting.value = false
  }
}

async function openTicket() {
  if (!workbench.value?.ticket) return
  ticketId.value = String(workbench.value.ticket.id)
  await loadWorkbench(true)
  notice.value = `已打开重判单 ${workbench.value?.ticket?.ticket_no ?? ''}`
}

async function reopen(reviewId: number) {
  errorMessage.value = ''
  try {
    reviewState.value = await reopenNutrientReview(reviewId, actorStation.value)
    notice.value = reviewState.value.message ?? '已恢复复核当时状态'
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '复核重开失败'
  }
}

onMounted(() => loadWorkbench(true))
</script>

<style scoped>
.workbench-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-top: 12px; }
.panel { background: #fff; border: 1px solid var(--border); border-radius: 8px; padding: 14px; }
.panel h3 { margin: 0 0 8px; }
.panel h4 { margin: 12px 0 6px; font-size: 13px; color: var(--muted); }
.stat-value.small { font-size: 14px; }
.muted { color: var(--muted); font-size: 12px; }
.warn-line { color: #b45309; font-size: 12px; }
.version-list { margin: 0; padding-left: 18px; font-size: 12px; color: #334155; }
.version-list li { margin-bottom: 4px; }
.review-list { margin: 0; padding-left: 18px; font-size: 12px; }
.review-list li { margin-bottom: 4px; }
.checkbox-line { flex-direction: row; align-items: center; gap: 6px; }
.checkbox-line span { margin: 0; }
.mismatch-card { background: #fff7ed; border: 1px solid #fed7aa; border-radius: 8px; padding: 12px; margin-bottom: 12px; }
.mismatch-card h3 { margin: 0 0 6px; color: #b45309; font-size: 14px; }
.state-card { background: #fff; border: 1px solid var(--border); border-radius: 8px; padding: 14px; margin-top: 12px; }
.state-card h3 { margin: 0 0 8px; }
.state-card h4 { margin: 10px 0 4px; font-size: 13px; color: var(--muted); }
.own-sample { margin-top: 10px; padding: 8px; border: 1px dashed var(--border); border-radius: 6px; }
.notice-banner { padding: 0.6rem 0.75rem; background: #e8f5e9; color: #2e7d32; border-radius: 6px; margin-bottom: 10px; font-size: 13px; }
.error-banner { padding: 0.6rem 0.75rem; background: #fde8e8; color: #c0392b; border-radius: 6px; margin-bottom: 10px; font-size: 13px; }
</style>
