"""The local runs' landing route - the traced link's page and its beacon, on this PC only (Phase 9c, area R:
R4, PLAN_PHASE9C_BUILD.md section 7; decisions 3, 18, 19; N3110, N3111).

`/sim/l?rid=` and `/sim/beacon.js`, outside `/api/v1`; it answers only a request from this PC whose Host is
the landing base's own (SR-06). Mounted by the shell (S4) with no route yet: R's batches add them here.
"""
from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(prefix="/sim", tags=["simulations-landing"])
