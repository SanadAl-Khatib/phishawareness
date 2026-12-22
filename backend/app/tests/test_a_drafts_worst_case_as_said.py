"""Phase 9c, chat 71 (Doc-d1, a found text): what a draft can cost at most, as the AI provider page and the
guide say it.

The page said "One draft's worst case is about $1.10, so a lower cap would refuse every draft", and
provider.py "about $0.92-$1.10". Neither was what the caps set aside (cost.worst_case: two attempts, each with
a fallback's run, at the table's highest rates): it is about $1.00 with no event, a little more with the
demo's four, and more the longer the events' texts are - about $1.38 with ten at their longest in Latin
letters, about $2.03 in Chinese ones, whose characters take three bytes each. So the dollar cap's floor,
$2.00, holds every draft but one of the longest in such a script, which is refused with its own sentence
(caps.COST_OVER_CAP: raise the cap).

The texts are read as files; each figure is worked out here from the code as it is."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

from app.ai import caps, claude, cost, prompt, provider

BACKEND = Path(__file__).resolve().parents[2]
ROOT = BACKEND.parent
MICRO = 1_000_000                          # millionths of a dollar in a dollar


def _set_aside(events=(), tier: int = 2, vector: str = "credential_harvest") -> float:
    """What the caps reserve for this draft, in dollars (caps.guarded's own worst case of a draft)."""
    built = prompt.build(prompt.Context("Northwind Trading Co.", "Wholesale trading and logistics", "en",
                                        tier, vector, "Finance", tuple(events)))
    return cost.worst_case(built.size, max_tokens=claude.DRAFT_MAX_TOKENS, attempts=caps.ATTEMPTS,
                           fallback=True).call / MICRO


def _longest(letter: str) -> list[prompt.Event]:
    """As many events as a draft takes, each text at its cap once cleaned - words of nine letters."""
    words = (letter * 9 + " ") * 400
    title, description, tag = (prompt._text(words, cap) for cap in (prompt.TITLE_MAX, prompt.DESCRIPTION_MAX,
                                                                    prompt.TAG_MAX))
    assert min(len(title) / prompt.TITLE_MAX, len(description) / prompt.DESCRIPTION_MAX) > 0.95
    return [prompt.Event(f"e{n}", title, description, (tag,) * prompt.TAGS_MAX, "2026-12-22")
            for n in range(prompt.EVENTS_MAX)]


@pytest.mark.parametrize("tier", [1, 2, 3])
@pytest.mark.parametrize("vector", sorted(prompt.VECTORS))
def test_a_draft_with_no_event_sets_aside_about_one_dollar(tier, vector):
    assert round(_set_aside(tier=tier, vector=vector), 2) == 1.0


def test_the_demos_events_add_two_cents_and_the_longest_ones_far_more():
    sys.path.insert(0, str(BACKEND / "scripts"))
    try:
        import demo_seed
    finally:
        sys.path.remove(str(BACKEND / "scripts"))
    demo = [prompt.Event("e", title, text, tuple(tags), "2026-12-30")
            for title, text, tags, _ in demo_seed.EVENTS]
    assert round(_set_aside(demo), 2) == 1.02
    assert round(_set_aside(_longest("n"), tier=3), 2) == 1.38
    assert round(_set_aside(_longest(chr(0x4E2D)), tier=3), 2) == 2.03       # three bytes a character


def test_the_dollar_caps_floor_holds_an_ordinary_draft_and_says_what_to_do_for_the_longest():
    floor = provider.BOUNDS["daily_cost_cap_cents"][0] / 100
    assert _set_aside() < _set_aside(_longest("n"), tier=3) < floor
    assert _set_aside(_longest(chr(0x4E2D)), tier=3) > floor
    assert "Raise the cap" in caps.REFUSALS[caps.COST_OVER_CAP].sentence


def test_the_page_the_guide_and_the_code_say_it_so():
    page = " ".join((ROOT / "frontend/src/components/AIProvider.jsx").read_text(encoding="utf-8").split())
    assert ("The most a draft can cost is set aside before it is sent: about $1.00, and more when the "
            "events' texts are long.") in page.replace('" + "', "")
    guide = " ".join((ROOT / "docs/Administration.md").read_text(encoding="utf-8").split())
    assert ("the most it could cost (about one dollar for a draft, and more when the events' texts are long)"
            in guide)
    for text in (page, guide, provider.__doc__):
        assert "1.10" not in text
