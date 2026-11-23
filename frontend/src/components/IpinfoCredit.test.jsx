// IPinfo's credit line links only to an https: address (Phase 7b, review
// FX51 - the front-end security review's X1; N468). The setting page passes
// the server's own words and link (`lookup.credit_url`, N389), and React 18
// renders a `javascript:` URL as it is: a crafted or broken answer could make
// "IPinfo" run script in the console's page. Now the link is the server's
// only when it is an https: address - else IPinfo's own. Only fetch is
// replaced on the page.
import React from "react";
import { render, screen, within } from "@testing-library/react";
import { describe, expect, test } from "vitest";
import IpinfoCredit from "./IpinfoCredit.jsx";
import { ALERT_JO, CREDIT, PAGE, page, paragraph, section } from "../test/signInCountries.jsx";

const link = () => screen.getByRole("link", { name: "IPinfo" });

describe("IPinfo's credit link (FX51, X1)", () => {
  test.each([
    ["a script", "javascript:alert(document.domain)"],
    ["a script behind a space", " javascript:alert(1)"],
    ["a page of data", "data:text/html,<script>alert(1)</script>"],
    ["plain http", "http://ipinfo.io"],
    ["no scheme", "//ipinfo.example"],
    ["no address", ""],
    ["not text", 42],
  ])("%s is not linked - IPinfo's own address is", (_, url) => {
    render(<IpinfoCredit credit={CREDIT} url={url} />);
    expect(link()).toHaveAttribute("href", "https://ipinfo.io");
  });

  test("an https: address is linked as it is given", () => {
    render(<IpinfoCredit credit="Country data is powered by IPinfo" url="https://ipinfo.io/credit" />);
    expect(link()).toHaveAttribute("href", "https://ipinfo.io/credit");
    expect(screen.getByText((_, el) => el?.tagName === "P"
      && el.textContent === "Country data is powered by IPinfo")).toBeInTheDocument();
  });

  test("with nothing given, IPinfo's own words and address", () => {
    render(<IpinfoCredit />);
    expect(link()).toHaveAttribute("href", "https://ipinfo.io");
    expect(screen.getByText((_, el) => el?.tagName === "P" && el.textContent === CREDIT)).toBeInTheDocument();
  });

  test("the setting page does not link a script the server's answer names", async () => {
    page({ [PAGE]: { body: { ...ALERT_JO, lookup: { ...ALERT_JO.lookup,
                                                    credit_url: "javascript:alert(document.domain)" } } } });
    const credit = paragraph(await section(), CREDIT);
    expect(within(credit).getByRole("link", { name: "IPinfo" })).toHaveAttribute("href", "https://ipinfo.io");
  });
});
