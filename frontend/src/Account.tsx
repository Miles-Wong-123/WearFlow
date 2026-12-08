import { useEffect, useState, type FormEvent } from 'react'
import App from './App'
import { message, post, request } from './api'

type Account = { email: string; username: string }
type Mode = 'login' | 'register' | 'reset'

function AccountForm({ onLogin }: { onLogin: (user: Account) => void }) {
  const [mode, setMode] = useState<Mode>('login')
  const login = mode === 'login'
  const reset = mode === 'reset'
  const [email, setEmail] = useState('')
  const [username, setUsername] = useState('')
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

  function switchMode(next: Mode) {
    setMode(next)
    setUsername('')
    setCooldown(0)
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
      if (!login) {
        const credentials = { email, password, code }
        if (reset) await request('/auth/reset-password', post(credentials))
        else await request('/auth/register', post({ ...credentials, username: username.trim() }))
        switchMode('login')
        setNotice(reset ? '密码已重置，请用新密码登录。' : '注册成功，请用邮箱和密码登录。')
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
      await request(reset ? '/auth/reset-code' : '/auth/code', post({ email }))
      setCooldown(60)
      setNotice(reset ? '若邮箱已注册，将收到重置验证码，10 分钟内有效。' : '验证码已发送，10 分钟内有效。')
    } catch (err) { setError(message(err)) }
    finally { setBusy(false) }
  }

  return <main className="account-page">
    <section className="panel account-card" aria-labelledby="brand-title">
      <h1 className="brand" id="brand-title">AI 搭，上爱搭</h1>
      {!login && <h2>{reset ? '重置密码' : '注册账号'}</h2>}
      <form onSubmit={submit}>
        <label>邮箱<input type="email" required autoComplete={login ? 'username' : 'email'} maxLength={254} value={email}
          disabled={busy} onChange={e => setEmail(e.target.value)} /></label>
        {mode === 'register' && <label>用户名（选填）<input type="text" autoComplete="nickname" maxLength={32}
          placeholder="留空将自动生成，如「用户1」" value={username}
          disabled={busy} onChange={e => setUsername(e.target.value)} /></label>}
        <label>{reset ? '新密码' : '密码'}<input type="password" required autoComplete={login ? 'current-password' : 'new-password'}
          minLength={login ? 1 : 8} maxLength={128} placeholder={login ? undefined : '至少 8 个字符'}
          disabled={busy} value={password} onChange={e => setPassword(e.target.value)} /></label>
        {!login && <div className="code-row">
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
        <button className="primary" disabled={busy}>{login ? '登录' : reset ? '重置密码' : '注册'}</button>
      </form>
      <div className="account-links">
        {login ? <>
          <p>没有账号？<button disabled={busy} onClick={() => switchMode('register')}>立即注册</button></p>
          <p>忘记密码？<button disabled={busy} onClick={() => switchMode('reset')}>通过邮箱重置密码</button></p>
        </> : <button disabled={busy} onClick={() => switchMode('login')}>返回登录</button>}
      </div>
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
  return <>{failure && <p role="alert">{failure}</p>}<App username={user.username} onLogout={logout}/></>
}
