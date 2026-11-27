import { useEffect, useState } from 'react'
import LoginPage from './pages/LoginPage'
import { api, post } from './lib/http'
import type { User } from './lib/http'
import SourcesPage from './features/sources/SourcesPage'
import { Clapperboard, LogOut, Video } from 'lucide-react'
import { releaseBindings } from './media/fileBinding'

export default function App() {
  const [user, setUser] = useState<User | null>(null), [ready, setReady] = useState(false)
  useEffect(() => {
    const controller = new AbortController(), expired = () => {releaseBindings();setUser(null)}
    window.addEventListener('auth:expired', expired)
    api<User>('/auth/me', { signal: controller.signal }).then(setUser).catch(() => {}).finally(() => setReady(true))
    return () => { controller.abort(); window.removeEventListener('auth:expired', expired) }
  }, [])
  if (!ready) return <div className="app-loading">正在打开工作台…</div>
  if (!user) return <LoginPage onSignedIn={setUser}/>
  return <main className="app-shell"><aside className="sidebar"><a className="sidebar-brand" href="/"><Clapperboard size={20}/><span>Clip Studio<small>电商直播切片</small></span></a>
    <div className="workspace-switch"><span className="workspace-avatar">C</span><span>我的工作区<small>个人空间</small></span></div>
    <nav><a className="nav-item active" href="/"><Video size={15}/>直播</a></nav><div className="sidebar-bottom"><span className="account-avatar">{user.username[0].toUpperCase()}</span><span>{user.username}</span><button className="icon-button" title="退出登录" onClick={() => post('/auth/logout', {}).then(() => {releaseBindings();setUser(null)})}><LogOut size={14}/></button></div></aside><SourcesPage/></main>
}
