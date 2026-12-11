import { expect, test } from '@playwright/test'

const SAMPLE_PNG_BASE64 =
  'iVBORw0KGgoAAAANSUhEUgAAAAgAAAAICAIAAABLbSncAAAAFElEQVR4nGOsEJFgwAaYsIoOWgkAhkAAtGAj1HcAAAAASUVORK5CYII='

test.describe('ARGUS End-to-End Guest, Account, Investigation & Mobile Journeys', () => {
  test('full desktop journey: guest -> investigate -> evidence -> graph -> export -> register/transfer -> logout -> login', async ({ page }) => {
    const email = `e2e-${Date.now()}@example.org`
    const password = 'StrongE2EPassword2026'

    await page.goto('/')
    await expect(page.getByRole('button', { name: /Continue as Guest/i })).toBeVisible()
    await expect(page.getByRole('tab', { name: /Sign In/i })).toBeVisible()
    await expect(page.getByRole('tab', { name: /Create Account/i })).toBeVisible()

    // 1. Continue as Guest
    await page.getByRole('button', { name: /Continue as Guest/i }).click()
    await expect(page.getByRole('heading', { name: /Every clue has a connection/i })).toBeVisible()
    await expect(page.getByText(/Guest workspace/i).first()).toBeVisible()

    // 2. Create a safe local Image investigation (runs 100% locally without external network dependency)
    await page.getByRole('link', { name: /New investigation/i }).click()
    const createModal = page.locator('.modal-card')
    await createModal.getByPlaceholder(/Example: Target footprint/i).fill('E2E Guest Image Case')
    await createModal.getByLabel(/Target type/i).selectOption('image')
    const fileInput = createModal.locator('input[type="file"]')
    await fileInput.setInputFiles({
      name: 'e2e-sample.png',
      mimeType: 'image/png',
      buffer: Buffer.from(SAMPLE_PNG_BASE64, 'base64'),
    })
    await expect(createModal.getByText('e2e-sample.png')).toBeVisible()
    await expect(createModal.getByLabel(/Target value/i)).not.toHaveValue('')
    await createModal.getByRole('button', { name: /Create & run/i }).click()

    // 3. Wait for investigation workspace & inspect evidence
    await expect(page.getByRole('heading', { name: 'E2E Guest Image Case' })).toBeVisible()
    await expect(page.getByRole('button', { name: /Planner & Evidence/i })).toBeVisible()
    await page.waitForFunction(() => !document.body.innerText.includes('Collection running'), null, { timeout: 20000 }).catch(() => undefined)
    await page.getByRole('button', { name: /Planner & Evidence/i }).click()
    await expect(page.getByRole('heading', { name: /Evidence ledger/i })).toBeVisible()

    // 4. Export investigation bundle
    const downloadPromise = page.waitForEvent('download')
    await page.getByRole('button', { name: /Portable export/i }).click()
    const download = await downloadPromise
    expect(download.suggestedFilename()).toMatch(/argus-investigation-\d+\.json/)

    // 5. Open Knowledge Graph
    await page.getByRole('link', { name: /^Graph$/i }).click()
    await expect(page.getByRole('heading', { name: /Interactive Intelligence Graph/i })).toBeVisible()
    await page.getByRole('button', { name: /List view/i }).click()
    await expect(page.getByRole('heading', { name: /Compact relationship & entity view/i })).toBeVisible()

    // 6. Convert Guest -> New Registered Account
    await page.getByRole('button', { name: /Save to Account/i }).click()
    await expect(page.getByRole('heading', { name: /Convert guest session to an account/i })).toBeVisible()
    const modal = page.getByRole('dialog')
    await modal.getByPlaceholder('Lead Analyst').fill('E2E Investigator')
    await modal.getByPlaceholder('analyst@organization.com').fill(email)
    await modal.getByPlaceholder(/At least 12 characters/i).fill(password)
    await modal.getByPlaceholder(/Re-enter password/i).fill(password)
    await modal.getByRole('button', { name: /Create account & transfer/i }).click()

    // Verify conversion succeeded and guest banner disappeared
    await expect(modal).toBeHidden()
    await expect(page.getByRole('button', { name: /Save to Account/i })).toBeHidden()

    // 7. Log out from Settings and log back in; verify transferred investigation remains
    await page.getByRole('link', { name: 'Settings', exact: true }).click()
    await page.getByRole('button', { name: /Sign out/i }).click()
    await expect(page.getByRole('button', { name: /Continue as Guest/i })).toBeVisible()
    await page.getByPlaceholder(/argus or analyst/i).fill(email)
    await page.getByPlaceholder('Your password').fill(password)
    await page.getByRole('button', { name: /^Sign In$/i }).click()

    await expect(page.getByRole('heading', { name: /Every clue has a connection/i })).toBeVisible()
    await page.getByRole('link', { name: 'Investigations', exact: true }).click()
    await expect(page.getByText('E2E Guest Image Case')).toBeVisible()
  })

  test('mobile viewport (390x844): guest, bottom nav, workspace, and graph list view', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 })
    await page.goto('/')
    await page.getByRole('button', { name: /Continue as Guest/i }).click()
    await expect(page.getByRole('heading', { name: /Every clue has a connection/i })).toBeVisible()

    // Mobile bottom navigation is visible and functional
    const bottomNav = page.getByRole('navigation', { name: /Mobile quick navigation/i })
    await expect(bottomNav).toBeVisible()
    await bottomNav.getByRole('link', { name: /Cases/i }).click()
    await expect(page.getByRole('heading', { name: 'Investigations', exact: true })).toBeVisible()

    // Open More drawer and jump to Settings
    await bottomNav.getByRole('button', { name: /More/i }).click()
    await expect(page.locator('#primary-navigation')).toHaveClass(/mobile-open/)
    await page.locator('#primary-navigation').getByRole('link', { name: /Settings/i }).click()
    await expect(page.getByRole('heading', { name: 'Settings', exact: true })).toBeVisible()
    await expect(page.getByRole('heading', { name: /Guest workspace retention/i })).toBeVisible()
  })
})
