"""Phase 9c, S4 (PLAN_PHASE9C_BUILD.md section 3; N3117; TR-21, BD-13): the shell mounts every new router
first, so the areas never edit main.py's list - each an APIRouter of its own module, at its own place: the AI
provider's install-wide (`/api/v1/ai-provider`, beside the Organisations' and like it super admin only - never
in api/manage/, whose one router is an organisation's), the local runs' and the explanations' an
organisation's, the landing route outside /api/v1. Read from main.py's source, as other tests read source
files: an empty router adds no route to look for."""
import ast
from pathlib import Path

from app.api import routes_ai_provider, routes_explain, sim_landing, sim_runs

MAIN = Path(__file__).resolve().parents[1] / "main.py"


def _mounted() -> list[str]:
    """The modules whose routers main.py includes, in its order."""
    tree = ast.parse(MAIN.read_text(encoding="utf-8"))
    named = {alias.asname or alias.name: node.module for node in tree.body if isinstance(node, ast.ImportFrom)
             for alias in node.names}
    calls = (node.value for node in tree.body if isinstance(node, ast.Expr))
    return [named[call.args[0].id] for call in calls
            if isinstance(call, ast.Call) and getattr(call.func, "attr", None) == "include_router"]


def test_each_new_router_has_its_place():
    assert routes_ai_provider.router.prefix == "/api/v1/ai-provider"
    assert sim_runs.router.prefix == "/api/v1/tenants/{tenant_id}/sim"
    assert routes_explain.router.prefix == "/api/v1/tenants/{tenant_id}"
    assert sim_landing.router.prefix == "/sim"


def test_main_mounts_each_and_the_ai_providers_beside_the_organisations():
    mounted = _mounted()
    assert {"app.api.routes_ai_provider", "app.api.sim_runs", "app.api.sim_landing",
            "app.api.routes_explain"} <= set(mounted)
    at = mounted.index("app.api.routes_organisations")
    assert mounted[at + 1] == "app.api.routes_ai_provider"
    assert len(mounted) == len(set(mounted))

