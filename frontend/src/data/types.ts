/** 纯前端数据层的公共类型：与全栈版后端返回的结构保持一致，换回后端时页面不用改。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  metrics: string[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}

/** 勘误 / 重判 / 复核接口返回的自由结构，字段由后端领域服务决定。 */
export type LooseRecord = Record<string, any>

export type ErrataTicket = {
  id: number
  ticket_no: string
  status: string
  water_id: number
  station: string
  original_station: string
  sample_date: string
  corrector: string
  submitted_at: string
  current_sample?: LooseRecord | null
  correction_version_id?: number | null
  original_version_id?: number | null
  [field: string]: any
}

export type ErrataTicketDetail = {
  ok?: boolean
  ticket: ErrataTicket
  ticket_no: string
  status: string
  owner_station: string
  original_station: string
  cross_station: boolean
  original_reading: LooseRecord | null
  corrected_sample: LooseRecord | null
  current_rejudication_sample: LooseRecord | null
  last_accepted_sample: LooseRecord | null
  sample_usage: LooseRecord
  water_record: LooseRecord | null
  versions: LooseRecord[]
  correction: LooseRecord | null
  related_reviews: LooseRecord[]
  timeline: LooseRecord[]
  message?: string
  [field: string]: any
}

export type NutrientWorkbench = {
  ok: boolean
  nutrient: LooseRecord
  requested: { station: string; sample_date: string }
  owner_station: string
  tickets: ErrataTicket[]
  ticket: ErrataTicket | null
  water_record: LooseRecord | null
  station_sample?: LooseRecord | null
  correction_version: LooseRecord | null
  versions: LooseRecord[]
  original_reading: LooseRecord | null
  mismatch: LooseRecord | null
  expected_sample: LooseRecord | null
  reviews: LooseRecord[]
  actions?: string[]
  message?: string
  [field: string]: any
}

export type ReviewDetail = {
  ok?: boolean
  review_id: number
  status: string
  accepted: boolean
  station: string
  sample_date: string
  pairing: LooseRecord
  paired_sample: LooseRecord | null
  applicable_version: LooseRecord | null
  first_acceptance: LooseRecord | null
  first_acceptance_legal?: boolean
  current_pending_rejudication: LooseRecord | null
  pending_rejudication_sample: LooseRecord | null
  pending_ticket: ErrataTicket | null
  current_sample_to_rejudge?: LooseRecord | null
  message?: string
  code?: string
  expected_sample?: LooseRecord | null
  [field: string]: any
}

