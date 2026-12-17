export const categories = { top: '上装', bottom: '下装', shoes: '鞋子' } as const
export type Category = keyof typeof categories
export const slots = Object.keys(categories) as Category[]
export type Outfit = Partial<Record<Category, string>>

export interface Model {
  id: string
  name: string
  image_url: string
  thumbnail_url?: string
  pose?: string | null
}

export const audiences = { men: '男装', women: '女装', unisex: '男女共用' } as const
export type Audience = keyof typeof audiences

export function compatible(modelId: string | undefined, garment: Garment) {
  return !garment.audience || garment.audience === 'unisex' ||
    (modelId === 'young-man' && garment.audience === 'men') ||
    (modelId === 'young-woman' && garment.audience === 'women')
}

export interface Tags {
  audience?: Audience | null
  category: Category
  color: string
  pattern: string
  material: string | null
}

export interface Garment extends Model, Tags {
  previews?: Record<string, string>
  original_url?: string
}
export interface Candidate extends Tags {
  id: string
  image_url: string
  confirmed?: boolean
}

export interface Upload {
  created_at: string
  total_items: number | null
  completed_items: number
  id: string
  original_url: string
  status: 'queued' | 'processing' | 'ready' | 'failed' | 'uncertain'
  candidates: Candidate[]
  error?: string
}

export interface Job {
  id: string
  model_url?: string
  model_name?: string
  model_id: string
  items: Outfit
  status: 'queued' | 'processing' | 'succeeded' | 'failed' | 'uncertain'
  result_url?: string
  download_url?: string
  error?: string
  created_at: string
}

export const statusText = {
  queued: '等待处理', processing: '正在生成', succeeded: '已完成', failed: '生成失败', uncertain: '待确认',
}
export function pending(status: string) {
  return status === 'queued' || status === 'processing'
}

export async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const headers = new Headers(options?.headers)
  if (options?.method && options.method !== 'GET') headers.set('X-Aida-Request', '1')
  const response = await fetch('/api/v1' + path, { ...options, headers, credentials: 'same-origin' })
  if (!response.ok) {
    const detail = await response.json().catch(() => null)
    const reason = typeof detail?.detail === 'string' ? detail.detail : detail?.error
    if (response.status === 401 && path !== '/auth/login') window.dispatchEvent(new Event('aida:expired'))
    const fallback = response.status === 422 ? '请检查填写的内容' : '请求失败（' + response.status + '）'
    throw Object.assign(new Error(reason || fallback), { status: response.status })
  }
  return response.json() as Promise<T>
}

export function post(body: unknown): RequestInit {
  return { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
}

export function message(error: unknown) {
  return error instanceof Error ? error.message : '请求失败，请稍后重试。'
}
