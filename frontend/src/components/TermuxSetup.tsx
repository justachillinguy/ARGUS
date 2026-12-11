import { useEffect, useState } from 'react'
import { ArgusLogoLockup } from './ArgusBrand'
import { Button } from './ui/Button'
import { ServerConnectionPanel } from './ServerConnectionPanel'
import { copyTextCrossPlatform, getServerConfig, setServerConfig, testServerConnection } from '../lib/platform'

import { TERMUX_ORIGIN, openTermuxOrStore, termuxInstalled } from '../lib/termux'
const buildCommit = import.meta.env.VITE_BUILD_COMMIT || ''
const buildInstallerSum = import.meta.env.VITE_TERMUX_INSTALLER_SHA256 || ''
const pinnedBuild = /^[0-9a-f]{40}$/.test(buildCommit) && /^[0-9a-f]{64}$/.test(buildInstallerSum)
const installerCommit = pinnedBuild ? buildCommit : 'fef234d8ed8fc3aa04338058779982895ef990c6'
const installerSum = pinnedBuild ? buildInstallerSum : 'c92a6953d39ea332dc3411b335542c55bfbc98e57b8c90e233349dcafa484f0d'
const installerSource = pinnedBuild ? installerCommit.slice(0, 12) : 'v0.2.10-rc.1'
const checkout = '~/argus-connected'
const verifyInstaller = [
  `cd ${checkout}`,
  `git fetch https://github.com/justachillinguy/ARGUS.git ${installerCommit}`,
  `git checkout --detach ${installerCommit}`,
  `test "$(git rev-parse HEAD)" = "${installerCommit}"`,
  `printf '%s  install.sh\\n' '${installerSum}' | sha256sum -c -`,
]
const installCommand = [
  'pkg update',
  'pkg install -y python python-cryptography nodejs-lts git unzip',
  `(test -d ${checkout}/.git || git clone https://github.com/justachillinguy/ARGUS.git ${checkout})`,
  ...verifyInstaller,
  'bash install.sh',
].join(' && ')
const updateBackend = [...verifyInstaller, 'argus stop', 'bash install.sh', 'argus start'].join(' && ')
const steps = ['Welcome to ARGUS', 'Install Termux', 'Install the ARGUS engine', 'Start the engine', 'Connect to ARGUS', 'You’re ready']

function Command({ command }: { command: string }) {
  const [message, setMessage] = useState('')
  return <>
    <pre style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', fontSize: '0.8rem' }}>{command}</pre>
    <Button onClick={async () => setMessage(await copyTextCrossPlatform(command) ? 'Copied' : 'Select and copy the command above')}>Copy command</Button>
    <span role="status">{message}</span>
  </>
}

export function TermuxBackendUpdate() {
  const [reviewing, setReviewing] = useState(false)
  return <>
    <Button variant="secondary" onClick={() => setReviewing(value => !value)} aria-expanded={reviewing}>
      {reviewing ? 'Hide Termux setup' : 'Open Termux setup guide'}
    </Button>
    {reviewing && <TermuxSetup review onConnected={() => setReviewing(false)} />}
    <details>
      <summary>Reinstall the published Termux backend</summary>
      <p>This installs the source from {installerSource}. ARGUS keeps your local database. Use the same checkout directory you used at setup.</p>
      <Command command={updateBackend} />
    </details>
  </>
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
    <a href="https://github.com/termux/termux-app#installation" target="_blank" rel="noreferrer">Official install options</a>
  </>
}

export function TermuxReconnectNotice() {
  const [copied, setCopied] = useState(false)
  return <aside aria-label="Termux connection" className="card termux-reconnect">
    <div role="status"><strong>Connection to Termux lost</strong><br />
      Open Termux and run <code>argus start</code> to reconnect.</div>
    <div className="row-actions">
      <TermuxAction />
      <Button variant="secondary" onClick={async () => setCopied(await copyTextCrossPlatform('argus start'))}>
        {copied ? 'Copied start command' : 'Copy start command'}
      </Button>
      <Button onClick={() => window.dispatchEvent(new Event('argus-termux-retry'))}>Check again</Button>
    </div>
    <details><summary>Diagnostics</summary><p>Engine: <code>{TERMUX_ORIGIN}</code>. In Termux, run <code>argus status</code> or <code>argus doctor</code>.</p></details>
  </aside>
}

