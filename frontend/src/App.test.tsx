// @vitest-environment jsdom
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import App from './App'

const models = [
  { id: 'm1', name: '青年女性', image_url: '/a.jpg' },
  { id: 'm2', name: '青年男性', image_url: '/b.jpg' },
]
const garments = [{ id: 'g1', name: '藏蓝衬衫', image_url: '/c.jpg', category: 'top' }]
const response = (value: unknown) => new Response(JSON.stringify(value))
const job = { id: 'job1', model_id: 'm1', items: { top: 'g1' }, created_at: '2026-12-07T09:00:00Z' }

function serve(custom: (url: string, init?: RequestInit) => Promise<Response> | Response | undefined) {
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    const result = custom(url, init)
    if (result) return result
    if (url === '/api/v1/models') return response(models)
    if (url === '/api/v1/garments') return response(garments)
    if (url === '/api/v1/tryons') return response([])
    throw Error('Unexpected request ' + url)
  }))
}

beforeEach(() => {
  HTMLDialogElement.prototype.showModal = function () { this.open = true }
  HTMLDialogElement.prototype.close = function () { this.open = false }
})
afterEach(() => { cleanup(); vi.unstubAllGlobals() })

test('late result appears in history without changing the new model preview', async () => {
  let finish!: (r: Response) => void
  const late = new Promise<Response>(resolve => { finish = resolve })
  serve((url, init) => url === '/api/v1/tryons' && init?.method === 'POST' ? late : undefined)
  render(<App />)
  expect((await screen.findByRole('button', { name: '生成试穿' }) as HTMLButtonElement).disabled).toBe(true)
  fireEvent.click(await screen.findByRole('button', { name: '藏蓝衬衫' }))
  fireEvent.click(screen.getByRole('button', { name: '生成试穿' }))
  fireEvent.click(screen.getByRole('button', { name: '青年男性' }))
  finish(response({ ...job, status: 'succeeded', result_url: '/result.jpg' }))
  fireEvent.click(screen.getByRole('button', { name: '试穿历史' }))
  expect(await screen.findByRole('link', { name: '下载图片' })).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: '关闭历史' }))
  expect(screen.getByAltText('青年男性全身参考照').getAttribute('src')).toBe('/b.jpg')
})

test('resending a submission after a network interruption reuses its operation key', async () => {
  const keys: string[] = []
  serve((url, init) => {
    if (url !== '/api/v1/tryons' || init?.method !== 'POST') return
    keys.push(JSON.parse(String(init.body)).operation_key)
    if (keys.length === 1) return Promise.reject(Error('连接中断'))
    return response({ ...job, status: 'failed', error: '供应商拒绝' })
  })
  render(<App />)
  fireEvent.click(await screen.findByRole('button', { name: '藏蓝衬衫' }))
  fireEvent.click(screen.getByRole('button', { name: '生成试穿' }))
  fireEvent.click(await screen.findByRole('button', { name: '重新提交' }))
  await screen.findByText('供应商拒绝')
  expect(keys).toHaveLength(2)
  expect(keys[0]).toBeTruthy()
  expect(keys[1]).toBe(keys[0])
})

test('only checked candidates with edited tags are saved', async () => {
  let saved: unknown
  const upload = { id: 'u1', original_url: '/original.jpg', status: 'ready', candidates: [
    { id: 'shirt', image_url: '/shirt.jpg', category: 'top', color: '蓝', pattern: '纯色', material: '棉' },
    { id: 'pants', image_url: '/pants.jpg', category: 'bottom', color: '黑', pattern: '', material: '' },
  ] }
  serve((url, init) => {
    if (url === '/api/v1/uploads' || url === '/api/v1/uploads/u1') return response(upload)
    if (url === '/api/v1/uploads/u1/confirm') {
      saved = JSON.parse(String(init?.body))
      return response({ garments })
    }
  })
  render(<App />)
  fireEvent.click(await screen.findByRole('button', { name: '上传衣物' }))
  fireEvent.change(screen.getByLabelText('选择照片'), { target: { files: [new File(['x'], 'test.jpg', { type: 'image/jpeg' })] } })
  fireEvent.click(screen.getByRole('button', { name: '识别衣物' }))
  const first = await screen.findByRole('group', { name: '候选 1' })
  fireEvent.change(within(first).getByLabelText('适用模特'), { target: { value: 'women' } })
  fireEvent.change(within(first).getByLabelText('颜色'), { target: { value: '藏蓝' } })
  fireEvent.change(within(first).getByLabelText('材质'), { target: { value: '' } })
  fireEvent.click(within(screen.getByRole('group', { name: '候选 2' })).getByRole('checkbox'))
  fireEvent.click(screen.getByRole('button', { name: '保存 1 件衣物' }))
  await waitFor(() => expect(saved).toEqual({ items: [{ id: 'shirt', category: 'top', color: '藏蓝', pattern: '纯色', material: '', audience: 'women' }] }))
})

