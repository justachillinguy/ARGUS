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
