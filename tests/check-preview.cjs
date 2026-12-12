const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const { createRequire } = require("node:module");
const { join, resolve } = require("node:path");

const [input, screenshot, modulesDirectory, executablePath] = process.argv.slice(2);
const load = modulesDirectory
  ? createRequire(join(resolve(modulesDirectory), "package.json"))
  : require;
const { chromium } = load("playwright");

async function main() {
  const browser = await chromium.launch({ headless: true, executablePath: executablePath || undefined });
  try {
    const page = await browser.newPage();
    const errors = [];
    const requests = [];
    page.on("pageerror", (error) => errors.push(error.message));
    page.on("request", (request) => requests.push(request.url()));
    const content = await fs.readFile(input, "utf8");
    for (const width of [375, 1440, 320]) {
      await page.setViewportSize({ width, height: 900 });
      await page.setContent(content, { waitUntil: "load" });
      const layout = await page.evaluate(() => ({
        heading: document.querySelector("h1").textContent,
        viewport: innerWidth,
        clientWidth: document.documentElement.clientWidth,
        documentWidth: document.documentElement.scrollWidth,
        clipped: [...document.querySelectorAll("h1, h2, p, figcaption, dt, dd, .cta span")]
          .filter((element) => {
            const bounds = element.getBoundingClientRect();
            return bounds.left < 0 || bounds.right > document.documentElement.clientWidth
              || (element.clientWidth > 0 && element.scrollWidth > element.clientWidth + 1);
          }).map((element) => element.textContent),
        bodyFont: getComputedStyle(document.body).fontSize,
      }));
      assert.equal(layout.heading, "모아 데스크 트레이");
      assert.equal(layout.viewport, width);
      assert.equal(layout.documentWidth, layout.clientWidth);
      assert.deepEqual(layout.clipped, []);
      assert.equal(layout.bodyFont, "16px");
      assert.equal(await page.getByText("상품 사진 미제공").count(), 1);
      assert.equal(await page.getByRole("link").count(), 0);
      if (width === 375) {
        await page.screenshot({ path: screenshot, fullPage: true });
      }
    }
    assert.deepEqual(errors, []);
    assert.deepEqual(requests.filter((url) => /^https?:/i.test(url)), []);
    console.log("Chromium 320 / 375 / 1440 px layout PASS");
  } finally {
    await browser.close();
  }
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
