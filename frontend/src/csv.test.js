// Phase 8, F4: the CSV the console writes itself (People's selected rows). Each cell is made safe as the backend's
// export makes it - `_csv_safe` in backend/app/api/manage/roster.py: a cell beginning with = + - @, a tab or a carriage
// return is prefixed with a quote, so a spreadsheet reads it as text, never as a formula (his older code quoted, but
// never neutralised) - then quoted as RFC 4180 says; lines end with CRLF. And the file is handed to the browser with
// its address let go only after the browser has had time to fetch it.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { afterEach, describe, expect, test, vi } from "vitest";
import { RISKY, cell, csvOf, safe } from "./csv.js";
import { KEEP_URL_MS, saveFile } from "./download.js";
import { downloadEmployeesCsv } from "./api.js";
import { fakeServer } from "./test/server.js";

describe("a cell made safe (the backend's rule)", () => {
  test.each(["=", "+", "-", "@", "\t", "\r"])("one beginning with %j is prefixed with a quote", (first) => {
    expect(safe(`${first}SUM(A1)`)).toBe(`'${first}SUM(A1)`);
  });

  test("anything else is left as it is; nothing is no text", () => {
    for (const plain of ["Ana Lima", "a=b", " =1", "'quoted", "42", "Finance - North"]) expect(safe(plain)).toBe(plain);
    expect(safe(62)).toBe("62");
    expect(safe(0)).toBe("0");
    expect(safe(null)).toBe("");
    expect(safe(undefined)).toBe("");
    expect(safe("")).toBe("");
  });

  test("the same table of first characters as the backend's", () => {
    const python = readFileSync(join(process.cwd(), "..", "backend", "app", "api", "manage", "roster.py"), "utf-8");
    const found = python.match(/def _csv_safe[\s\S]*?s\[0\] in \(([^)]*)\)/);
    expect(found).not.toBeNull();
    const theirs = [...found[1].matchAll(/"((?:\\.|[^"])*)"/g)].map((m) => JSON.parse(`"${m[1]}"`));
    expect([...RISKY].sort()).toEqual(theirs.sort());
  });
});

describe("a cell quoted as RFC 4180 says", () => {
  test("a quote, a comma, a line break: wrapped in quotes, its quotes doubled", () => {
    expect(cell('say "hi"')).toBe('"say ""hi"""');
    expect(cell("Lima, Ana")).toBe('"Lima, Ana"');
    expect(cell("one\ntwo")).toBe('"one\ntwo"');
    expect(cell("one\r\ntwo")).toBe('"one\r\ntwo"');
    expect(cell("plain")).toBe("plain");
  });

  test("made safe first, then quoted", () => {
    expect(cell('=HYPERLINK("http://evil","x")')).toBe('"\'=HYPERLINK(""http://evil"",""x"")"');
    expect(cell("\rlead")).toBe('"\'\rlead"');
  });

  test("a file: the header first, every line ending in CRLF - the last too", () => {
    expect(csvOf(["Name", "HRS"], [["Ana Lima", 62], ["Bo, Chen", 40]])).toBe('Name,HRS\r\nAna Lima,62\r\n"Bo, Chen",40\r\n');
  });
});

describe("a file handed to the browser", () => {
  const { createObjectURL, revokeObjectURL } = URL;
  afterEach(() => {
    URL.createObjectURL = createObjectURL;
    URL.revokeObjectURL = revokeObjectURL;
    vi.useRealTimers();
  });

  test("named, clicked, and its address let go a minute later - never at once", () => {
    vi.useFakeTimers();
    const made = [];
    URL.createObjectURL = (blob) => { made.push(blob); return "blob:file"; };
    URL.revokeObjectURL = vi.fn();
    const clicked = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function click() {
      expect(this.download).toBe("selected_people.csv");
      expect(this.getAttribute("href")).toBe("blob:file");
      expect(this.isConnected).toBe(true);
    });
    saveFile("selected_people.csv", new Blob(["a,b\r\n"], { type: "text/csv" }));
    expect(clicked).toHaveBeenCalledTimes(1);
    expect(made).toHaveLength(1);
    expect(document.querySelector("a[download]")).toBeNull();               // the link is gone again
    expect(URL.revokeObjectURL).not.toHaveBeenCalled();
    vi.advanceTimersByTime(KEEP_URL_MS - 1);
    expect(URL.revokeObjectURL).not.toHaveBeenCalled();
    vi.advanceTimersByTime(1);
    expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:file");
    expect(KEEP_URL_MS).toBe(60_000);                                       // as the recovery codes' file
    clicked.mockRestore();
  });

  test("the risk scores' export is handed over the same way - its address kept a minute", async () => {
    vi.useFakeTimers();
    fakeServer({ "GET /api/v1/tenants/t1/manage/export/employees.csv": { body: "email,hrs" } });
    URL.createObjectURL = () => "blob:scores";
    URL.revokeObjectURL = vi.fn();
    const names = [];
    const clicked = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function click() {
      names.push(this.download);
    });
    await downloadEmployeesCsv("t1");
    expect(names).toEqual(["risk_scores.csv"]);
    expect(URL.revokeObjectURL).not.toHaveBeenCalled();
    vi.advanceTimersByTime(KEEP_URL_MS);
    expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:scores");
    clicked.mockRestore();
  });
});
