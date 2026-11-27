import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import LoginPage from './LoginPage'
afterEach(() => { cleanup(); vi.unstubAllGlobals() })
it('keeps credentials editable and exposes failed login without pretending success', async () => {
  vi.stubGlobal('fetch', async () => new Response(JSON.stringify({ message: '用户名或密码不正确' }), { status: 401 }))
  const signedIn = vi.fn()
  render(<LoginPage onSignedIn={signedIn}/>)
  fireEvent.change(screen.getByLabelText('账号'), { target: { value: 'operator' } })
  fireEvent.change(screen.getByLabelText('密码'), { target: { value: 'wrong' } })
  fireEvent.submit(screen.getByRole('button', { name: '进入工作台' }).closest('form')!)
  await waitFor(() => expect(screen.getByRole('alert').textContent).toContain('用户名或密码不正确'))
  expect((screen.getByLabelText('账号') as HTMLInputElement).value).toBe('operator')
  expect((screen.getByRole('button', { name: '进入工作台' }) as HTMLButtonElement).disabled).toBe(false)
  expect(signedIn).not.toHaveBeenCalled()
})
