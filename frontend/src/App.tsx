import { useCallback, useEffect, useRef, useState } from 'react'
import { Check, Clock3, Download, Footprints, History, Image as ImageIcon, Images, Layers2, LoaderCircle, Plus, Shirt, Sparkles, UserRound, X } from 'lucide-react'
import { compatible, type Audience, categories, message, pending, post, request, slots, statusText, type Category, type Garment, type Job, type Model, type Outfit } from './api'
import AudienceSelect from './AudienceSelect'
import { PreviewLayer, portraitMask, previewKey } from './PreviewLayers'
import { WaitStatus } from './WaitStatus'
import { Dialog } from './Dialog'
import UploadDialog from './UploadDialog'
import './style.css'

const slotIcons = { top: Shirt, bottom: Layers2, shoes: Footprints }

function mergeJobs(current: Job[], incoming: Job[]) {
  const byId = new Map(current.map(row => [row.id, row]))
  for (const row of incoming) {
    const previous = byId.get(row.id)
    if (previous && !pending(previous.status) && pending(row.status)) continue
    if (previous?.status === 'processing' && row.status === 'queued') continue
    byId.set(row.id, row)
  }
  return Array.from(byId.values()).sort((a, b) => b.created_at.localeCompare(a.created_at))
}

function useCatalog<T>(path: string) {
  const [rows, setRows] = useState<T[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [version, setVersion] = useState(0)
  useEffect(() => {
    let active = true
    setLoading(true)
    setError('')
    request<T[]>(path).then(data => { if (active) setRows(data) })
      .catch(err => { if (active) setError(message(err)) })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [path, version])
  return { rows, setRows, loading, error, refresh: () => setVersion(prev => prev + 1) }
}

function DownloadLink({ job }: { job: Job }) {
  if (!job.result_url) return null
  return <a className="download" href={job.download_url || job.result_url} download aria-label="下载图片"><Download size={15}/>下载图片</a>
}

function Empty({ icon: Icon, title, children }: { icon: typeof Shirt; title: string; children?: React.ReactNode }) {
  return <div className="empty"><Icon size={26} strokeWidth={1.4}/><strong>{title}</strong>{children && <div>{children}</div>}</div>
}

function LoadError({ error, retry }: { error: string; retry: () => void }) {
  return <div className="error" role="alert">{error} <button className="plain" onClick={retry}>重新加载</button></div>
}

export default function App({ username, onLogout }: { username?: string; onLogout?: () => void } = {}) {
  const models = useCatalog<Model>('/models')
  const wardrobe = useCatalog<Garment>('/garments')
  useEffect(() => {
    for (const item of wardrobe.rows) {
      for (const url of Object.values(item.previews ?? {})) {
        const image = new window.Image()
        image.src = url
      }
    }
  }, [wardrobe.rows])
  const [editingAudience, setEditingAudience] = useState('')
  const [wardrobeNotice, setWardrobeNotice] = useState('')
  const [audienceError, setAudienceError] = useState('')
  const [modelId, setModelId] = useState('')
  const [chosenItems, setItems] = useState<Outfit>({})
  const [category, setCategory] = useState<Category>('top')
  const [jobs, setJobs] = useState<Job[]>([])
  const [activeId, setActiveId] = useState('')
  const [busy, setBusy] = useState(false)
  const [submitError, setSubmitError] = useState('')
  const [historyError, setHistoryError] = useState('')
  const [historyLoading, setHistoryLoading] = useState(true)
  const [historyOpen, setHistoryOpen] = useState(false)
  const [expandedJob, setExpandedJob] = useState('')
  const [uploadOpen, setUploadOpen] = useState(false)
  const epoch = useRef(0)
  const submission = useRef<{ key: string; sending: boolean } | null>(null)
  const selectedModel = models.rows.find(row => row.id === modelId) ?? models.rows[0]
  const items = permittedItems(selectedModel?.id ?? '', chosenItems)
  const current = jobs.find(row => row.id === activeId && row.model_id === selectedModel?.id && slots.every(slot => row.items[slot] === items[slot]))
  const hasSelection = Object.values(items).some(Boolean)
  const available = wardrobe.rows.filter(row => compatible(selectedModel?.id, row))
  const visibleGarments = available.filter(row => row.category === category)
  const result = current?.status === 'succeeded' ? current.result_url : undefined
  const isWorking = busy || !!(current && pending(current.status))
  const needsRetry = current?.status === 'failed' || current?.status === 'uncertain'
  const hasPending = jobs.some(row => pending(row.status))
  const refreshHistory = useCallback(async () => {
    try {
      const rows = await request<Job[]>('/tryons')
      setJobs(prev => mergeJobs(prev, rows))
      setHistoryError('')
    } catch (err) {
      setHistoryError(message(err))
    } finally {
      setHistoryLoading(false)
    }
  }, [])
  useEffect(() => { void refreshHistory() }, [refreshHistory, historyOpen])
  useEffect(() => {
    if (!hasPending) return
    const timer = setInterval(() => void refreshHistory(), 2200)
    return () => clearInterval(timer)
  }, [hasPending, refreshHistory])

  function resetPreview() {
    epoch.current++
    submission.current = null
    setActiveId('')
    setBusy(false)
    setSubmitError('')
  }

  function toggleItem(row: Garment) {
    resetPreview()
    setItems(prev => {
      const next = { ...prev }
      if (next[row.category] === row.id) delete next[row.category]
      else next[row.category] = row.id
      return next
    })
  }

  async function generate() {
    if (!selectedModel || !hasSelection || submission.current?.sending || isWorking) return
    const version = epoch.current
    const key = submission.current?.key || crypto.randomUUID()
    submission.current = { key, sending: true }
    setBusy(true)
    setSubmitError('')
    try {
      const row = needsRetry && current
        ? await request<Job>('/tryons/' + current.id + '/retry', post({ operation_key: key }))
        : await request<Job>('/tryons', post({ model_id: selectedModel.id, items, operation_key: key }))
      setJobs(prev => mergeJobs(prev, [row]))
      if (epoch.current === version) {
        setActiveId(row.id)
        submission.current = null
      }
    } catch (err) {
      if (epoch.current === version) {
        submission.current = { key, sending: false }
        setSubmitError(message(err))
      }
    } finally {
      if (epoch.current === version) setBusy(false)
    }
  }

  function permittedItems(model: string, outfit: Outfit) {
    const next: Outfit = {}
    for (const slot of slots) {
      const garment = wardrobe.rows.find(row => row.id === outfit[slot])
      if (garment && compatible(model, garment)) next[slot] = garment.id
    }
    return next
  }

  async function changeAudience(row: Garment, audience: Audience) {
    setEditingAudience(row.id)
    setAudienceError('')
    try {
      await request('/garments/' + row.id, { ...post({ audience }), method: 'PATCH' })
      wardrobe.setRows(rows => rows.map(g => g.id === row.id ? { ...g, audience } : g))
    } catch (err) {
      setAudienceError(message(err))
    } finally {
      setEditingAudience('')
    }
  }

  function loadOutfit(row: Job) {
    resetPreview()
    setModelId(row.model_id)
    const allowed = permittedItems(row.model_id, row.items)
    setItems(allowed)
    if (Object.keys(allowed).length === Object.keys(row.items).length) setActiveId(row.id)
    setHistoryOpen(false)
  }

  function saveClothes(rows: Garment[]) {
    const hidden = rows.filter(row => !compatible(selectedModel?.id, row)).length
    setWardrobeNotice(hidden ? `已保存，其中 ${hidden} 件适用于另一位模特，切换模特即可查看。` : '')
    wardrobe.setRows(prev => [...rows, ...prev.filter(item => !rows.some(saved => saved.id === item.id))])
    wardrobe.refresh()
    if (rows[0]) setCategory(rows[0].category)
  }

  const selectedGarments = [...slots].reverse().flatMap(slot => {
    const garment = wardrobe.rows.find(row => row.id === items[slot])
    return garment ? [garment] : []
  })
  const title = result ? '试穿效果' : hasSelection ? '快速预览' : '模特参考照'
  return <>
    <header className="masthead">
      <div className="shell masthead-inner">
        <a href="#workspace" className="brand" aria-label="AI 搭，上爱搭 试衣间"><span>AI 搭，上爱搭</span></a>
        <div className="account-actions"><button className="history-button" onClick={() => { setExpandedJob(''); setHistoryOpen(true) }}><History size={17}/>试穿历史</button>
          {onLogout && <button className="plain" onClick={onLogout}>退出登录</button>}</div>
      </div>
    </header>
    <main className="shell" id="workspace">
      <div className="page-head"><h1>虚拟试衣间</h1><p>选一位模特，搭配衣橱里的单品。</p></div>
      <div className="workspace">
        <section className="panel models" aria-labelledby="models-title">
          <div className="section-head"><h2 id="models-title">模特</h2><span className="count">{models.rows.length} 位</span></div>
          {models.error ? <LoadError error={models.error} retry={models.refresh}/> : models.loading ? <p className="helper">正在读取模特…</p> : !models.rows.length
            ? <Empty icon={UserRound} title="尚无模特"><p>按 README 的步骤导入青年男性和青年女性的全身参考照。</p><button className="plain" onClick={models.refresh}>刷新模特</button></Empty>
            : <div className="model-grid">{models.rows.map(row =>
              <button key={row.id} className="model-card" aria-label={row.name} aria-pressed={selectedModel?.id === row.id} onClick={() => {
                if (selectedModel?.id !== row.id) { resetPreview(); setWardrobeNotice(''); setItems(permittedItems(row.id, items)); setModelId(row.id) }
              }}>
                <span className="model-photo"><img src={row.thumbnail_url || row.image_url} alt=""/>{selectedModel?.id === row.id && <span className="check"><Check size={11} strokeWidth={3}/></span>}</span>
                <span>{row.name}</span>
              </button>)}</div>}
        </section>
        <section className="panel fitting" aria-labelledby="preview-title">
          <div className="section-head"><h2 id="preview-title">试穿预览</h2>{selectedModel && <span className="model-name"><UserRound size={14}/>{selectedModel.name}</span>}</div>
          <div className="preview">
            {selectedModel ? <>
              <img className="full-photo" style={result ? undefined : portraitMask(selectedModel, selectedGarments)} src={result || selectedModel.image_url} alt={result ? selectedModel.name + '试穿效果' : selectedModel.name + '全身参考照'}/>
              {!result && selectedGarments.map(garment =>
                <PreviewLayer key={previewKey(selectedModel, garment)} model={selectedModel} garment={garment} outfit={selectedGarments}/>)}
              <span className="preview-label"><span className="live-dot"/>{title}</span>
            </> : <div className="stage-empty"><div className="mirror"><UserRound size={34} strokeWidth={1.2}/></div><strong>{models.loading ? '正在读取参考照' : '等待模特参考照'}</strong></div>}
            {isWorking && <div className="generating"><WaitStatus
              title={busy ? '正在提交搭配' : current?.status === 'queued' ? '等待开始试穿' : '正在生成试穿图'}
              started={current?.created_at} note="可以继续挑衣服，完成后在「试穿历史」查看。"/></div>}
          </div>
          <div className="outfit">
            <div className="section-head small"><h3>当前搭配</h3>{result && current && <DownloadLink job={current}/>}</div>
            <div className="outfit-slots">{slots.map(slot => {
              const row = wardrobe.rows.find(g => g.id === items[slot])
              const Icon = slotIcons[slot]
              return <div className={'outfit-slot' + (row ? ' filled' : '')} key={slot}>
                {row ? <img src={row.image_url} alt=""/> : <Icon size={18} strokeWidth={1.6}/>}
                <span><small>{categories[slot]}</small><strong title={row?.name}>{row?.name || '原穿着'}</strong></span>
                {row && <button aria-label={'移除' + categories[slot]} onClick={() => toggleItem(row)}><X size={13}/></button>}
              </div>
            })}</div>
            {needsRetry && current && <div className="error" role="alert"><strong>{statusText[current.status]}</strong><p>{current.error || '任务未能完成，可以重新试穿。'}</p></div>}
            {submitError && <div className="error" role="alert">{submitError}</div>}
            {current && pending(current.status) && historyError && <LoadError error={historyError} retry={() => void refreshHistory()}/>}
            <button className="primary generate" onClick={() => void generate()} disabled={!selectedModel || !hasSelection || isWorking}>
              {isWorking ? <LoaderCircle size={17} className="spin"/> : <Sparkles size={17}/>}
              {isWorking ? '处理中' : submitError ? '重新提交' : needsRetry ? '重试生成' : '生成试穿'}
            </button>
            {!hasSelection && <p className="hint">至少选择一件衣物即可生成试穿。</p>}
          </div>
        </section>
        <section className="panel wardrobe" aria-labelledby="wardrobe-title">
          <div className="section-head"><h2 id="wardrobe-title">{username ? username + '的衣橱' : '我的衣橱'}</h2><span className="count">{available.length} 件</span></div>
          {wardrobeNotice && <p className="helper" role="status">{wardrobeNotice}</p>}
          {audienceError && <div className="error" role="alert">{audienceError}</div>}
          <div className="wardrobe-controls"><button className="upload-button" onClick={() => setUploadOpen(true)}><Plus size={16}/>上传衣物</button></div>
          <div className="categories" aria-label="衣物类别">{slots.map(slot =>
            <button key={slot} aria-pressed={category === slot} onClick={() => setCategory(slot)}>{categories[slot]}</button>)}</div>
          {wardrobe.error ? <LoadError error={wardrobe.error} retry={wardrobe.refresh}/> : wardrobe.loading ? <p className="helper">正在读取衣橱…</p> : !visibleGarments.length
            ? <Empty icon={slotIcons[category]} title={'还没有' + categories[category]}><p>上传衣物照片后，即可在这里挑选。</p></Empty>
            : <div className="garments">{visibleGarments.map(row => {
              const tags = [row.color, row.pattern, row.material].filter(tag => tag && !row.name.includes(tag))
              return <div className="garment-entry" key={row.id}>
                <button className="garment-card" aria-label={row.name} aria-pressed={items[row.category] === row.id} onClick={() => toggleItem(row)}>
                  <span className="garment-photo"><img src={row.image_url} alt=""/>{items[row.category] === row.id && <span className="check"><Check size={12} strokeWidth={3}/></span>}</span>
                  <strong>{row.name}</strong>{tags.length > 0 && <small>{tags.join(' · ')}</small>}
                </button>
                {!row.previews && <AudienceSelect value={row.audience ?? 'unisex'} label={row.name + '：适用模特'} disabled={!!editingAudience}
                  onChange={audience => void changeAudience(row, audience)}/>}
                {row.original_url && <a className="source-link" href={row.original_url} target="_blank" rel="noopener noreferrer" aria-label={row.name + '：查看原图'}>查看原图</a>}
              </div>
            })}</div>}
        </section>
      </div>
    </main>
    <UploadDialog modelId={selectedModel?.id} open={uploadOpen} onClose={() => setUploadOpen(false)} onSave={saveClothes}/>
    <Dialog open={historyOpen} title="试穿历史" closeLabel="关闭历史" onClose={() => setHistoryOpen(false)}>
      <div className="dialog-content">
        {historyError && <LoadError error={historyError} retry={() => void refreshHistory()}/>}
        {!jobs.length && !historyError && <Empty icon={Images} title={historyLoading ? '正在读取历史' : '暂无试穿记录'}>{!historyLoading && '生成的搭配会保存在这里。'}</Empty>}
        {jobs.map(row => {
          const model = models.rows.find(m => m.id === row.model_id)
          const date = new Date(row.created_at)
          const detail = slots.filter(slot => row.items[slot]).map(slot => wardrobe.rows.find(g => g.id === row.items[slot])?.name || categories[slot])
          return <article className="history-item" key={row.id}>
            <div className="history-main">
              <div className="history-thumb">{row.result_url || row.model_url || model?.image_url ? <img src={row.result_url || row.model_url || model?.image_url} alt=""/> : <ImageIcon size={20}/>}</div>
              <div className="history-details"><strong>{row.model_name || model?.name || '模特'}<span>{statusText[row.status]}</span></strong><p>{detail.join(' · ')}</p><small><Clock3 size={12}/>{Number.isNaN(date.valueOf()) ? row.created_at : date.toLocaleString('zh-CN', { dateStyle: 'short', timeStyle: 'short' })}</small></div>
            </div>
            {row.error && <p className="error">{row.error}</p>}
            <div className="history-actions">
              {row.result_url && <><button className="plain" aria-expanded={expandedJob === row.id} onClick={() => setExpandedJob(expandedJob === row.id ? '' : row.id)}>{expandedJob === row.id ? '收起图片' : '查看图片'}</button><DownloadLink job={row}/></>}
              {model && <button className="plain" onClick={() => loadOutfit(row)}>载入搭配</button>}
            </div>
            {expandedJob === row.id && row.result_url && <img className="history-image" src={row.result_url} alt={'历史试穿：' + (row.model_name || model?.name || '模特')}/>}
          </article>
        })}
      </div>
    </Dialog>
  </>
}