export function TermuxSetup({ onConnected, review = false }: { onConnected: () => void; review?: boolean }) {
  const [step, setStep] = useState(0)
  const [state, setState] = useState('Waiting for ARGUS')
  const [detail, setDetail] = useState('')
  const [connection, setConnection] = useState<Awaited<ReturnType<typeof testServerConnection>>>()
  const busy = state === 'Connecting' || state === 'Checking compatibility'

  async function connect() {
    setDetail('')
    setState('Connecting')
    const result = await testServerConnection(TERMUX_ORIGIN, true, true)
    setState('Checking compatibility')
    if (!result.ok) {
      setState('Connection failed')
      setDetail(result.statusText + '. In Termux, run argus start and try again.')
      return
    }
    const version = result.version?.match(/^(\d+)\.(\d+)\.(\d+)(?:[-+].*)?$/)
    const legacyCompatible = version && Number(version[1]) === 0 && Number(version[2]) === 2 && Number(version[3]) >= 10
    if (result.apiVersion === undefined ? !legacyCompatible : result.apiVersion !== 1) {
      setState('Update required')
      setDetail('Install a compatible ARGUS engine using the instructions in step 3.')
      return
    }
    setConnection(result)
    setState('Connected')
    setStep(5)
  }

  useEffect(() => {
    if (step !== 4) return
    const retryOnReturn = () => {
      if (!busy && state === 'Waiting for ARGUS') void connect()
    }
    window.addEventListener('argus-native-resume', retryOnReturn)
    const firstCheck = window.setTimeout(retryOnReturn, 900)
    return () => {
      window.clearTimeout(firstCheck)
      window.removeEventListener('argus-native-resume', retryOnReturn)
    }
  }, [step, busy, state])

  function finish() {
    if (!review) {
      setServerConfig({ mode: 'server', serverUrl: TERMUX_ORIGIN, allowInsecureLan: false })
      if (getServerConfig().serverUrl !== TERMUX_ORIGIN) {
        setDetail('Could not save your local connection. Check available app storage and try again.')
        return
      }
    }
    onConnected()
  }

  return <section className={review ? 'termux-guide termux-guide-inline' : 'termux-guide'} aria-label="Set up ARGUS in Termux">
    <div className="termux-guide-card">
      <header className="termux-header">
        <ArgusLogoLockup size="lg" subtitle="ANDROID · CONNECTED" />
        <span className="termux-step-count">Step {step + 1} of {steps.length}</span>
      </header>
      <progress value={step + 1} max={steps.length} aria-label="Setup progress" />
      <h1>{steps[step]}</h1>
      {step === 0 && <>
        <p>ARGUS uses a local research engine to run investigations. Setting it up once unlocks compatible research tools on your phone.</p>
        <Button onClick={() => setStep(1)}>Get started</Button>
        {!review && <details>
          <summary>Already have an ARGUS server?</summary>
          <ServerConnectionPanel compact onChanged={onConnected} />
        </details>}
      </>}
      {step === 1 && <>
        <p>Termux runs the ARGUS engine on your phone. Install it from an official source, then open its shell once.</p>
        <div className="row-actions"><TermuxAction /><a href="https://f-droid.org/packages/com.termux/" target="_blank" rel="noreferrer">Official F-Droid build</a></div>
        <Button onClick={() => setStep(2)}>I already installed it</Button>
      </>}
      {step === 2 && <>
        <p>Copy this command, open Termux, then long-press in the shell and tap Paste. Press Enter and wait for installation to finish.</p>
        <Command command={installCommand} />
        <div className="row-actions"><TermuxAction /></div>
        <p><a href={`https://github.com/justachillinguy/ARGUS/blob/${installerCommit}/docs/TERMUX.md`} target="_blank" rel="noreferrer">Installation instructions</a></p>
        <Button onClick={() => setStep(3)}>Installation finished</Button>
      </>}
      {step === 3 && <>
        <p>Run this command in Termux to start your ARGUS engine.</p>
        <Command command="argus start" />
        <details><summary>Troubleshooting commands</summary>
          <p>Check startup with <code>argus status</code>, diagnose with <code>argus doctor</code>, or repair a legacy Termux setup with <code>argus repair</code>.</p>
        </details>
        <Button onClick={() => { setState('Waiting for ARGUS'); setStep(4) }}>Check connection</Button>
      </>}
      {step === 4 && <>
        <p>ARGUS checks the local engine at <code>{TERMUX_ORIGIN}</code>.</p>
        <p role="status"><strong>{state}</strong></p>
        <Button disabled={busy} onClick={() => void connect()}>{busy ? 'Checking…' : 'Check connection now'}</Button>
      </>}
      {step === 5 && <>
        <p role="status"><strong>Connected</strong>{connection?.version && ` · Engine ${connection.version}`}</p>
        <p>Your engine runs on this phone. Public data sources may still need internet access.</p>
        <Button onClick={finish}>{review ? 'Finish review' : 'Open ARGUS'}</Button>
        {!review && <p>On the next screen, continue as a guest, sign in, or create an account when supported by your engine.</p>}
      </>}
      {detail && <p className="error-message" role="alert">{detail}</p>}
      {step > 0 && step < 5 && <Button variant="ghost" disabled={busy} onClick={() => { setDetail(''); setStep(step - 1) }}>Back</Button>}
    </div>
  </section>
}
