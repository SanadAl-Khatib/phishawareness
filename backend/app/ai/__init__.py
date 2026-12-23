"""Claude, the install's AI provider (Phase 9c, area K - PLAN_PHASE9C_BUILD.md section 5).

`provider`: what the code knows of the provider without any call to it (K3-K4) - the models offered, the
form's defaults, the UTC day of the day counts, the switch AI_DRAFTS. `breaker`: whether failures in a row
stop the calls now (K6; the status asks it). `caps`: the caps reserved before each call and settled after
it, the calls in flight, and the ONE entry point every call to Claude goes through (K6). The client that
calls Claude is built here and nowhere else (K5): `sdk` - the SDK's one import, its loggers held at WARNING;
`errors` - each kind of failure; `cost` - a call's estimated cost; `client` - the factory, the only place a
client is built; `claude` - one call and its overall deadline, the stop reason read before the text.
"""
