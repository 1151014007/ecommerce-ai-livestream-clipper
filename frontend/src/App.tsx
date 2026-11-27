import { useEffect, useState } from 'react'
import LoginPage from './pages/LoginPage'
import { api, post } from './lib/http'
import type { User } from './lib/http'

export default function App() {
  const [user, setUser] = useState<User | null>(null), [ready, setReady] = useState(false)
  useEffect(() => {
    const controller = new AbortController(), expired = () => setUser(null)
    window.addEventListener('auth:expired', expired)
    api<User>('/auth/me', { signal: controller.signal }).then(setUser).catch(() => {}).finally(() => setReady(true))
    return () => { controller.abort(); window.removeEventListener('auth:expired', expired) }
  }, [])
  if (!ready) return <div className="app-loading">正在打开工作台…</div>
  if (!user) return <LoginPage onSignedIn={setUser}/>
  return <main className="account-view"><h1>Clip Studio</h1><p>{user.username}</p>
    <button className="button" onClick={() => post('/auth/logout', {}).then(() => setUser(null))}>退出登录</button></main>
}
