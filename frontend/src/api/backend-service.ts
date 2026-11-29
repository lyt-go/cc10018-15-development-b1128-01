import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}?${query}`)
  if (!response.ok) throw new Error('业务数据读取失败')
  return await response.json()
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action }),
  })
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}

// ---------------------------------------------------------------------------
// 水质勘误 / 勘误重判单 / 营养盐复核
// ---------------------------------------------------------------------------
import type {
  ErrataTicketDetail,
  ErrataTicket,
  LooseRecord,
  NutrientWorkbench,
  ReviewDetail,
} from '@/data/types'

async function readJson<T>(response: Response, fallback: string): Promise<T> {
  if (!response.ok) {
    let detail = fallback
    try {
      const payload = await response.json()
      detail = payload?.detail ?? payload?.message ?? fallback
    } catch {
      // 保留默认提示
    }
    throw new Error(detail)
  }
  return (await response.json()) as T
}

export async function submitWaterCorrection(
  waterId: number,
  values: Record<string, string>,
  corrector: string,
): Promise<LooseRecord> {
  const response = await request(`/api/water_quality/${waterId}/errata`, {
    method: 'POST',
    body: JSON.stringify({ values, corrector }),
  })
  return await readJson<LooseRecord>(response, '勘误登记失败')
}

export async function loadWaterTrace(waterId: number): Promise<LooseRecord> {
  return await readJson<LooseRecord>(await request(`/api/water_quality/${waterId}/trace`), '水质追溯读取失败')
}

export async function listErrataTickets(station?: string): Promise<ErrataTicket[]> {
  const query = station ? `?station=${encodeURIComponent(station)}` : ''
  const payload = await readJson<{ items: ErrataTicket[] }>(
    await request(`/api/errata/tickets${query}`), '重判单读取失败')
  return payload.items
}

export async function loadErrataTicket(ticketId: number): Promise<ErrataTicketDetail> {
  return await readJson<ErrataTicketDetail>(
    await request(`/api/errata/tickets/${ticketId}`), '重判单读取失败')
}

export async function openErrataTicket(
  ticketId: number,
  actorStation: string,
): Promise<ErrataTicketDetail> {
  return await readJson<ErrataTicketDetail>(
    await request(`/api/errata/tickets/${ticketId}/open`, {
      method: 'POST',
      body: JSON.stringify({ actor_station: actorStation }),
    }), '打开重判失败')
}

export async function confirmErrataTicket(
  ticketId: number,
  actorStation: string,
  corrector: string,
  decision = '重判通过',
): Promise<LooseRecord> {
  return await readJson<LooseRecord>(
    await request(`/api/errata/tickets/${ticketId}/confirm`, {
      method: 'POST',
      body: JSON.stringify({ actor_station: actorStation, corrector, decision }),
    }), '重判确认失败')
}

export async function loadNutrientWorkbench(
  nutrientId: number,
  options: { ticketId?: number; actorStation?: string } = {},
): Promise<NutrientWorkbench> {
  const params = new URLSearchParams({ nutrient_id: String(nutrientId) })
  if (options.ticketId) params.set('ticket_id', String(options.ticketId))
  if (options.actorStation) params.set('actor_station', options.actorStation)
  return await readJson<NutrientWorkbench>(
    await request(`/api/nutrient/workbench?${params.toString()}`), '营养盐工作台读取失败')
}

export async function submitNutrientReview(payload: LooseRecord): Promise<ReviewDetail> {
  return await readJson<ReviewDetail>(
    await request('/api/nutrient/reviews', {
      method: 'POST',
      body: JSON.stringify(payload),
    }), '复核提交失败')
}

export async function loadNutrientReviews(nutrientId: number): Promise<ReviewDetail[]> {
  const payload = await readJson<{ items: ReviewDetail[] }>(
    await request(`/api/nutrient/reviews?nutrient_id=${nutrientId}`), '复核列表读取失败')
  return payload.items
}

export async function reopenNutrientReview(
  reviewId: number,
  actorStation: string,
): Promise<ReviewDetail> {
  return await readJson<ReviewDetail>(
    await request(`/api/nutrient/reviews/${reviewId}/reopen`, {
      method: 'POST',
      body: JSON.stringify({ actor_station: actorStation }),
    }), '复核重开失败')
}
