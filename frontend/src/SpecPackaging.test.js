// Phase 9b, chat 64 (its Gate 1 page's 6.2 and 9, item 5 - the user's "Change the wrong sentence" of 14 December):
// the specification's technology stack said that `docker compose up` "runs the whole stack locally". The compose file
// starts two services, PostgreSQL and the backend API; the console and the Awareness & Remediation Portal run outside
// Docker (README.md's manual setup, run_web.bat, run_portal.bat), and on Windows Start-PhishAwareness.bat starts the
// backend, the console and the portal without Docker, each app on SQLite unless told otherwise. The sentence is held
// here to the compose file, the launchers, the README and both apps' database defaults - all read as files.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { expect, test } from "vitest";

const repo = join(process.cwd(), "..");                                    // run from frontend/
const read = (...path) => readFileSync(join(repo, ...path), "utf-8");
const PACKAGING = "- Packaging: Docker. `docker compose up` starts PostgreSQL and the backend API only "
  + "(`docker-compose.yml`), and the same containers run on our domain or a cloud VM. The console (`npm run dev` in "
  + "`frontend/`, or `run_web.bat`) and the Awareness & Remediation Portal (`uvicorn app.main:app --port 8100` in "
  + "`portal/`, or `run_portal.bat`) run outside Docker; on Windows, `Start-PhishAwareness.bat` starts the backend, "
  + "the console and the portal without Docker, on SQLite by default.";

test("the specification says what docker compose starts, and how the console and the portal are run", () => {
  const spec = read("docs", "Capstone2_Spec.md");
  expect(spec).toContain(`\n${PACKAGING}\n`);
  expect(spec).not.toContain("runs the whole stack");
});

test("as docker-compose.yml has it: two services - PostgreSQL, and the backend built from backend/", () => {
  const compose = read("docker-compose.yml");
  // the services: the keys two spaces in, from the top-level `services:` to the next top-level key
  const at = compose.indexOf("\nservices:\n");
  expect(at).toBeGreaterThan(-1);
  const rest = compose.slice(at + "\nservices:".length);
  const services = rest.slice(0, rest.search(/\n\S/));
  expect([...services.matchAll(/\n {2}([\w-]+):\n/g)].map((found) => found[1])).toEqual(["db", "backend"]);
  const db = services.slice(services.indexOf("\n  db:\n"), services.indexOf("\n  backend:\n"));
  expect(db).toMatch(/\n {4}image: postgres:[\w.-]+\n/);
  expect(services.slice(services.indexOf("\n  backend:\n"))).toMatch(/\n {4}build: \.\/backend\n/);
});

test("as the README and the launchers run them: the console by npm run dev, the portal by uvicorn on 8100", () => {
  // the README's manual setup: each from its own folder
  const readme = read("README.md");
  expect(readme).toMatch(/\ncd frontend\nnpm install\nnpm run dev {2,}# console on :5173\n/);
  expect(readme).toMatch(/\ncd portal\n(?:.*\n){2}uvicorn app\.main:app --port 8100 {2,}# portal on :8100\n/);
  // the launchers (CRLF files): each goes to its own folder first
  const web = read("run_web.bat");
  expect(web).toMatch(/\r\ncd \/d "%~dp0frontend"\r\n/);
  expect(web).toMatch(/\r\nnode node_modules\\vite\\bin\\vite\.js --strictPort\r\n/);
  expect(JSON.parse(read("frontend", "package.json")).scripts.dev).toBe("vite");       // what npm run dev starts
  const portal = read("run_portal.bat");
  expect(portal).toMatch(/\r\ncd \/d "%~dp0portal"\r\n/);
  // one portal at a time: under the lock of its file (test_one_click_start.py)
  expect(portal).toMatch(/\r\n\(set "MINE=1" & "%PYEXE%" -m uvicorn app\.main:app --port 8100 %ENVFILE%\) 9>\.portal\.lock\r\n/);
  // the one-click launcher starts the backend, the console and the portal, each in a window of its own
  const all = read("Start-PhishAwareness.bat");
  for (const launcher of ["run_api.bat", "run_web.bat", "run_portal.bat"]) {
    expect(all, launcher).toMatch(new RegExp(
      `\\r\\nstart "[^"]+" /d "%~dp0\\." cmd /k \\.\\\\${launcher.replace(".", "\\.")}\\r\\n`));
  }
  expect(all).not.toMatch(/docker/i);
  expect(read("run_api.bat")).toMatch(/\r\ncd \/d "%~dp0backend"\r\n/);
});

test("on SQLite by default: each app's database when none is set", () => {
  expect(read("backend", "app", "config.py"))
    .toMatch(/\n {4}DATABASE_URL: str = os\.getenv\(\n {8}"DATABASE_URL",\n {8}"sqlite:\/\/\/\.\/phishawareness\.db",\n {4}\)\n/);
  expect(read("portal", "app", "config.py"))
    .toMatch(/\n {4}DATABASE_URL = os\.getenv\("PORTAL_DATABASE_URL", "sqlite:\/\/\/\.\/portal\.db"\)\n/);
});
