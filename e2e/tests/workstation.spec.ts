import { expect, test } from '@playwright/test'

test('target review preserves the clue without starting collection', async ({ page }) => {
  const requests: string[] = []
  page.on('request', request => {
    if (request.method() === 'POST' && request.url().includes('/api/v1/investigations')) requests.push(request.url())
  })
  await page.goto('/')
  await page.getByRole('button', { name: /continue as guest/i }).click()
  await page.getByRole('textbox', { name: 'Investigation target' }).fill('example.org')
  await page.getByRole('button', { name: 'Review target' }).click()
  const dialog = page.getByRole('dialog', { name: 'Create investigation' })
  await expect(dialog.getByLabel('Target value')).toHaveValue('example.org')
  await expect(dialog.getByLabel('Target type')).toHaveValue('domain')
  await dialog.getByLabel('Template').selectOption('Domain analysis')
  await expect(dialog.getByLabel('Investigation title')).toHaveValue('Domain analysis')
  expect(requests).toEqual([])
})

test('primary screens fit desktop and phone sizes with keyboard access to navigation', async ({ page }) => {
  test.setTimeout(180_000)
  const errors: string[] = []
  page.on('pageerror', error => errors.push(error.message))
  await page.goto('/')
  await page.getByRole('button', { name: /continue as guest/i }).click()
  await expect(page.getByRole('heading', { name: /every clue has a connection/i })).toBeVisible()

  const routes = ['/', '/investigations', '/intelligence', '/graph', '/search', '/reports', '/settings', '/sources']
  for (const [width, height] of [[320, 740], [360, 800], [390, 844], [430, 932], [768, 1024], [1024, 768], [1440, 900], [1920, 1080], [2560, 1080], [844, 390]]) {
    await page.setViewportSize({ width, height })
    for (const route of routes) {
      await page.goto(route, { waitUntil: 'domcontentloaded' })
      await expect(page.locator('main h1').first(), `Page ${route} at ${width} × ${height}`).toBeVisible()
      const widthGap = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
      expect(widthGap, `${route} at ${width} × ${height}`).toBeLessThanOrEqual(1)
    }
  }

  await page.setViewportSize({ width: 390, height: 844 })
  const more = page.getByRole('button', { name: 'More navigation destinations' })
  await more.focus()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('button', { name: 'Close navigation' })).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(more).toBeFocused()
  expect(errors).toEqual([])
})

test('long case targets, summaries and map text fit a narrow phone', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 740 })
  await page.goto('/')
  await page.getByRole('button', { name: /continue as guest/i }).click()
  await page.getByRole('link', { name: 'New investigation' }).click()
  const form = page.getByRole('dialog', { name: 'Create investigation' })
  await form.getByLabel('Investigation title').fill('Narrow phone layout')
  await form.getByLabel('Target value').fill(`${'a'.repeat(62)}.example.org`)
  await form.getByRole('checkbox', { name: /collection immediately/i }).uncheck()

  await page.route(/\/api\/v1\/investigations\/\d+$/, async route => {
    const response = await route.fetch()
    const detail = await response.json()
    detail.ai_summary = { summary_text: `https://example.org/${'long-path'.repeat(40)}`, correlations: {} }
    await route.fulfill({ response, json: detail })
  })
  await form.getByRole('button', { name: 'Create workspace' }).click()
  await expect(page.getByRole('heading', { name: /executive summary/i })).toBeVisible()

  const fits = async (selector: string) => {
    await expect.poll(() => page.locator(selector).evaluate(node => node.scrollWidth - node.clientWidth)).toBeLessThanOrEqual(1)
  }

  await fits('.ai-summary-body')
  await fits('.workspace-tabs')
  await page.getByRole('button', { name: /Map Intelligence/i }).click()
  await expect(page.getByRole('heading', { name: /geographic intelligence summary/i })).toBeVisible()
  await fits('.ai-brief-card')
  await page.getByRole('navigation', { name: 'Mobile quick navigation' }).getByRole('link', { name: 'Cases' }).click()
  await expect(page.getByText('Narrow phone layout')).toBeVisible()
  await fits('.investigation-link-main')
  await fits('.row-action-btns')
})

test('running case details and actions do not overlap at desktop or phone widths', async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 1688, height: 900 })
  await page.goto('/')
  await page.getByRole('button', { name: /continue as guest/i }).click()
  await page.getByRole('link', { name: 'New investigation' }).click()
  const form = page.getByRole('dialog', { name: 'Create investigation' })
  const target = `${'analyst'.repeat(7)}@example.org`
  await form.getByLabel('Investigation title').fill('Running workspace')
  await form.getByLabel('Target type').selectOption('email')
  await form.getByLabel('Target value').fill(target)
  await form.getByRole('checkbox', { name: /own these email addresses/i }).check()
  await form.getByRole('checkbox', { name: /collection immediately/i }).uncheck()
  await page.route(/\/api\/v1\/investigations\/\d+$/, async route => {
    const response = await route.fetch()
    const detail = await response.json()
    detail.investigation.status = 'running'
    await route.fulfill({ response, json: detail })
  })
  await form.getByRole('button', { name: 'Create workspace' }).click()

  const header = page.locator('.workspace-heading')
  const metadata = header.locator('p').filter({ hasText: target })
  const actions = header.locator('.workspace-actions')
  for (const width of [1688, 1024, 390, 320]) {
    await page.setViewportSize({ width, height: 900 })
    await expect(header.getByRole('button', { name: 'Pause', exact: true })).toBeVisible()
    await expect(header.getByRole('button', { name: 'Cancel', exact: true })).toBeVisible()
    if (width === 1688 || width === 390) {
      await header.screenshot({ path: testInfo.outputPath(`workspace-header-${width}.png`) })
    }

    await expect.poll(async () => {
      const detailsBox = await metadata.boundingBox()
      const actionsBox = await actions.boundingBox()
      return detailsBox && actionsBox
        ? actionsBox.y - detailsBox.y - detailsBox.height
        : -Infinity
    }, `actions stay below the case details at ${width}px`).toBeGreaterThanOrEqual(0)
    await expect.poll(() => metadata.evaluate(node => node.scrollWidth - node.clientWidth)).toBeLessThanOrEqual(1)
    await expect.poll(() => actions.evaluate(node => node.scrollWidth - node.clientWidth)).toBeLessThanOrEqual(1)
  }
})
