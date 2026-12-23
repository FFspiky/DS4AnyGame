// Playwright CLI. Mock metadata only on the hardware-free example server.
async (page) => {
  const url = 'http://127.0.0.1:26763/'
  await page.goto(url)
  const demo = await page.evaluate(async () => {
    const lib = await fetch('/api/library').then((r) => r.json())
    return lib.examples === true
  })
  if (!demo) throw new Error('Example server required')
  const pattern = url + 'api/status*'
  let activity = { input: true, hid: false, pcm: true }
  const mock = async (route) => {
    const response = await route.fetch()
    const json = await response.json()
    json.mode = 'native'
    Object.assign(json.native, {
      state: 'active',
      installed: true,
      active: true,
      can_bridge: true,
      via_service: true,
      registered: true,
      activity,
    })
    Object.assign(json.native.broker, { installed: true, ready: true, state: 'ready' })
    await route.fulfill({ response, json })
  }
  const first = page.viewportSize()
  let layouts = 0
  const check = (ok, name) => {
    if (!ok) throw new Error(name)
  }
  await page.route(pattern, mock)
  try {
    await page.reload()
    const panel = page.locator('#native-activity')
    await panel.waitFor({ state: 'visible', timeout: 6000 })
    check((await panel.locator('dd').allInnerTexts()).join() === '有活动,未检出,有活动', 'Wrong signal labels')
    check(!(await page.locator('#battery').isVisible()), 'Physical battery shown during handoff')
    check(!(await page.locator('#scope-l').isVisible()), 'Physical levels shown during handoff')
    for (const width of [320, 390, 768, 1024, 1280, 1440, 1920]) {
      await page.setViewportSize({ width, height: 880 })
      const fits = await page.evaluate(() => {
        const cells = document.querySelectorAll('.native-signals > div')
        return document.documentElement.scrollWidth <= innerWidth + 1 &&
          Array.from(cells).every((node) => node.scrollWidth <= node.clientWidth + 1)
      })
      check(fits, 'Signal overflow at ' + width)
      layouts++
    }
    activity = null
    await page.waitForFunction(
      () => document.getElementById('activity-input')?.innerText === '未知',
      null,
      { timeout: 5000 },
    )
    await page.locator('#nav a[href="#system"]').click()
    await page.locator('#activity-note').waitFor({ state: 'visible', timeout: 5000 })
  } finally {
    await page.unroute(pattern, mock)
    if (first) await page.setViewportSize(first)
    await page.locator('#nav a[href="#home"]').click()
    await page.locator('#native-activity').waitFor({ state: 'hidden', timeout: 5000 })
  }
  check(await page.locator('#battery').isVisible(), 'Missing battery after release')
  return { layouts, passed: true }
}
