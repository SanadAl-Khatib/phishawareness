"""A module that lists its endpoints lists routes that are there (chat 75, H-5; N3845): api/routes.py named
two GET routes of the scores that had moved to the dashboard's module long before, and not the campaign's
link."""
import importlib
import pkgutil
import re

import app.api

NAMED = re.compile(r"^\s*(GET|POST|PUT|PATCH|DELETE)\s+(/(?:api|dev)/\S+)", re.MULTILINE)
MODULES = {found.name: importlib.import_module(found.name)
           for found in pkgutil.walk_packages(app.api.__path__, "app.api.")}


def _shape(path: str) -> str:
    return re.sub(r"\{\w+\}", "{}", path)


def _listed(module) -> set[tuple[str, str]]:
    return {(method, _shape(path)) for method, path in NAMED.findall(module.__doc__ or "")}


def _own(module) -> set[tuple[str, str]]:
    return {(method, _shape(route.path)) for route in getattr(getattr(module, "router", None), "routes", ())
            for method in getattr(route, "methods", None) or ()}


def test_every_endpoint_a_module_lists_is_a_route():
    listing = {name for name, module in MODULES.items() if _listed(module)}
    assert {"app.api.routes", "app.api.routes_dev"} <= listing
    routes = set().union(*map(_own, MODULES.values()))
    assert {name: gone for name in listing if (gone := _listed(MODULES[name]) - routes)} == {}


def test_the_first_module_lists_all_of_its_own():
    assert _listed(MODULES["app.api.routes"]) == _own(MODULES["app.api.routes"])
