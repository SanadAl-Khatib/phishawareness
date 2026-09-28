import { describe, expect, test } from "vitest";
import { getSession, login, logout } from "./api.js";
import { fakeServer, signIn } from "./test/server.js";

describe("session", () => {
  test("sign-in keeps the profile but never the access token", async () => {
    const server = fakeServer({
      "POST /api/v1/auth/login": {
        body: { access_token: "secret-jwt", token_type: "bearer", role: "operator",
                tenant_id: "t1", email: "op@example.test", department_scope: null },
      },
    });
    const profile = await login("op@example.test", "a long passphrase here");
    expect(profile).toEqual({ role: "operator", tenant_id: "t1",
                              email: "op@example.test", department_scope: null });
    const sent = server.sent("POST /api/v1/auth/login")[0].form();
    expect(sent.get("username")).toBe("op@example.test");
    expect(sent.get("password")).toBe("a long passphrase here");
  });

  test("sign-out sends the CSRF header and forgets the session", async () => {
    const server = fakeServer({ "POST /api/v1/auth/logout": { body: { status: "logged_out" } } });
    document.cookie = "csrf_token=abc123; path=/";
    signIn({});
    await logout();
    expect(server.sent("POST /api/v1/auth/logout")[0].headers["X-CSRF-Token"]).toBe("abc123");
    expect(getSession()).toBeNull();
  });

  test("a damaged stored session counts as signed out", () => {
    localStorage.setItem("phish_session", "{not json");
    expect(getSession()).toBeNull();
  });
});
