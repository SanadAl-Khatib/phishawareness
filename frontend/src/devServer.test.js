// The final security review's screens-1 and screens-2: the console is served by Vite's dev server (run_web.bat,
// Start-Demo.bat). Its default let every page of http://localhost, whatever its port, read what it hands out - the
// console's API through the proxy among it, with the signed-in person's cookie, for ports do not separate sites - and
// it sent no word against being framed: one click on such a page pressed a button of the console. A GoPhish landing
// page stands at http://localhost. Asked of the real configuration, served (src/test/viteServers.js).
import { execFile } from "node:child_process";
import { readFileSync } from "node:fs";
import process from "node:process";
import { promisify } from "node:util";
import { beforeAll, describe, expect, test } from "vitest";

let said;
beforeAll(async () => {
  const { stdout } = await promisify(execFile)(process.execPath, ["src/test/viteServers.js"], { timeout: 60_000 });
  said = JSON.parse(stdout);
}, 60_000);

describe.each(["dev", "preview"])("the console served by %s", (name) => {
  test("no other origin may read an answer of it - the API's through its proxy neither", () => {
    expect(said[name].others.map((r) => r.status)).toEqual(Array(10).fill(200));
    expect(said[name].others.filter((r) => r.body.includes("/api/v1/organisations"))).toHaveLength(5);  // it was the API's
    for (const r of [...said[name].others, said[name].preflight, said[name].page]) {
      expect(r.headers).not.toHaveProperty("access-control-allow-origin");
    }
  });

  test("no page may frame it, at whichever address its page is served", () => {
    for (const r of [said[name].page, said[name].deep]) {
      expect(r.status).toBe(200);
      expect(r.headers["content-type"]).toMatch(/^text\/html/);
      expect(r.headers["x-frame-options"]).toBe("DENY");
      expect(r.headers["content-security-policy"]).toBe("frame-ancestors 'none'");
    }
  });

  test("the API's answers come through as they are", () => {
    const [api] = said[name].others.filter((r) => r.body.includes("/api/v1/organisations"));
    expect(JSON.parse(api.body)).toEqual({ asked: "/api/v1/organisations", origin: "http://localhost" });
    expect(api.headers["x-frame-options"]).toBe("the API's own");
  });
});

// The API listens on 127.0.0.1 alone. "localhost" is two addresses on Windows, and Node may give up on both when the
// computer is busy: the console then answered 500 for an API that was well (seen by the test above under load).
test("the proxy asks the API at the address it listens on", () => {
  const targets = [...readFileSync("vite.config.js", "utf8").matchAll(/"(\/\w+)": "(http[^"]+)"/g)].map((m) => [m[1], m[2]]);
  expect(targets).toEqual([["/api", "http://127.0.0.1:8000"], ["/health", "http://127.0.0.1:8000"]]);
});
