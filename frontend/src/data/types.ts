/** 工作台的记录、分页结果与操作回执。 */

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
  hold?: { action: string; source: string; match_field: string; source_status: string; message: string } | null
  metrics: string[]
  /** 无参照反馈入口：从当前模块的记录发起另一模块的单据（如调查点复核单） */
  feedback?: {
    label: string
    targetModule: string
    endpoint: string
    prefill: Record<string, string>
  }
  /** 是否提供参照确认面板（调查点复核单） */
  reference?: boolean
}

export type ReferenceCandidate = {
  type: string
  位置: string
  签认: string
  可用: boolean
  说明?: string
  界桩编号?: string
}

export type ReviewReference = {
  review_id: number
  调查点名称: string
  调查范围: string
  无参照原因: string
  status: string
  candidates: ReferenceCandidate[]
  本轮参照: string
  下轮补查: string
  同址核验: string
  手工位置: string
  采集证据: string
  采集人员: string
  到场签认: string
  available_actions: string[]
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
