import { useEffect, useState } from 'react'
import { categories, message, post, request, type Garment, type Model } from './api'

interface Layer {
  id: string
  status: 'queued' | 'processing' | 'ready' | 'failed' | 'uncertain'
  image_url: string | null
  error?: string
}

const ready = new Map<string, Layer>()

export function previewKey(model: Model, garment: Garment) {
  return [model.id, model.image_url, garment.id, garment.image_url, garment.category].join('|')
}

// The parent keys each instance by both photo versions, so a late response
// cannot replace a layer for a newer pose, garment or selection.
export function PreviewLayer({ model, garment }: { model: Model; garment: Garment }) {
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
  const unavailable = failure || layer?.status === 'failed' || layer?.status === 'uncertain'
  return <span role="status" className={'layer-status ' + garment.category} title={failure || layer?.error}>
    {categories[garment.category]}{unavailable ? '预览暂不可用，可生成精细图' : '预览准备中…'}
    {failure && <button className="plain" onClick={() => { setFailure(''); setAttempt(n => n+1) }}>重新查询</button>}
  </span>
}
