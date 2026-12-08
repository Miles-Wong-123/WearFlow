import { useEffect, useState, type FormEvent } from 'react'
import App from './App'
import { message, post, request } from './api'

type Account = { email: string }

function AccountForm({ onLogin }: { onLogin: (user: Account) => void }) {
  const [registering, setRegistering] = useState(false)
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')
  const [cooldown, setCooldown] = useState(0)

  useEffect(() => {
    if (!cooldown) return
    const timer = setTimeout(() => setCooldown(cooldown - 1), 1000)
    return () => clearTimeout(timer)
  }, [cooldown])

  function switchMode(next: boolean) {
    setRegistering(next)
    setError('')
    setNotice('')
    setCode('')
    setPassword('')
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setError('')
    setNotice('')
    try {
      if (registering) {
        await request('/auth/register', post({ email, password, code }))
        switchMode(false)
        setNotice('注册成功，请用邮箱和密码登录。')
      } else {
        onLogin(await request<Account>('/auth/login', post({ email, password })))
      }
    } catch (err) { setError(message(err)) }
    finally { setBusy(false) }
  }

  async function sendCode() {
    setBusy(true)
    setError('')
    setNotice('')
    try {
      await request('/auth/code', post({ email }))
      setCooldown(60)
      setNotice('验证码已发送，10 分钟内有效。')
    } catch (err) { setError(message(err)) }
    finally { setBusy(false) }
  }

  return <main className="account-page">
    <section className="panel account-card" aria-labelledby="brand-title">
      <h1 className="brand" id="brand-title">AI 搭，上爱搭</h1>
      <div className="mode-picker">
        <button disabled={busy} aria-pressed={!registering} onClick={() => switchMode(false)}>邮箱登录</button>
        <button disabled={busy} aria-pressed={registering} onClick={() => switchMode(true)}>注册账号</button>
      </div>
      <form onSubmit={submit}>
        <label>邮箱<input type="email" required autoComplete="email" maxLength={254} value={email}
          disabled={busy} onChange={e => setEmail(e.target.value)} /></label>
        <label>密码<input type="password" required autoComplete={registering ? 'new-password' : 'current-password'}
          minLength={registering ? 8 : 1} maxLength={128} placeholder={registering ? '至少 8 个字符' : undefined}
          disabled={busy} value={password} onChange={e => setPassword(e.target.value)} /></label>
        {registering && <div className="code-row">
          <label>邮箱验证码<input required inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}"
            maxLength={6} value={code} disabled={busy} onChange={e => setCode(e.target.value)} /></label>
          <button type="button" className="secondary" disabled={busy || cooldown > 0 || !email.trim()}
            onClick={e => {
              const input = e.currentTarget.form?.querySelector<HTMLInputElement>('input[type=email]')
              if (input?.reportValidity()) void sendCode()
            }}>{cooldown ? cooldown + ' 秒后重发' : '发送验证码'}</button>
        </div>}
        {notice && <p role="status" className="helper">{notice}</p>}
        {error && <p role="alert" className="account-error">{error}</p>}
        <button className="primary" disabled={busy}>{registering ? '注册' : '登录'}</button>
      </form>
    </section>
  </main>
}

export default function AccountPage() {
  const [user, setUser] = useState<Account | null>()
  const [failure, setFailure] = useState('')
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    let active = true
    const expired = () => { setFailure(''); setUser(null) }
    window.addEventListener('aida:expired', expired)
    request<Account>('/auth/session').then(account => { if (active) setUser(account) })
      .catch(err => { if (active && err.status !== 401) setFailure(message(err)) })
    return () => { active = false; window.removeEventListener('aida:expired', expired) }
  }, [attempt])

  async function logout() {
    try { await request('/auth/logout', post({})); setUser(null); setFailure('') }
    catch (err) { if (err instanceof Error && 'status' in err && err.status === 401) setUser(null)
      else setFailure(message(err)) }
  }
  if (user === undefined) return <main className="account-page"><div role="status">{failure || '正在查看登录状态…'}
    {failure && <button className="secondary" onClick={() => { setFailure(''); setAttempt(n => n + 1) }}>重试</button>}</div></main>
  if (!user) return <AccountForm onLogin={setUser}/>
  return <>{failure && <p role="alert">{failure}</p>}<App onLogout={logout}/></>
}
