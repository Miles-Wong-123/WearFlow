import { useEffect, useState } from 'react'
import { categories, message, post, request, type Garment, type Model } from './api'

interface Layer {
  id: string
  status: 'queued' | 'processing' | 'ready' | 'failed' | 'uncertain'
  image_url: string | null
  throttled?: boolean
  can_retry?: boolean
  error?: string
}

const ready = new Map<string, Layer>()

export function previewKey(model: Model, garment: Garment) {
  return [model.id, model.image_url, garment.id, garment.image_url, garment.category].join('|')
}

// The parent keys each instance by both photo versions, so a late response
// cannot replace a layer for a newer pose, garment or selection.
function layerModel(model: Model) {
  return model.pose === 'standing-v1' ? 'young-man' : model.id
}

function communityLayer(model: Model, garment: Garment) {
  const path = garment.previews?.[model.image_url]
  return path?.startsWith(`/starter/community-v1/${layerModel(model)}-`) ? path : undefined
}

export function portraitMask(model: Model, garments: Garment[]) {
  const hasBottom = garments.some(item => item.category === 'bottom')
  const masks = garments.flatMap(item => {
    const standingWoman = model.pose === 'standing-v1' && model.id === 'young-woman'
    const starter = standingWoman && item.category === 'top' && item.previews?.[model.image_url]?.startsWith('/starter/v1/young-man-')
    const path = communityLayer(model, item)
    if (!path && !starter) return []
    const slot = starter ? 'tee'
      : !hasBottom && path?.endsWith('-2s.webp') ? 'boots' : item.category
    const prefix = standingWoman && (slot === 'tee' || slot === 'top')
      ? 'standing-v1/young-woman' : `community-v1/${layerModel(model)}`
    return [`url("/starter/${prefix}-keep-${slot}.webp")`]
  })
  if (masks.length) return {
    maskImage: masks.join(','), maskSize: 'contain', maskPosition: 'center',
    maskRepeat: 'no-repeat', maskComposite: 'intersect' as const,
  }
}

export function PreviewLayer({ model, garment, outfit }: { model: Model; garment: Garment; outfit: Garment[] }) {
  const boots = outfit.some(item => communityLayer(model, item)?.endsWith('-2s.webp'))
  const preset = boots && communityLayer(model, garment)?.endsWith('-2b.webp')
    ? `/starter/community-v1/${layerModel(model)}-skirt-boots.webp` : garment.previews?.[model.image_url]
  if (preset) return <img className="garment-layer" src={preset} alt={garment.name + '快速预览'}/>
  return <GeneratedLayer model={model} garment={garment}/>
}

function GeneratedLayer({ model, garment }: { model: Model; garment: Garment }) {
  const key = previewKey(model, garment)
  const [layer, setLayer] = useState<Layer | undefined>(() => ready.get(key))
  const [failure, setFailure] = useState('')
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    const cached = ready.get(key)
    if (cached) { setLayer(cached); return }
    let disposed = false
    let timer: ReturnType<typeof setTimeout>
    async function update(id?: string) {
      try {
        const next = id ? await request<Layer>('/preview-layers/' + id)
          : await request<Layer>('/preview-layers', post({ model_id: model.id, garment_id: garment.id }))
        if (disposed) return
        setLayer(next)
        if (next.status === 'ready') {
          ready.set(key, next)
          if (ready.size > 128) ready.delete(ready.keys().next().value!)
        } else if (next.status === 'queued' || next.status === 'processing') {
          timer = setTimeout(() => void update(next.id), 1800)
        }
      } catch (err) {
        if (!disposed) setFailure(message(err))
      }
    }
    void update()
    return () => { disposed = true; clearTimeout(timer) }
  }, [key, model.id, garment.id, attempt])

  if (layer?.status === 'ready' && layer.image_url) {
    return <img className="garment-layer" src={layer.image_url} alt={garment.name + '快速预览'}/>
  }
  async function retryThrottled() {
    if (!layer?.can_retry) return
    try {
      setLayer(await request<Layer>('/preview-layers/' + layer.id + '/retry', { method: 'POST' }))
      setFailure('')
      setAttempt(n => n + 1)
    } catch (err) {
      setFailure(message(err))
    }
  }
  const unavailable = failure || layer?.status === 'failed' || layer?.status === 'uncertain'
  let note = '首次预览准备中…'
  if (layer?.status === 'queued') note = layer.throttled ? '千问限流，稍后自动重试' : '预览排队中…'
  if (unavailable) note = layer?.can_retry ? '千问限流，尚未准备好' : '预览暂不可用，可生成精细图'
  return <span role="status" className={'layer-status ' + garment.category} title={failure || layer?.error}>
    {categories[garment.category]} · {note}
    {layer?.can_retry && <button className="plain" onClick={() => void retryThrottled()}>重新准备</button>}
    {failure && <button className="plain" onClick={() => { setFailure(''); setAttempt(n => n+1) }}>重新查询</button>}
  </span>
}
