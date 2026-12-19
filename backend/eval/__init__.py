"""The evaluation battery: score sanity (CI's gate), tracking accuracy and email realism.

Its entries - `python scripts/run_eval.py` (CI's), `python -m eval.<module>`, the tests' imports - all import
this package first, and its import installs the Claude guard (`claude_guard`, Phase 9c - K2), the same guard
as the tests': an evaluation run builds no real Claude client and sends no request through httpx2's real
transport, keeps no ANTHROPIC_* variable, and runs with AI_DRAFTS off.
"""
from . import claude_guard

claude_guard.install()
