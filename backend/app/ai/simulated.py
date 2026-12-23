"""The simulated provider - a draft written by no one (Phase 9c, K5 - PLAN_PHASE9C_BUILD.md 5.4; the gate's
3.2; decision 15).

Offline: no call is made, nothing leaves the PC - this module imports nothing that could. `answer(tier,
vector)`: the same answer every time for a tier and a vector (ANSWERS - six, one for each tier and the two
vectors a local run takes, decision 47), in the answer's schema. `draft(tier, vector)`: that answer passed
through the same output gate as Claude's (gate.check), as it is stored. Each is written in English whatever
the organisation's language (N3336), on no organisation's facts: fictional, with no brand, person, link,
address or number, and its Tier 3 answers are from "your manager" alone, as Claude's are (decision 4).

A simulated draft is stored with provider PROVIDER ("simulated") and shown everywhere with LABEL, "Simulated -
not written by Claude". The tests and CI use it; it is offered - never used silently - when Claude fails,
refuses or is off (the caller asks for it by name: use "simulated", R2).
"""
from __future__ import annotations

import copy

from app.ai import gate
from app.db import models as m

LABEL = "Simulated - not written by Claude"
PROVIDER = m.DraftProvider.simulated.value

ANSWERS = {
    (1, "credential_harvest"): {
        "subject": "URGENT: Your account will be closed in 24 hours!!",
        "sender_role": "Account Security Team",
        "greeting": "Hello,",
        "paragraphs": [
            "We have detected unusual activity on you're account and it will be closed in 24 hours unless "
            "you verify your details imediately.",
            "Click the button below and sign in to keep your account open. If you do not, all of your files "
            "will be lost for ever.",
        ],
        "button_label": "Verify my account now",
        "sign_off": "Regards, Account Security Team",
        "red_flags": [
            "A threat that the account will be closed within a day.",
            "Spelling mistakes such as \"imediately\" and \"you're account\".",
            "A sender team that does not match any team the organisation has.",
        ],
    },
    (1, "link_only"): {
        "subject": "Congratulations! You have won a prize",
        "sender_role": "Prize Notification Office",
        "greeting": "Hello,",
        "paragraphs": [
            "You have been selected as the winner of this month's staff prize draw!!! To see your prize and "
            "how to claim it, simply click the button below before midnight tonight.",
            "Dont miss out - prizes not claimed in time go to the next winner.",
        ],
        "button_label": "See my prize",
        "sign_off": "Best wishes, The Prize Team",
        "red_flags": [
            "A prize from a draw you never entered.",
            "Pressure to act before midnight.",
            "Careless writing, such as \"Dont\" and too many exclamation marks.",
        ],
    },
    (2, "credential_harvest"): {
        "subject": "Your staff portal password expires on Friday",
        "sender_role": "IT Service Desk",
        "greeting": "Hello,",
        "paragraphs": [
            "Our records show that the password for your staff portal account expires at the end of this "
            "week.",
            "To keep your access without interruption, please sign in through the button below and confirm "
            "your current password before Friday.",
        ],
        "button_label": "Keep my access",
        "sign_off": "Thank you, IT Service Desk",
        "red_flags": [
            "An unexpected request to sign in and confirm your password.",
            "A deadline that leaves little time to check the request.",
            "A password is changed in the staff portal itself, never from an email.",
        ],
    },
    (2, "link_only"): {
        "subject": "A document has been shared with you",
        "sender_role": "Document Sharing Service",
        "greeting": "Hello,",
        "paragraphs": [
            "A colleague in your department has shared a document with you: \"Updated team schedule for "
            "January\".",
            "Use the button below to view the document. It will be available for seven days.",
        ],
        "button_label": "View the document",
        "sign_off": "Document Sharing Service",
        "red_flags": [
            "A shared document you were not expecting.",
            "The colleague who shared it is not named.",
            "A time limit that urges you to open it at once.",
        ],
    },
    (3, "credential_harvest"): {
        "subject": "Before Thursday's review - please confirm your access",
        "sender_role": "Your manager",
        "greeting": "Hi,",
        "paragraphs": [
            "Ahead of Thursday's quarterly review I am collecting everyone's updated figures in the new "
            "reporting workspace, and I need yours in there today.",
            "Could you sign in through the button below and check that your access works? If it does not, "
            "the figures will not be ready in time for the meeting.",
            "Thanks for sorting this quickly - I know it is a busy week.",
        ],
        "button_label": "Open the workspace",
        "sign_off": "Thanks",
        "red_flags": [
            "A request that skips the usual way the team shares its figures.",
            "Pressure to act today, before you can check with your manager in person.",
            "A sign-in page reached from an email rather than from a link you already use.",
        ],
    },
    (3, "link_only"): {
        "subject": "Quick look before our meeting",
        "sender_role": "Your manager",
        "greeting": "Hi,",
        "paragraphs": [
            "I have put together some notes on the changes we discussed for next month and would like your "
            "view on them before we meet.",
            "They are in the document behind the button below - it will only take a few minutes. Let me know "
            "what you think.",
        ],
        "button_label": "Read the notes",
        "sign_off": "Thanks",
        "red_flags": [
            "A message from your manager that you were not expecting.",
            "A document you are asked to open with no word of where it is kept.",
            "Nothing in the message that only your manager would know.",
        ],
    },
}


def answer(tier: int, vector: str) -> dict:
    """The simulated answer for `tier` and `vector`, as Claude's would come (ungated) - a copy of its own."""
    found = ANSWERS.get((tier, vector))
    if found is None:
        raise ValueError(f"no simulated draft for tier {tier!r} and vector {vector!r}")
    return copy.deepcopy(found)


def draft(tier: int, vector: str) -> dict:
    """The simulated draft for `tier` and `vector`, through the output gate (gate.GateFailed as Claude's)."""
    return gate.check(answer(tier, vector))
