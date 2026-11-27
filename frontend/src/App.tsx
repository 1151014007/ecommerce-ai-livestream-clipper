import { useEffect, useState } from 'react'
import LoginPage from './pages/LoginPage'
import { api, post } from './lib/http'
import type { User } from './lib/http'
import {BrowserRouter} from 'react-router-dom'
import AppRail from './components/AppRail'
import WorkspaceRoutes from './router'
import DialogFocus from './components/DialogFocus'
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
  return <BrowserRouter><main className="app-shell"><AppRail user={user} onSignOut={()=>void post('/auth/logout',{}).then(()=>{sessionStorage.clear();releaseBindings();setUser(null)})}/><WorkspaceRoutes/><DialogFocus/></main></BrowserRouter>
}
