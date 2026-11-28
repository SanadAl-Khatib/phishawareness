// FX135 (the docs pass's find O2, chat 49): the setting page's three mode cards say who is emailed as it is. Under
// Block the person is emailed too - backend accounts/sign_in_watch.outside_country sends the person's notice
// (BLOCKED_IF_YOU) and the administrators' alerts alike, as under Alert - but the Block card said only "The
// administrators are emailed; one of them can allow it on "To review"." Now: "The person and the administrators are
// emailed; an administrator can allow it on "To review"." The Off and Alert cards are pinned as they are.
import { within } from "@testing-library/react";
import { describe, expect, test } from "vitest";
import { ALERT_JO, PAGE, page, section } from "../test/signInCountries.jsx";

// each card's own words: its label and its description, as the page draws them
const card = (sec, label) => {
  const radio = within(sec).getAllByRole("radio").find((r) => r.closest("label")
    .querySelector(".set-mode-label").textContent === label);
  return radio.closest("label").querySelector(".set-mode-desc").textContent;
};

describe("the mode cards say who is emailed (FX135)", () => {
  test("Block: the person and the administrators are emailed; an administrator can allow it", async () => {
    page({ [PAGE]: { body: ALERT_JO } });
    const sec = await section();
    expect(card(sec, "Block")).toBe("A sign-in from outside these countries is stopped, and so is a session used "
      + "from outside them. The person and the administrators are emailed; an administrator can allow it on "
      + "\"To review\".");
  });

  test("Off and Alert: as they were", async () => {
    page({ [PAGE]: { body: ALERT_JO } });
    const sec = await section();
    expect(card(sec, "Off")).toBe("Sign-ins are not checked by country.");
    expect(card(sec, "Alert")).toBe("A sign-in from outside these countries goes on. The person and the "
      + "administrators are emailed, and it is listed on \"To review\".");
  });
});
