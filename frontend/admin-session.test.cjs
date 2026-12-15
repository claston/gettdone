const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "admin.js"), "utf8");

function loadAdmin(fetch) {
  const window = {
    location: { hostname: "localhost", port: "8000", origin: "http://localhost:8000" },
    fetch,
  };
  const document = {
    getElementById: () => null,
    querySelectorAll: () => [],
    addEventListener: () => {},
  };
  const testSource = source.replace(
    "void verifyAdminSession();",
    "window.adminSessionUnderTest = { apiRequest };",
  );
  assert.notEqual(testSource, source, "admin bootstrap hook must be found");
  vm.runInNewContext(testSource, { window, document, fetch });
  return window.adminSessionUnderTest;
}

test("parallel expired admin requests share one refresh and both retry", async () => {
  let resourceCalls = 0;
  let refreshCalls = 0;
  const session = loadAdmin(async (url, options) => {
    assert.equal(options.credentials, "include");
    if (url.endsWith("/auth/session/refresh")) {
      refreshCalls += 1;
      await new Promise((resolve) => setTimeout(resolve, 20));
      return { ok: true, status: 200 };
    }
    resourceCalls += 1;
    return {
      ok: resourceCalls > 2,
      status: resourceCalls > 2 ? 200 : 401,
      json: async () => ({ call: resourceCalls }),
    };
  });

  const results = await Promise.all([
    session.apiRequest("/admin/acquisition-survey?days=30"),
    session.apiRequest("/admin/dashboard/overview"),
  ]);

  assert.equal(refreshCalls, 1);
  assert.equal(resourceCalls, 4);
  assert.ok(results.every(({ response }) => response.ok));
});
