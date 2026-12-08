// @vitest-environment jsdom
import { afterEach, expect, test, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import AccountPage from './Account'

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

test('offers email registration after an unknown account and opens the wardrobe after login', async () => {
  let registered = false
  const fetcher = vi.fn(async (url: string, init: RequestInit) => {
    const reply = (value: unknown, status = 200) => new Response(JSON.stringify(value), { status })
    if (url.endsWith('/session')) return reply({ detail: '请登录' }, 401)
    if (init.method === 'POST') expect(new Headers(init.headers).get('X-Aida-Request')).toBe('1')
    if (url.endsWith('/code')) return reply({ sent: true })
    if (url.endsWith('/register')) { registered = true; return reply({ email: 'a@example.com' }, 201) }
    if (url.endsWith('/login')) return registered ? reply({ email: 'a@example.com' }) : reply({ detail: '用户不存在' }, 401)
    if (url.endsWith('/logout')) return reply({ ok: true })
    return reply([])
  })
  vi.stubGlobal('fetch', fetcher)
  render(<AccountPage/>)
  const fill = async (label: string, value: string) =>
    fireEvent.change(await screen.findByLabelText(label), { target: { value } })
  await fill('邮箱', 'a@example.com')
  await fill('密码', 'test-password')
  fireEvent.click(screen.getByRole('button', { name: '登录' }))
  expect(await screen.findByRole('alert')).toHaveProperty('textContent', '用户不存在')
  fireEvent.click(screen.getByRole('button', { name: '注册账号' }))
  fireEvent.click(screen.getByRole('button', { name: '发送验证码' }))
  await screen.findByText('验证码已发送，10 分钟内有效。')
  await fill('密码', 'test-password')
  await fill('邮箱验证码', '123456')
  fireEvent.click(screen.getByRole('button', { name: '注册' }))
  await screen.findByText('注册成功，请用邮箱和密码登录。')
  await fill('密码', 'test-password')
  fireEvent.click(screen.getByRole('button', { name: '登录' }))
  fireEvent.click(await screen.findByRole('button', { name: '退出登录' }))
  expect(await screen.findByRole('button', { name: '注册账号' })).toBeTruthy()
})
