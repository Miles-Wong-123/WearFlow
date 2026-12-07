import { useEffect, useState } from 'react'
import { LoaderCircle } from 'lucide-react'

export function WaitStatus({ title, started, note }: { title: string; started?: string; note: string }) {
  const [now, setNow] = useState(Date.now)
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [])
  const seconds = started ? Math.max(0, Math.floor((now - Date.parse(started)) / 1000)) : NaN
  return <div className="wait-status">
    <div className="wait-title"><LoaderCircle size={16} className="spin" aria-hidden="true"/>
      <strong role="status">{title}</strong>
      {Number.isFinite(seconds) && <small>已等待 {seconds} 秒</small>}
    </div>
    <p>{note}</p>
  </div>
}
