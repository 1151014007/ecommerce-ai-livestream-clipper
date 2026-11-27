import { useState } from 'react'
import type { FormEvent } from 'react'
import { ArrowRight, Aperture, LockKeyhole } from 'lucide-react'
import { post } from '../lib/http'
import type { User } from '../lib/http'

export default function LoginPage({ onSignedIn }: { onSignedIn: (user: User) => void }) {
  const [username, setUsername] = useState(''), [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false), [error, setError] = useState('')
  async function login(e: FormEvent) {
    e.preventDefault(); setError(''); setBusy(true)
    try { onSignedIn(await post<User>('/auth/login', { username, password })) }
    catch (e) { setError(e instanceof Error ? e.message : '登录未完成') }
    finally { setBusy(false) }
  }
  return <div className="login-page"><a className="login-brand" href="/"><Aperture size={25}/><span>Clip Studio</span></a>
    <main className="login-panel"><div className="login-symbol"><Aperture size={30} strokeWidth={1.4}/></div>
      <h1>回到你的剪辑工作台</h1><p>从一场直播，找到值得留下的片刻。</p>
      <form onSubmit={login}><label>账号<input autoComplete="username" required value={username} onChange={e => setUsername(e.target.value)}/></label>
        <label>密码<input type="password" autoComplete="current-password" required value={password} onChange={e => setPassword(e.target.value)}/></label>
        {error && <p role="alert" className="error-message">{error}</p>}
        <button className="button primary" disabled={busy}>{busy ? '正在登录…' : '进入工作台'}<ArrowRight size={16}/></button>
      </form><div className="login-note"><LockKeyhole size={13}/> 私有内容，仅对你的账号可见</div>
    </main><footer>CLIP STUDIO <span>回放 · 讲解 · 成片</span></footer></div>
}
