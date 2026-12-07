import { useEffect, useRef, useState } from 'react'
import { Check, ImagePlus, Upload as UploadIcon } from 'lucide-react'
import { categories, message, pending, post, request, slots, type Candidate, type Category, type Garment, type Upload } from './api'
import AudienceSelect from './AudienceSelect'
import { WaitStatus } from './WaitStatus'
import { Dialog } from './Dialog'

type Draft = Candidate & { selected: boolean }

export default function UploadDialog({ open, onClose, onSave, modelId }: {
  modelId?: string
  open: boolean
  onClose: () => void
  onSave: (garments: Garment[]) => void
}) {
  const [file, setFile] = useState<File | null>(null)
  const [mode, setMode] = useState<'auto' | 'manual'>('auto')
  const [upload, setUpload] = useState<Upload | null>(null)
  const [drafts, setDrafts] = useState<Draft[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [resume, setResume] = useState(0)
  const revision = useRef(0)
  const selected = drafts.filter(item => item.selected && !item.confirmed)

  const needsAudience = selected.some(item => !item.audience)

  const waitTitle = upload?.status === 'queued' ? '等待处理照片'
    : !upload?.total_items ? '正在识别照片中的衣物'
    : upload.completed_items >= upload.total_items ? '正在保存单品图'
    : '正在制作单品图，已完成 ' + upload.completed_items + ' / ' + upload.total_items + ' 张'

  function receive(next: Upload) {
    setUpload(next)
    setDrafts((next.candidates ?? []).map(item => ({ ...item, material: item.material ?? '', selected: !item.confirmed })))
  }

  useEffect(() => {
    if (!open || !upload || !pending(upload.status)) return
    let disposed = false
    let timeout: ReturnType<typeof setTimeout>
    const cycle = async () => {
      try {
        const next = await request<Upload>('/uploads/' + upload.id)
        if (disposed) return
        receive(next)
        setError('')
        if (pending(next.status)) timeout = setTimeout(cycle, 1800)
      } catch (err) {
        if (!disposed) setError(message(err))
      }
    }
    timeout = setTimeout(cycle, 650)
    return () => { disposed = true; clearTimeout(timeout) }
  }, [open, upload?.id, upload?.status, resume])

  function reset() {
    revision.current++
    setUpload(null)
    setDrafts([])
    setFile(null)
    setError('')
    setBusy(false)
  }

  async function submit(nextMode = mode) {
    if (!file || busy) return
    const rev = ++revision.current
    setBusy(true)
    setError('')
    setMode(nextMode)
    try {
      const body = new FormData()
      body.append('file', file)
      body.append('mode', nextMode)
      if (modelId) body.append('preview_model_id', modelId)
      const next = await request<Upload>('/uploads', { method: 'POST', body })
      if (revision.current === rev) receive(next)
    } catch (err) {
      if (revision.current === rev) setError(message(err))
    } finally {
      if (revision.current === rev) setBusy(false)
    }
  }

  async function save() {
    if (!upload || !selected.length || needsAudience || busy) return
    setBusy(true)
    setError('')
    try {
      const items = selected.map(({ id, category, color, pattern, material, audience }) => ({ id, category, color, pattern, material, audience }))
      const result = await request<{ garments: Garment[] }>('/uploads/' + upload.id + '/confirm', post({ items }))
      onSave(result.garments)
      reset()
      onClose()
    } catch (err) {
      setError(message(err))
    } finally {
      setBusy(false)
    }
  }

  function edit(id: string, values: Partial<Draft>) {
    setDrafts(prev => prev.map(item => item.id === id ? { ...item, ...values } : item))
  }

  return <Dialog open={open} title={upload?.status === 'ready' ? '确认入库' : '上传衣物'} closeLabel="关闭上传" onClose={onClose}>
    <div className="dialog-content">
      {!upload && <>
        <div className="mode-picker" aria-label="导入方式">
          <button aria-pressed={mode === 'auto'} disabled={busy} onClick={() => setMode('auto')}>自动识别</button>
          <button aria-pressed={mode === 'manual'} disabled={busy} onClick={() => setMode('manual')}>手动导入</button>
        </div>
        <p className="helper">{mode === 'auto' ? '上传单品照或穿搭照，识别完成后可逐件修改标签。' : '上传一张清晰的单品照，用原图入库并填写标签。'}</p>
        <label className="file-drop">
          <ImagePlus size={30}/><strong>{file?.name || '选择照片'}</strong>
          <span>{file ? '点击重新选择' : 'JPG、PNG 或 WebP'}</span>
          <input aria-label="选择照片" disabled={busy} type="file" accept="image/jpeg,image/png,image/webp" onChange={e => {
            setFile(e.target.files?.[0] ?? null)
            setError('')
          }}/>
        </label>
        <button className="primary full" disabled={!file || busy} onClick={() => void submit()}><UploadIcon size={16}/>{busy ? '正在上传' : mode === 'auto' ? '识别衣物' : '填写标签'}</button>
      </>}
      {upload && <>
        <figure className="original"><img src={upload.original_url} alt="上传原图"/><figcaption>上传原图</figcaption></figure>
        {pending(upload.status) && <>
          <WaitStatus title={waitTitle} started={upload.created_at} note="可以先关闭窗口，稍后点「上传衣物」回来确认。"/>
          <button className="secondary" onClick={onClose}>先去挑衣服</button>
        </>}
        {(upload.status === 'failed' || upload.status === 'uncertain' || (upload.status === 'ready' && !drafts.length)) &&
          <div className="recovery">
            <strong>{upload.status === 'uncertain' ? '识别状态待确认' : '未能提取衣物'}</strong>
            <p>{upload.error || '可以换一张更清晰的照片，也可以用原图手动入库。'}</p>
            <div className="row"><button className="secondary" disabled={busy} onClick={() => void submit('manual')}>用原图手动导入</button>
              <button className="plain" disabled={busy} onClick={reset}>重新选图</button></div>
          </div>}
        {upload.status === 'ready' && drafts.length > 0 && <>
          <p className="helper">勾选要保存的单品，可调整类别和标签。</p>
          {drafts.map((item, index) => <fieldset key={item.id} className="candidate" aria-label={'候选 ' + (index + 1)} disabled={busy || item.confirmed}>
            <div className="candidate-photo"><img src={item.image_url} alt={'候选衣物 ' + (index + 1)}/></div>
            <div className="candidate-body">
              <label className="checkbox"><input type="checkbox" checked={item.selected && !item.confirmed} onChange={e => edit(item.id, { selected: e.target.checked })}/>
                {item.confirmed ? '已入库' : '保存此件'}</label>
              <div className="fields">
                <label>类别<select value={item.category} onChange={e => edit(item.id, { category: e.target.value as Category })}>{slots.map(key => <option key={key} value={key}>{categories[key]}</option>)}</select></label>
                <AudienceSelect value={item.audience ?? null} onChange={audience => edit(item.id, { audience })}/>
                {(['color', 'pattern', 'material'] as const).map((key, i) => <label key={key}>{['颜色','花纹','材质'][i]}<input value={item[key] ?? ''} placeholder={key === 'material' ? '可留空' : ''} onChange={e => edit(item.id, { [key]: e.target.value })}/></label>)}
              </div>
            </div>
          </fieldset>)}
          <div className="dialog-actions"><button className="secondary" disabled={busy} onClick={reset}>重新选图</button>
            <button className="primary" disabled={!selected.length || needsAudience || busy} onClick={() => void save()}><Check size={16}/>{busy ? '正在保存' : '保存 ' + selected.length + ' 件衣物'}</button></div>
        </>}
      </>}
      {error && <div className="error" role="alert">{error} {upload && pending(upload.status) && <button className="plain" onClick={() => { setError(''); setResume(x => x + 1) }}>重新查询</button>}</div>}
    </div>
  </Dialog>
}
