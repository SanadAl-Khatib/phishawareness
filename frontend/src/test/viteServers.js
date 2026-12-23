// Run by devServer.test.js as a process of its own (Vite does not run inside jsdom): the product's REAL vite.config.js
// served by Vite's dev server and by `vite preview`, each on a free port, in front of a stand-in for the API that
// answers an origin it does not know as the backend does - Allow-Credentials, no Allow-Origin. Prints what each
// answered as JSON. Its caches go to a folder of its own: node_modules is left alone.
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import http from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";
import process from "node:process";
import { createServer, preview } from "vite";

// Every connection goes to an address, never to the name "localhost": Node gives each address of a name 250 ms, and on a
// busy PC the right one was given up for the one nobody answers at - a 500 of the proxy's, or no answer
const listening = (server) => new Promise((resolve) => { server.listen(0, "127.0.0.1", () => resolve(server.address().port)); });
function ask({ address, port }, path, { method = "GET", headers = {} } = {}) {
  return new Promise((resolve, reject) => {
    http.request({ host: address, port, path, method, headers: { Host: `localhost:${port}`, ...headers } }, (res) => {
      let body = "";
      res.on("data", (chunk) => { body += chunk; });
      res.on("end", () => resolve({ status: res.statusCode, headers: res.headers, body }));
    }).on("error", reject).end();
  });
}

const own = mkdtempSync(join(tmpdir(), "console-vite-"));
writeFileSync(join(own, "index.html"), "<!doctype html><title>built</title>");
const api = http.createServer((req, res) => {
  res.setHeader("Access-Control-Allow-Credentials", "true");
  res.setHeader("X-Frame-Options", "the API's own");
  res.end(JSON.stringify({ asked: req.url, origin: req.headers.origin ?? null }));
});
const target = `http://127.0.0.1:${await listening(api)}`;
const inline = { configFile: join(process.cwd(), "vite.config.js"), cacheDir: join(own, "cache"), logLevel: "silent" };
const proxy = { "/api": target, "/health": target };
const servers = {
  dev: await (await createServer({ ...inline, server: { port: 0, proxy }, optimizeDeps: { noDiscovery: true, include: [] } }))
    .listen(),
  preview: await preview({ ...inline, build: { outDir: own }, preview: { port: 0, proxy } }),
};
const said = {};
for (const [name, server] of Object.entries(servers)) {
  const at = server.httpServer.address();
  const origins = ["http://localhost", "http://localhost:81", "http://127.0.0.1:8080", "http://[::1]:81", "http://a.localhost:81"];
  said[name] = {
    page: await ask(at, "/", { headers: { Accept: "text/html" } }),
    deep: await ask(at, "/some/page", { headers: { Accept: "text/html" } }),
    others: await Promise.all(origins.flatMap((Origin) => ["/", "/api/v1/organisations"]
      .map((path) => ask(at, path, { headers: { Origin, Accept: "text/html" } })))),
    preflight: await ask(at, "/api/v1/organisations", { method: "OPTIONS",
      headers: { Origin: "http://localhost:81", "Access-Control-Request-Method": "GET" } }),
  };
}
process.stdout.write(JSON.stringify(said));
await Promise.all(Object.values(servers).map((server) => server.close()));
api.close();
rmSync(own, { recursive: true, force: true });
