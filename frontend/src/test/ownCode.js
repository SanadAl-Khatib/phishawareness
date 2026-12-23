// The code of the signed-in person's OWN authenticator that a change asks for (the user's word at the gate, 23 December
// 2026): an invitation, a new organisation, a service token, a new secret, someone's two-step sign-in reset. One place
// to fill it in for every test of those forms.
import { screen, waitFor, within } from "@testing-library/react";
import { expect } from "vitest";

export const OWN_CODE = "Code from your own authenticator app";
export const OWN_CODE_HINT = "It proves that it is you doing this. Each code works once: after your sign-in or another "
  + "change, wait for the next one. A recovery code does not work here.";
export const WRONG_SAID = "That code is not right. Type the code your authenticator app shows now.";
export const WRONG = { status: 403, body: { detail: WRONG_SAID, code: "wrong_code" } };
export const LOCKED_SAID = "Too many wrong codes for this account - codes are not checked again for a while.";
export const CODE_FIRST = "This network needed your code first, so nothing was changed - type the next code your app "
  + "shows.";

export const typeOwnCode = (user, code = "123456") => user.type(screen.getByLabelText(OWN_CODE), code);

// The dialog a secret's Rotate or Generate opens - `label`: the secret's name in its row
export const secretDialog = (label) => screen.findByRole("dialog", { name: new RegExp(`^(Rotate|Generate) ${label}\\?$`) });
const sending = (dialog) => within(dialog).getByRole("button", { name: /^(Rotate|Generate)$/ });
// ... answered with a code; the dialog, still there while the server has not answered
export async function answerSecret(user, label, code = "123456") {
  const dialog = await secretDialog(label);
  await user.type(within(dialog).getByLabelText(OWN_CODE), code);
  await user.click(sending(dialog));
  return dialog;
}
// A secret's row button pressed, the code given, and the dialog gone: the value was made
export async function makeSecret(user, label, code = "123456") {
  const row = (await screen.findByText(label)).closest(".int-row");
  await user.click(within(row).getByRole("button", { name: new RegExp(`^(Rotate|Generate) ${label}$`) }));
  await answerSecret(user, label, code);
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
}
