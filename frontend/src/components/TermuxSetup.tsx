import { useState } from 'react'
import { ArgusLogoLockup } from './ArgusBrand'
import { Button } from './ui/Button'
import { ServerConnectionPanel } from './ServerConnectionPanel'
import { copyTextCrossPlatform, getServerConfig, setServerConfig, testServerConnection } from '../lib/platform'

export const TERMUX_ORIGIN = 'http://127.0.0.1:8000'
const commands = [
  'pkg update && pkg install -y python python-cryptography nodejs-lts git unzip',
  [
    'git clone https://github.com/justachillinguy/ARGUS.git ~/argus-connected',
    'cd ~/argus-connected && git checkout --detach b4bb943f248a6f49d6545f68b6f594adedcbc441 && bash install.sh',
  ].join('\n'),
  'argus start\nargus status',
]

function Command({ command }: { command: string }) {
  const [message, setMessage] = useState('')
  return <>
    <pre style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', fontSize: '0.8rem' }}>{command}</pre>
    <Button onClick={async () => setMessage(await copyTextCrossPlatform(command) ? 'Copied' : 'Select and copy the command above')}>Copy command</Button>
    <span role="status">{message}</span>
  </>
}

export function TermuxSetup({ onConnected }: { onConnected: () => void }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function connect() {
    setError('')
    setBusy(true)
    try {
      const result = await testServerConnection(TERMUX_ORIGIN, true, true)
      if (!result.ok) {
        setError('ARGUS did not respond at 127.0.0.1:8000. In Termux, run argus start and argus status. If it still fails, run argus doctor.')
        return
      }
      setServerConfig({ mode: 'server', serverUrl: TERMUX_ORIGIN, allowInsecureLan: false })
      if (getServerConfig().serverUrl !== TERMUX_ORIGIN) {
        setError('Could not save your local connection. Check available app storage and try again.')
        return
      }
      onConnected()
    } catch {
      setError('Could not reach ARGUS. Check argus status in Termux and try again.')
    } finally {
      setBusy(false)
    }
  }

  return <main className="boot-screen" style={{ minHeight: '100dvh', height: 'auto', padding: '22px 14px' }}>
    <div className="boot-error-card" style={{ maxWidth: 620, textAlign: 'left' }}>
      <ArgusLogoLockup size="lg" subtitle="CONNECTED ANDROID" />
      <h1>Set up ARGUS in Termux</h1>
      <p>The app connects to a server on this phone. It won’t install or run any commands automatically.</p>
      <ol style={{ display: 'grid', gap: 14, paddingInlineStart: 22 }}>
        <li><a href="https://github.com/termux/termux-app#installation" target="_blank" rel="noreferrer">Install Termux from an official source</a>. Open the Termux shell directly. Don’t use Ubuntu, PRoot, or root.</li>
        <li><strong>Install the dependencies.</strong><Command command={commands[0]} /></li>
        <li><strong>Install the ARGUS server.</strong> Paste each line in order and wait for it to finish. If you already have this checkout, skip the clone line. Your backend data is stored separately.<Command command={commands[1]} /></li>
        <li><strong>Start ARGUS.</strong> When it reports ready, keep Termux open in the background and return here.<Command command={commands[2]} /></li>
      </ol>
      <Button disabled={busy} onClick={() => void connect()}>{busy ? 'Checking…' : 'Check connection and open ARGUS'}</Button>
      {error && <p role="alert">{error}</p>}
      <p>If Android stops Termux later, reopen it and run <code>argus start</code> again. App accounts and cases belong to the server you connect to.</p>
      <details>
        <summary>Already have an ARGUS server?</summary>
        <ServerConnectionPanel compact onChanged={onConnected} />
      </details>
      <p><a href="https://github.com/justachillinguy/ARGUS/blob/main/docs/TERMUX.md" target="_blank" rel="noreferrer">Termux troubleshooting guide</a></p>
    </div>
  </main>
}
