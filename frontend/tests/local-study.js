// Run via playwright-cli run-code --filename=... against a disposable, empty test profile.
async (page) => {
  page.setDefaultTimeout(6000);
  if (new URL(page.url()).hostname !== "127.0.0.1") throw Error("Use a loopback test server");
  const health = await (await page.request.get(new URL("/api/health", page.url()).href)).json();
  if (!/[\\/]study-ui-test$/i.test(health.data_dir || ""))
    throw Error("Use a fresh SCHOLARPILOT_DATA ending in study-ui-test");
  const before = await (await page.request.get(new URL("/api/studio/prep", page.url()).href)).json();
  if (before.goals.length) throw Error("This smoke test requires an empty profile");
  const button = (name) => page.getByRole("button", { name, exact: true });
  const check = async (name) => {
    for (const width of [360, 390, 768, 1366]) {
      await page.setViewportSize({ width, height: 844 });
      const overflow = await page
        .locator("main .sp")
        .evaluate(
          (el) =>
            document.documentElement.scrollWidth > innerWidth ||
            [el, ...el.querySelectorAll("*")].some(
              (x) => x.clientWidth > 0 && x.scrollWidth > x.clientWidth + 3,
            ),
        );
      if (overflow) throw Error(name + " layout overflow at " + width);
      if (width === 390 || width === 1366) await page.screenshot({ path: name + "-" + width + ".png" });
    }
  };
  await button("跳过教程").click();
  await button("进入学习画布").waitFor();
  await check("home");
  await button("进入学习画布").click();
  await button("导入 40 题样卷并备卷").click();
  await button("开始模考").waitFor();
  await check("papers");
  await button("查看题库 · 4 题待核对").click();
  await page.getByText(/只看待核对（4）/).waitFor();
  await check("review");
  await button("关闭").click();
  const times = [];
  for (let i = 0; i < 10; i++) {
    const start = button(i ? "继续第 1 题" : "开始练习");
    await start.waitFor();
    const t = Date.now();
    await start.click();
    await page.locator(".sp-options button").first().click({ trial: true });
    times.push(Date.now() - t);
    if (i < 9) await button("返回备卷").click();
  }
  if (times.filter((ms) => ms < 2000).length < 9) throw Error("Slow opening time " + times);
  await check("reader");
  await page.setViewportSize({ width: 390, height: 844 });
  await page.context().setOffline(true);
  try {
    await page.locator(".sp-options button").first().click();
    await button("重试保存").waitFor();
    await page.screenshot({ path: "unsaved.png" });
  } finally {
    await page.context().setOffline(false);
  }
  await button("重试保存").click();
  await page.getByText(/回答有误/).waitFor();
  await button("题号").click();
  await page.locator(".sp-index button").nth(1).click();
  await page.getByText(/UDP 首部固定/).waitFor();
  await page.locator(".sp-options button").nth(1).click();
  await page.getByText(/回答正确/).waitFor();
  await button("返回备卷").click();
  await button("继续第 3 题").click();
  await button("提前交卷").click();
  await button("确认交卷").click();
  await button("收录错题").click();
  await page.getByText(/新增 1 道错题/).waitFor();
  await page.screenshot({ path: "result.png" });
  await button("返回备卷").click();
  await button("回顾").click();
  await page.getByText(/答对 1 \/ 10 题/).waitFor();
  // Check the local shortcut after chat history reloads, without any model or live recipient.
  await page.goto(new URL("/?tab=bot", page.url()).href);
  await page.getByText(/尚未配置模型。/).waitFor();
  await button("“我的备卷”").click();
  const queryResult = page.getByText(/卷 \d+ · 运输层 · 章节练习/);
  await queryResult.waitFor();
  await page.reload();
  await queryResult.waitFor();
  await page.getByText(/卷 \d+ · 运输层 · 模拟卷/).waitFor();
  await button("前往本地备卷").click();
  await button("开始模考").waitFor();
  await page.goto(new URL("/?tab=bot", page.url()).href);
  await button("主动推送 & 早晚报").click();
  await button("新增推送通道").click();
  await page.getByRole("textbox", { name: "通道名称" }).fill("未配对演示通道");
  await page.getByRole("combobox", { name: "通道类型" }).selectOption("wecom_app");
  await page.getByText(/应用提醒只发给已配对的个人账号/).waitFor();
  if (await page.locator('input[value="@all"]').count()) throw Error("Unexpected broadcast input");
  await button("保存通道").click();
  await page.getByText("已保存，等待测试。确认收到前暂停推送。").waitFor();
  const toggle = page.getByRole("checkbox", { name: "启用", exact: true });
  if (!(await toggle.isDisabled()) || (await toggle.isChecked())) throw Error("Unconfirmed push channel");
  return { open_ms: times, local_chat: true, unconfirmed_disabled: true, passed: true };
}
