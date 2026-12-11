import { useEffect, useState } from 'react'
import { ArgusLogoLockup } from './ArgusBrand'
import { Button } from './ui/Button'
import { ServerConnectionPanel } from './ServerConnectionPanel'
import { copyTextCrossPlatform, getServerConfig, setServerConfig, testServerConnection } from '../lib/platform'

import { TERMUX_ORIGIN, openTermuxOrStore, termuxInstalled } from '../lib/termux'
const releaseTag = 'v0.2.10-rc.1'
const checkoutRelease = `git fetch origin tag ${releaseTag} && git checkout --detach refs/tags/${releaseTag}`
const updateBackend = [
  'cd ~/argus-connected',
  checkoutRelease,
  'argus stop',
  'bash install.sh',
  'argus start',
].join(' && ')
const commands = [
  'pkg update && pkg install -y python python-cryptography nodejs-lts git unzip',
  [
    'git clone https://github.com/justachillinguy/ARGUS.git ~/argus-connected',
    `cd ~/argus-connected && ${checkoutRelease} && bash install.sh`,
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

export function TermuxBackendUpdate() {
  return <details>
    <summary>Update the Termux backend to match this release</summary>
    <p>Installing the APK does not update the backend. Run this in Termux to get the investigation changes, then return to ARGUS. If you cloned ARGUS to another directory, substitute that path for <code>~/argus-connected</code>. Export important cases first.</p>
    <Command command={updateBackend} />
  </details>
}

function TermuxAction() {
  const [installed, setInstalled] = useState<boolean | undefined>()
  const [unavailable, setUnavailable] = useState(false)
  useEffect(() => {
    let active = true
    const refresh = () => void termuxInstalled().then((result) => { if (active) setInstalled(result) })
    refresh()
    window.addEventListener('argus-native-resume', refresh)
    window.addEventListener('focus', refresh)
    return () => {
      active = false
      window.removeEventListener('argus-native-resume', refresh)
      window.removeEventListener('focus', refresh)
    }
  }, [])

  return <>
    <Button onClick={async () => setUnavailable(!(await openTermuxOrStore()))}>
      {installed === false ? 'Install Termux from Google Play' : installed === true ? 'Open Termux' : 'Open or install Termux'}
    </Button>
    {unavailable && <p role="status">Could not open Termux. Use the official installation link below.</p>}
    {' '}<a href="https://github.com/termux/termux-app#installation" target="_blank" rel="noreferrer">Official install options</a>
  </>
}

export function TermuxReconnectNotice() {
  return <aside aria-label="Termux connection" className="card"
    style={{ position: 'fixed', insetInline: 12, bottom: 'calc(12px + env(safe-area-inset-bottom))',
      maxWidth: 620, marginInline: 'auto', zIndex: 95, padding: 14, display: 'grid', gap: 8 }}>
    <div role="alert"><strong>Connection to Termux lost</strong><br />
      Open Termux and run <code>argus start</code> again. Return here when ARGUS is ready.</div>
    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center' }}>
      <TermuxAction />
      <Button onClick={() => window.dispatchEvent(new Event('argus-termux-retry'))}>Check again</Button>
    </div>
  </aside>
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
        <li><TermuxAction /><p>Open the Termux shell directly. If Google Play is unavailable or incompatible, use the official F-Droid build. Don’t use Ubuntu, PRoot, or root.</p></li>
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
