// Exercise the dedicated FH6 shift panel on the local, hardware-free preview only.
async (page) => {
  const base = 'http://127.0.0.1:26763/'
  await page.goto(base + '#games')
  const status = async () => (await page.request.get(base + 'api/status')).json()
  const library = await (await page.request.get(base + 'api/library')).json()
  const initial = await status()
  if (!library.examples || initial.device.connected) throw Error('Run scripts/preview.py --examples')
  const check = (result, msg) => {
    if (!result) throw Error(msg)
  }
  const errors = []
  const onError = (e) => errors.push(e.message)
  const panel = page.locator('#fh6-shift')
  const game = (id) => page.locator('.game[data-id="' + id + '"]')
  const mode = page.locator('#fh6-shift-mode')
  const level = page.locator('#fh6-shift-strength')
  const grip = page.locator('#fh6-shift-grip')
  const demo = page.locator('#shift-demo')
  const compare = page.locator('#shift-compare')
  let test = null,
    live = false,
    layouts = 0
  const acts = []
  const mock = async (route) => {
    const req = route.request()
    const path = new URL(req.url()).pathname
    if (path === '/api/status') {
      const body = await (await route.fetch()).json()
      body.device.connected = true
      body.test = test
      body.telemetry = live ? { active: true } : null
      return route.fulfill({ json: body })
    }
    if (path === '/api/test' || path === '/api/test/cancel') {
      test = path.endsWith('cancel') ? null : req.postDataJSON().kind
      acts.push(test)
      return route.fulfill({ json: { ok: true } })
    }
    return route.continue()
  }
  async function save(fn) {
    const reply = page.waitForResponse(
      (r) => r.url() === base + 'api/settings' && r.request().method() === 'POST',
      { timeout: 5000 },
    )
    await fn()
    const resp = await reply
    check(resp.ok(), 'Cannot save')
    await page.waitForFunction(() => !document.getElementById('fh6-shift-mode').disabled, null, {
      timeout: 3000,
    })
  }
  const set = async (val) => {
    if ((await mode.inputValue()) !== val) await save(() => mode.selectOption(val))
  }
  const slide = async (n) => {
    if (Number(await level.inputValue()) !== n) await save(() => level.fill(String(n)))
  }
  page.on('pageerror', onError)
  try {
    await game(2483190).click()
    await panel.waitFor({ state: 'visible' })
    check(await demo.isDisabled(), 'preview should lack a controller')
    await set('adaptive')
    await slide(77)
    await set('pulse')
    await page.reload()
    await game(2483190).click()
    check((await level.inputValue()) === '77' && (await mode.inputValue()) === 'pulse', 'persistence')
    await set('kick')
    const newGrip = (await grip.inputValue()) === '140' ? '125' : '140'
    await save(() => grip.fill(newGrip))
    await page.reload()
    await game(2483190).click()
    check((await level.inputValue()) === '77' && (await grip.inputValue()) === newGrip, 'separate levels')
    check((await mode.inputValue()) === 'kick', 'kick persistence')
    for (const v of ['release', 'pulse', 'adaptive', 'kick']) {
      await set(v)
      check((await level.isVisible()) === (v !== 'release'), 'level visibility ' + v)
      check((await grip.isVisible()) === (v === 'kick'), 'grip visibility ' + v)
      check((await compare.isVisible()) === (v === 'kick'), 'R2 comparison visibility ' + v)
      for (const width of [320, 375, 600, 768, 1024, 1280, 1440, 1920]) {
        await page.setViewportSize({ width, height: 900 })
        await page.waitForTimeout(55)
        const fits = await panel.evaluate(
          (el) =>
            el.scrollWidth <= el.clientWidth + 1 &&
            document.documentElement.scrollWidth <= window.innerWidth + 1,
        )
        check(fits, 'overflow ' + v + ' ' + width)
        layouts++
      }
    }
    await slide(0)
    check((await page.locator('#shift-help').innerText()).includes('已关闭'), 'mute state')
    await slide(100)
    for (const id of [1551360, 1293830, 1091500, 814380]) {
      await game(id).click()
      check(await panel.isHidden(), 'unrelated title ' + id)
    }
    await game(2483190).click()
    await page.route(base + 'api/**', mock)
    const waitButton = (disabled) =>
      page.waitForFunction((d) => document.getElementById('shift-demo').disabled === d, disabled, {
        timeout: 4000,
      })
    await waitButton(false)
    await slide(0)
    check(await compare.isDisabled(), 'comparison at zero strength')
    await slide(100)
    await compare.click()
    await page.waitForFunction(() => document.getElementById('shift-compare-title').innerText === '结束测试')
    check((await demo.isDisabled()) && (await mode.isDisabled()), 'prevent overlapping tests')
    await compare.click()
    await waitButton(false)
    await demo.click()
    await page.waitForFunction(
      () => document.getElementById('shift-demo-title').innerText === '结束测试',
      null,
      { timeout: 4000 },
    )
    await demo.click()
    await page.waitForFunction(
      () => document.getElementById('shift-demo-title').innerText.includes('试换挡'),
      null,
      { timeout: 4000 },
    )
    check(JSON.stringify(acts) === '["shift_r2",null,"shift",null]', 'test and cancel')
    live = true
    await waitButton(true)
    check(await compare.isDisabled(), 'block comparison while driving')
    check((await page.locator('#shift-demo-hint').innerText()).includes('暂停'), 'block active driving')
    check(errors.length === 0, errors.join('; '))
    return { layouts, actions: acts, errors }
  } finally {
    await page.unroute(base + 'api/**', mock)
    page.off('pageerror', onError)
    await page.request.post(base + 'api/settings', {
      headers: { 'X-DSAny-Token': await page.evaluate(() => window.DSANY_TOKEN) },
      data: {
        fh6_shift_strength: initial.fh6_shift_strength,
        fh6_shift_mode: initial.fh6_shift_mode,
        fh6_shift_grip: initial.fh6_shift_grip,
      },
    })
    await page.setViewportSize({ width: 1440, height: 900 })
  }
}