test('explicit retry uses the failed job and preserves its selected items', async () => {
  let retriedKey: string | undefined
  serve((url, init) => {
    if (url === '/api/v1/tryons' && init?.method === 'POST') {
      return response({ ...job, status: 'uncertain', error: '供应商受理状态未知' })
    }
    if (url === '/api/v1/tryons/job1/retry') {
      retriedKey = JSON.parse(String(init?.body)).operation_key
      return response({ ...job, id: 'job2', status: 'succeeded', result_url: '/retried.jpg', download_url: '/download' })
    }
  })
  render(<App />)
  fireEvent.click(await screen.findByRole('button', { name: '藏蓝衬衫' }))
  fireEvent.click(screen.getByRole('button', { name: '生成试穿' }))
  await screen.findByText('供应商受理状态未知')
  fireEvent.click(screen.getByRole('button', { name: '重试生成' }))
  expect((await screen.findByAltText('青年女性试穿效果')).getAttribute('src')).toBe('/retried.jpg')
  expect(screen.getByRole('button', { name: '藏蓝衬衫' }).getAttribute('aria-pressed')).toBe('true')
  expect(screen.getByRole('link', { name: '下载图片' }).getAttribute('href')).toBe('/download')
  expect(retriedKey).toBeTruthy()
})

test('a failed recognition can import the original file manually as shoes', async () => {
  const modes: string[] = []
  let category: string | undefined
  serve((url, init) => {
    if (url === '/api/v1/uploads') {
      const form = init?.body as FormData
      modes.push(String(form.get('mode')))
      const base = { id: 'u2', original_url: '/shoe.jpg' }
      if (form.get('mode') === 'auto') return response({ ...base, status: 'failed', candidates: [], error: '识别失败' })
      return response({ ...base, status: 'ready', candidates: [{ id: 'shoe', image_url: '/shoe.jpg', category: 'top', material: null, color: '', pattern: '' }] })
    }
    if (url === '/api/v1/uploads/u2/confirm') {
      category = JSON.parse(String(init?.body)).items[0].category
      return response({ garments: [] })
    }
  })
  render(<App />)
  fireEvent.click(await screen.findByRole('button', { name: '上传衣物' }))
  fireEvent.change(screen.getByLabelText('选择照片'), { target: { files: [new File(['x'], 'shoe.jpg', { type: 'image/jpeg' })] } })
  fireEvent.click(screen.getByRole('button', { name: '识别衣物' }))
  fireEvent.click(await screen.findByRole('button', { name: '用原图手动导入' }))
  fireEvent.change(within(await screen.findByRole('group', { name: '候选 1' })).getByRole('combobox', {name:'适用模特'}), { target: { value: 'unisex' } })
  fireEvent.change(await screen.findByLabelText('类别'), { target: { value: 'shoes' } })
  fireEvent.click(screen.getByRole('button', { name: '保存 1 件衣物' }))
  await waitFor(() => expect(category).toBe('shoes'))
  expect(modes).toEqual(['auto', 'manual'])
})

test('saved garments keep a link to their uploaded source photograph', async () => {
  serve(url => url === '/api/v1/garments' ? response([{ ...garments[0], original_url: '/source.jpg' }]) : undefined)
  render(<App />)
  expect((await screen.findByRole('link', { name: '藏蓝衬衫：查看原图' })).getAttribute('href')).toBe('/source.jpg')
})

test('a processing upload shows actual garment count and survives closing its dialog', async () => {
  const upload = { id: 'u7', original_url: '/image.jpg', status: 'processing', created_at: new Date().toISOString(),
    total_items: 3, completed_items: 1, candidates: [] }
  serve(url => url.startsWith('/api/v1/uploads') ? response(upload) : undefined)
  render(<App />)
  fireEvent.click(await screen.findByRole('button', {name: '上传衣物'}))
  fireEvent.change(screen.getByLabelText('选择照片'), {target: {files: [new File(['photo'], 'outfit.jpg', {type: 'image/jpeg'})]}})
  fireEvent.click(screen.getByRole('button', {name: '识别衣物'}))
  await screen.findByText('正在制作单品图，已完成 1 / 3 张')
  fireEvent.click(screen.getByRole('button', {name: '先去挑衣服'}))
  fireEvent.click(screen.getByRole('button', {name: '上传衣物'}))
  expect(await screen.findByText('正在制作单品图，已完成 1 / 3 张')).toBeTruthy()
})

