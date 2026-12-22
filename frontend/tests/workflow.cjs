const { chromium } = require("playwright");
(async () => {
  const browser = await chromium.launch({ args: ["--no-sandbox"] });
  let p;
  const sockets = new Set();
  const click = async (t) => {
      console.log(t);
      await p.getByRole("button", { name: t, exact: true }).first().click();
    },
    field = (t, v) => p.getByLabel(t, { exact: true }).fill(v);
  async function start(role) {
    p = await browser.newPage({ viewport: { width: 1280, height: 920 } });
    p.setDefaultTimeout(16000);
    p.on("pageerror", (e) => console.log("error", e.message));
    p.on("response", async (r) => {
      if (r.status() >= 400)
        console.log("HTTP", r.url(), r.status(), (await r.text()).slice(0, 80));
    });
    await p.route("http://localhost:8001/**", (r) =>
      r.continue({
        url: r.request().url().replace("localhost:8001", "127.0.0.1:8064"),
      }),
    );
    await p.routeWebSocket("ws://localhost:8001/ws", (socket) => {
      const proxy = new (require("ws"))("ws://127.0.0.1:8064/ws");
      sockets.add(proxy);
      proxy.on("error", () => socket.close());
      socket.onMessage((data) =>
        proxy.readyState === 1
          ? proxy.send(data)
          : proxy.once("open", () => proxy.send(data)),
      );
      proxy.on("message", (data) => socket.send(data.toString()));
      socket.onClose(() => proxy.close());
    });
    await p.goto("http://localhost:3002/login/" + role);
    if (role !== "student") await click("Use demo account");
    return p;
  }
  try {
    const student = await start("student");
    await click("Register as a student");
    await field("Email", "campus" + Date.now() + "@sample.org");
    await field("Password", "example456");
    await click("Create account");
    await click("Sign in");
    await click("Set delivery location");
    await click("Add address");
    for (const [k, v] of Object.entries({
      "Full name": "Test Student",
      "Mobile number": "9999999999",
      "Hostel or building": "Block B",
      "Room or pickup point": "101",
      "Street address": "Campus road",
      City: "Coimbatore",
      "PIN code": "641001",
    }))
      await field(k, v);
    await click("Save address");
    await p.getByText("Edit", { exact: true }).first().waitFor();
    await p.keyboard.press("Escape");
    await click("Create My Menu");
    await p
      .locator("textarea")
      .fill("I want chicken rice with gravy under ₹100 before 7 PM.");
    await click("Review craving");
    await click("Find meals & demand");
    await click("Join compatible demand");
    await p.getByText("42 students").waitFor();
    const restaurant = await start("restaurant");
    await click("Build offer");
    await field("Minimum orders", "1");
    await click("Publish offer");
    p = student;
    await click("Accept & add to cart");
    await click("Review group order");
    await click("Review order");
    await click("Pay ₹99 · Demo");
    await p.locator("text=Pickup PIN").waitFor();
    let pin = await p.locator('p:has-text("Pickup PIN") b').innerText();
    p = restaurant;
    await click("Ready for pickup");
    const driver = await start("delivery");
    for (const t of ["Restaurant Pickup", "In Transit", "Arrived at Campus"])
      await click(t);
    await field("Student PIN", pin);
    await click("Verify and deliver");
    p = student;
    await p.getByText("Delivered", { exact: true }).first().waitFor();
    await start("admin");
    await p.getByText("₹99", { exact: true }).first().waitFor();
    console.log("PASS");
  } catch (e) {
    console.log(e.message);
    process.exitCode = 1;
  } finally {
    for (const socket of sockets) socket.terminate();
    await browser.close();
  }
})();
