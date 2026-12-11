/* Capture frames from a running isolated ARGUS demo backend. */
const { mkdirSync } = require('node:fs')
const { join } = require('node:path')
const { chromium } = require('../../e2e/node_modules/playwright')

const origin = process.env.ARGUS_DEMO_ORIGIN || 'http://127.0.0.1:18019'
const output = process.argv[2]
if (!output) throw new Error('Supply a destination directory for the captured frames.')
const sampleImage = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAgAAAAICAIAAABLbSncAAAAFElEQVR4nGOsEJFgwAaYsIoOWgkAhkAAtGAj1HcAAAAASUVORK5CYII=',
  'base64',
)

async function capture() {
  const browser = await chromium.launch({ executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH })
  mkdirSync(output, { recursive: true })
  try {
    const page = await browser.newPage({ viewport: { width: 1100, height: 760 } })
    const frame = name => page.screenshot({ path: join(output, name + '.png'), animations: 'disabled' })
    await page.goto(origin)
    await page.getByRole('button', { name: /continue as guest/i }).click()
    await page.getByRole('heading', { name: /every clue has a connection/i }).waitFor()
    await frame('case-01')
    await page.getByRole('link', { name: 'New investigation' }).click()
    const dialog = page.getByRole('dialog', { name: 'Create investigation' })
    await dialog.getByLabel('Template').selectOption('Media analysis')
    await dialog.locator('input[type="file"]').setInputFiles({ name: 'demo.png', mimeType: 'image/png', buffer: sampleImage })
    await dialog.getByText('demo.png', { exact: true }).waitFor()
    await frame('case-02')
    await dialog.getByLabel(/collection immediately after creating/i).check()
    await dialog.getByRole('button', { name: 'Create & run' }).click()
    await page.getByRole('heading', { name: 'Media analysis', exact: true }).waitFor()
    await frame('case-03')
    await page.getByRole('button', { name: /planner & evidence/i }).click()
    await page.getByRole('heading', { name: /evidence ledger/i }).waitFor()
    await frame('case-04')
    await page.getByRole('link', { name: 'Graph', exact: true }).click()
    await page.getByRole('button', { name: /list view/i }).waitFor()
    await frame('graph-01')
    await page.getByRole('button', { name: /list view/i }).click()
    await page.getByRole('heading', { name: /compact relationship & entity view/i }).waitFor()
    await frame('graph-02')
  } finally {
    await browser.close()
  }
}

capture().catch(error => { console.error(error); process.exitCode = 1 })
