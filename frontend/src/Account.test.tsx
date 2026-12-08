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
    if (url.endsWith('/register')) {
      expect(JSON.parse(String(init.body)).username).toBe('夏禾')
      registered = true
      return reply({ email: 'a@example.com', username: '夏禾' }, 201)
    }
    if (url.endsWith('/login')) return registered ? reply({ email: 'a@example.com', username: '夏禾' }) : reply({ detail: '用户不存在' }, 401)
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
  fireEvent.click(screen.getByRole('button', { name: '立即注册' }))
  fireEvent.click(screen.getByRole('button', { name: '发送验证码' }))
  await screen.findByText('验证码已发送，10 分钟内有效。')
  await fill('密码', 'test-password')
  await fill('用户名（选填）', '夏禾')
  await fill('邮箱验证码', '123456')
  fireEvent.click(screen.getByRole('button', { name: '注册' }))
  await screen.findByText('注册成功，请用邮箱和密码登录。')
  await fill('密码', 'test-password')
  fireEvent.click(screen.getByRole('button', { name: '登录' }))
  await screen.findByRole('heading', { name: '夏禾的衣橱' })
  fireEvent.click(await screen.findByRole('button', { name: '退出登录' }))
  expect(await screen.findByRole('button', { name: '立即注册' })).toBeTruthy()
})

test('opens email recovery from below the login form and returns to login after reset', async () => {
  const fetcher = vi.fn(async (url: string) => url.endsWith('/session')
    ? new Response('{}', { status: 401 }) : new Response('{}'))
  vi.stubGlobal('fetch', fetcher)
  render(<AccountPage/>)
  const username = await screen.findByLabelText('邮箱')
  expect(screen.queryByLabelText('邮箱验证码')).toBeNull()
  fireEvent.change(username, { target: { value: 'reader@example.com' } })
  fireEvent.click(screen.getByRole('button', { name: '通过邮箱重置密码' }))
  fireEvent.click(screen.getByRole('button', { name: '发送验证码' }))
  await screen.findByText(/若邮箱已注册/)
  fireEvent.change(screen.getByLabelText('新密码'), { target: { value: 'replacement-password' } })
  fireEvent.change(screen.getByLabelText('邮箱验证码'), { target: { value: '654321' } })
  fireEvent.click(screen.getByRole('button', { name: '重置密码' }))
  await screen.findByText('密码已重置，请用新密码登录。')
  expect(fetcher.mock.calls.map(([url]) => url)).toEqual([
    '/api/v1/auth/session', '/api/v1/auth/reset-code', '/api/v1/auth/reset-password',
  ])
  expect((screen.getByLabelText('密码') as HTMLInputElement).value).toBe('')
})
