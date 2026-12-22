const { chromium } = require("playwright");
const assert = require("node:assert/strict");
(async () => {
  const browser = await chromium.launch({ args: ["--no-sandbox"] });
  try {
    const errors = [];
    const page = await browser.newPage({
      viewport: { width: 1280, height: 720 },
    });
    page.on("pageerror", (e) => errors.push(e.message));
    page.setDefaultTimeout(12000);
    const home = "http://localhost:3002/login";
    const player = page.locator("video");

    async function start() {
      await page.goto(home);
      await page.waitForFunction(
        () => document.querySelector("video")?.currentTime > 0,
      );
      assert(
        await player.evaluate(
          (v) =>
            v.muted &&
            v.playsInline &&
            v.autoplay &&
            v.loop &&
            Math.abs(v.duration - 30) < 0.05,
        ),
      );
    }
    await start();
    assert(
      (await player.evaluate((v) => v.currentSrc)).endsWith(
        "/campus-intro-portrait.mp4",
      ),
    );
    const film = await player.boundingBox();
    const picker = await page.locator(".picker").boundingBox();
    assert(film.x + film.width <= picker.x);
    const original = await player.elementHandle();
    await page.locator(".roleOption").first().click();
    await page.getByLabel("Email").fill("test@example.org");
    assert(await original.evaluate((v) => v.isConnected && !v.paused));
    await page.getByRole("button", { name: "Enable sound" }).click();
    assert.equal(await player.evaluate((v) => v.muted), false);
    await page.getByRole("button", { name: "Pause video" }).click();
    assert(await player.evaluate((v) => v.paused));
    await page.getByRole("button", { name: "Resume video" }).click();
    await page.reload();
    await page.waitForFunction(
      () => document.querySelector("video")?.currentTime > 0,
    );
    assert.equal(await page.getByText(/Watch intro|Skip Intro/i).count(), 0);
    console.log("Login playback, pause, audio and reload passed");
    await page.setViewportSize({ width: 390, height: 844 });

    await start();
    assert(
      (await player.evaluate((v) => v.currentSrc)).endsWith(
        "/campus-intro.mp4",
      ),
    );
    const mobile = await player.boundingBox();
    assert(
      mobile.y + mobile.height <=
        (await page.locator(".picker").boundingBox()).y,
    );
    await player.evaluate((v) => {
      v.currentTime = 29;
    });
    await page.waitForFunction(() => {
      const v = document.querySelector("video");
      return v && !v.paused && v.currentTime < 2;
    });
    assert(await page.locator(".picker").isVisible());
    console.log("Mobile loop passed");
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.reload();
    await page.waitForTimeout(700);
    assert.equal(await player.count(), 0);
    await page.emulateMedia({ reducedMotion: "no-preference" });
    let attempts = 0;
    await page.route("**/videos/*.mp4", (route) => {
      attempts++;
      return route.abort();
    });
    await page.reload();
    await page.waitForSelector(".welcome");
    await page.waitForSelector(".intro", {
      state: "detached",
      timeout: 2000,
    });
    assert(attempts > 0);
    assert.deepEqual(errors, []);
    console.log("Reduced motion and network failure passed");
  } finally {
    await browser.close();
  }
})();
