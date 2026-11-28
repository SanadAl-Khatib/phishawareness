// "Saved. The other administrators are told by email." is said only when the
// save changed the setting (Phase 7b, review FX49 - the React review's R5, the
// console half; N503). The page took a save as made whenever the answer's
// `updated_at` differed from the one it had read - also when another
// administrator had saved the same setting meanwhile, so this save wrote
// nothing and told nobody. The PUT's answer now says it: `changed` (true only
// when this save wrote the setting); the page goes by it alone, and an answer
// without it is not read as a save. Only fetch is replaced.
import { waitFor, within } from "@testing-library/react";
import { describe, expect, test } from "vitest";
import { localDateTime } from "../time.js";
import { ALERT_JO, PAGE, SAVE, page, paragraph, save, section, typeCode } from "../test/signInCountries.jsx";

const SAVED = "Saved. The other administrators are told by email. The portal follows the change within 5 minutes.";
const UNCHANGED = "Nothing was changed - the setting was already this.";
const UNREAD = "The server's answer to the save could not be read, so this page cannot tell whether the setting was "
  + "saved. Load the page again to see it.";
// what another administrator saved while this page was open: Block, at 09:00
const THEIRS = { ...ALERT_JO, mode: "block", updated_at: "2026-11-18T09:00:00Z", updated_by: "other@example.test" };

async function saveBlock(answer) {
  const { server, user } = page({ [PAGE]: { body: ALERT_JO }, [SAVE]: answer });
  const sec = await section();
  await user.click(within(sec).getByRole("radio", { name: /^Block/ }));
  await typeCode(user, sec);
  await save(user, sec);
  return { server, sec };
}

describe("whether the save changed the setting (FX49, N503)", () => {
  test("another administrator saved the same meanwhile: nothing was changed - and nobody told is said",
    async () => {
      const { server, sec } = await saveBlock({ body: { ...THEIRS, changed: false } });
      await waitFor(() => expect(within(sec).getByRole("status").textContent).toBe(UNCHANGED));
      expect(server.sent(SAVE)).toHaveLength(1);
      expect(paragraph(sec, `Last changed by other@example.test, ${localDateTime(THEIRS.updated_at)}.`))
        .not.toBeNull();
      expect(within(sec).getByRole("radio", { name: /^Block/ })).toBeChecked();
    });

  test("a save that changed it is said as saved - whatever its time", async () => {
    const { sec } = await saveBlock({ body: { ...ALERT_JO, mode: "block", changed: true } });     // same time
    await waitFor(() => expect(within(sec).getByRole("status").textContent).toBe(SAVED));
  });

  test.each([["without `changed`", undefined], ["with `changed` that is not yes or no", "yes"]])(
    "an answer %s is not read as a save", async (_, changed) => {
      const { sec } = await saveBlock({ body: { ...THEIRS, changed } });
      await waitFor(() => expect(within(sec).getByRole("alert").textContent).toBe(UNREAD));
      expect(within(sec).getByRole("status")).toBeEmptyDOMElement();
    });
});