test('a previous result is shown only after clicking try on', async () => {
  const saved = { ...job, status: 'succeeded', result_url: '/saved.jpg' }
  const submit = vi.fn(() => response(saved))
  serve((url, init) => {
    if (url === '/api/v1/tryons') return init?.method === 'POST' ? submit() : response([saved])
  })
  render(<App />)
  fireEvent.click(await screen.findByRole('button', { name: '藏蓝衬衫' }))
  expect(submit).not.toHaveBeenCalled()
  expect(screen.getByAltText('青年女性全身参考照')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: '生成试穿' }))
  expect((await screen.findByAltText('青年女性试穿效果')).getAttribute('src')).toBe('/saved.jpg')
  expect(submit).toHaveBeenCalledTimes(1)
})

test('ready upper and lower layers compose on selection and removal without submitting a precise outfit', async () => {
  const pants = { id: 'pants', category: 'bottom', name: '蓝裤子', image_url: '/pants.jpg' }
  const precise = vi.fn(() => response(job))
  const prepare = vi.fn((id: string) => response({ id, status: 'ready', image_url: '/' + id + '.png' }))
  serve((url, init) => {
    if (url === '/api/v1/garments') return response([garments[0], pants])
    if (url === '/api/v1/preview-layers') return prepare(JSON.parse(String(init?.body)).garment_id)
    if (url === '/api/v1/tryons' && init?.method === 'POST') return precise()
  })
  render(<App/>)
  fireEvent.click(await screen.findByRole('button', {name:'藏蓝衬衫'}))
  const shirt = await screen.findByAltText('藏蓝衬衫快速预览')
  fireEvent.click(screen.getByRole('button', {name:'下装'}))
  fireEvent.click(await screen.findByRole('button', {name:'蓝裤子'}))
  const bottom = await screen.findByAltText('蓝裤子快速预览')
  expect(bottom.compareDocumentPosition(shirt) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  fireEvent.click(screen.getByRole('button', {name:'蓝裤子'}))
  expect(screen.queryByAltText('蓝裤子快速预览')).toBeNull()
  fireEvent.click(screen.getByRole('button', {name:'蓝裤子'}))
  expect(await screen.findByAltText('蓝裤子快速预览')).toBeTruthy()
  expect(prepare).toHaveBeenCalledTimes(2)
  expect(precise).not.toHaveBeenCalled()
})

test('switching model removes an incompatible top and keeps shared trousers', async () => {
  const clothes = [
    { ...garments[0], audience:'women' },
    { ...garments[0], id:'m-shirt', name:'男款衬衫', audience:'men' },
    { ...garments[0], id:'pants', name:'共用裤子', category:'bottom', audience:'unisex' },
  ]
  serve(url => {
    if (url === '/api/v1/models') return response(models.map((m,i) => ({...m,id:i ? 'young-man' : 'young-woman'})))
    if (url === '/api/v1/garments') return response(clothes)
    if (url === '/api/v1/preview-layers') return response({id:'layer',status:'ready',image_url:'/layer.png'})
  })
  render(<App/>)
  fireEvent.click(await screen.findByRole('button',{name:'藏蓝衬衫'}))
  expect(screen.queryByRole('button',{name:'男款衬衫'})).toBeNull()
  fireEvent.click(screen.getByRole('button',{name:'下装'}))
  fireEvent.click(screen.getByRole('button',{name:'共用裤子'}))
  fireEvent.click(screen.getByRole('button',{name:'青年男性'}))
  expect(screen.getByRole('button',{name:'共用裤子'}).getAttribute('aria-pressed')).toBe('true')
  expect(screen.queryByRole('button',{name:'移除上装'})).toBeNull()
  fireEvent.click(screen.getByRole('button',{name:'上装'}))
  expect(screen.queryByRole('button',{name:'藏蓝衬衫'})).toBeNull()
  expect(screen.getByRole('button',{name:'男款衬衫'})).toBeTruthy()
})

test('switches bundled starter layers immediately for both reference poses', async () => {
  const previewRequests = vi.fn()
  serve(url => {
    if (url === '/api/v1/garments') return response([
      { ...garments[0], previews: { '/a.jpg': '/starter/female.webp', '/b.jpg': '/starter/male.webp' } },
    ])
    if (url.includes('/preview-layers')) previewRequests()
  })
  render(<App />)
  fireEvent.click(await screen.findByRole('button', { name: '藏蓝衬衫' }))
  expect(screen.getByAltText('藏蓝衬衫快速预览').getAttribute('src')).toBe('/starter/female.webp')
  fireEvent.click(screen.getByRole('button', { name: '青年男性' }))
  expect(screen.getByAltText('藏蓝衬衫快速预览').getAttribute('src')).toBe('/starter/male.webp')
  expect(previewRequests).not.toHaveBeenCalled()
})
