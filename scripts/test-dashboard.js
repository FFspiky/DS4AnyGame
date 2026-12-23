// For playwright-cli run-code --filename=scripts/test-dashboard.js only.
// The examples flag is absent on the hardware console. No settings there are touched.
async (page) => {
  const url = 'http://127.0.0.1:26763/'
  await page.goto(url + '#games')
  const check = (ok, message) => {
    if (!ok) throw new Error(message)
  }
  check(new URL(page.url()).origin === url.slice(0, -1), 'Unexpected console')
  const summary = await page.evaluate(async () => {
    const lib = await fetch('/api/library').then((r) => r.json())
    const s = await fetch('/api/status').then((r) => r.json())
    return { preview: lib.examples === true, initial: s.routing.enabled, connected: s.device.connected }
  })
  check(summary.preview && !summary.connected, 'Start scripts/preview.py --examples first')
  const errors = []
  const error = (err) => errors.push(err.message)
  page.on('pageerror', error)
  const open = async (name) => {
    await page.locator('#nav a[href="#' + name + '"]').click()
    await page.locator('[data-page="' + name + '"]').waitFor({ state: 'visible' })
  }
  const toggle = async (enabled) => {
    await open('home')
    const input = page.locator('#matching')
    if ((await input.isChecked()) !== enabled) {
      const saved = page.waitForResponse(
        (r) => r.url() === url + 'api/routing' && r.request().method() === 'POST',
      )
      await input.click()
      check((await saved).ok(), 'Routing setting rejected')
    }
  }
  const choose = async (id) => {
    const b = page.locator('.game[data-id="' + id + '"]')
    await b.click()
    check((await b.getAttribute('aria-pressed')) === 'true', 'Game not selected')
  }
  let layouts = 0
  const first = page.viewportSize()
  try {
    await page.locator('.game').first().waitFor()
    await toggle(false)
    await open('games')
    await choose(2483190)
    await page.getByRole('button', { name: '开启自动匹配' }).click({ timeout: 5000 })
    await page.getByRole('button', { name: '开启自动匹配' }).waitFor({ state: 'hidden', timeout: 5000 })
    check((await page.locator('#route-name').innerText()).includes('车辆遥测'), 'Wrong race rule')
    await choose(730)
    check((await page.locator('#addon').innerText()).includes('GSI'), 'Missing GSI controls')
    await choose(632360)
    check((await page.locator('#addon').innerText()).includes('单人离线'), 'Missing offline notice')
    for (const [id, prerequisite] of [
      [2050650, 'REFramework'],
      [646570, 'BaseMod'],
      [2868840, '存档'],
    ]) {
      await choose(id)
      check((await page.locator('#addon').innerText()).includes(prerequisite), 'Missing adapter guide')
      check((await page.locator('#route-name').innerText()).includes('Xbox'), 'Uninstalled plugin was selected')
    }
    await choose(814380)
    check((await page.locator('#route-name').innerText()).includes('刀锋'), 'Missing title tuning')
    check((await page.locator('#style-description').innerText()).includes('L1'), 'Wrong trigger roles')
    await page.locator('[data-filter="native"]').click()
    check((await page.locator('.game[data-id="730"]').count()) === 0, 'Native filter')
    await page.locator('[data-filter="all"]').click()
    await page.locator('#search').fill('不存在的名字')
    check(await page.locator('#game-detail').isHidden(), 'Stale game after search')
    await page.locator('#search').fill('')
    await choose(1091500)
    await page.locator('#add-game').click()
    check(await page.locator('#add-dialog').isVisible(), 'No add dialog')
    await page.keyboard.press('Escape')
    for (const [width, height] of [
      [320, 680],
      [390, 844],
      [768, 1024],
      [1024, 768],
      [1280, 800],
      [1440, 900],
      [1920, 1080],
    ]) {
      await page.setViewportSize({ width, height })
      for (const name of ['home', 'lab', 'system', 'games']) {
        await open(name)
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)
        check(overflow <= 1, name + ' has horizontal overflow at ' + width)
        layouts++
      }
    }
    await page.waitForFunction(
      () => Array.from(document.querySelectorAll('.game img')).every((img) => img.naturalWidth > 0),
      null,
      { timeout: 5000 },
    )
    check(errors.length === 0, errors.join(' / '))
  } finally {
    page.off('pageerror', error)
    if (first) await page.setViewportSize(first)
    await toggle(summary.initial)
    await open('games')
  }
  return { layouts, errors, passed: true }
}
