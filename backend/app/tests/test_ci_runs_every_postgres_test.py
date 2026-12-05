"""Phase 8, N1810 (the manager's call, 5 Dec): a test module that runs only on Postgres - it skips itself as
a whole unless TEST_POSTGRES_URL is set - is run by CI where the backend's Postgres tests run: the
`postgres` job of .github/workflows/ci.yml, on that job's throwaway database, from its own app's folder,
after that app's lock is installed in the job. The portal's test_nul_refused_on_postgres.py (S56-2,
N1806) was run by hand only: no job ran it.
"""
import ast
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
APPS = ("backend", "portal")
LOCK = "python -m pip install --require-hashes -r requirements-dev.txt"


def _skips_without_postgres(source: str) -> bool:
    """Does the module skip itself as a whole unless TEST_POSTGRES_URL is set, as test_postgres.py does?"""
    tree = ast.parse(source)
    return (any(isinstance(n, ast.Constant) and n.value == "TEST_POSTGRES_URL" for n in ast.walk(tree))
            and any(isinstance(n, ast.keyword) and n.arg == "allow_module_level" for n in ast.walk(tree)))


def _postgres_only():
    for app in APPS:
        for path in sorted((ROOT / app / "app" / "tests").glob("test_*.py")):
            if _skips_without_postgres(path.read_text(encoding="utf-8")):
                yield app, f"app/tests/{path.name}"


def _steps(job):
    """Each step of the job: the folder it runs in, its environment, its commands."""
    folder = job.get("defaults", {}).get("run", {}).get("working-directory", ".")
    for step in job["steps"]:
        yield (step.get("working-directory", folder), {**job.get("env", {}), **step.get("env", {})},
               [line.strip() for line in step.get("run", "").splitlines()])


def test_ci_runs_every_postgres_only_module_where_the_backends_run():
    workflow = yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))
    job = workflow["jobs"]["postgres"]
    database = job["services"]["postgres"]["env"]["POSTGRES_DB"]
    modules = list(_postgres_only())
    assert {("backend", "app/tests/test_postgres.py"),
            ("portal", "app/tests/test_nul_refused_on_postgres.py")} <= set(modules), modules
    for app, module in modules:
        installed, ran = False, False
        for folder, env, commands in _steps(job):
            installed = installed or (folder == app and LOCK in commands)
            runs = any(command.startswith(f"python -m pytest {module}") for command in commands)
            if folder == app and runs:
                ran = installed and env.get("TEST_POSTGRES_URL", "").endswith(f"/{database}")
        assert ran, (f"CI's postgres job does not run {app}/{module} from {app}/, after {app}'s lock, with "
                     f"TEST_POSTGRES_URL naming its database {database}")


ONLY_ON_POSTGRES = ('import os\nimport pytest\nPG = os.environ.get("TEST_POSTGRES_URL")\nif not PG:\n'
                    '    pytest.skip("not set", allow_module_level=True)\n')
NOT_ONLY_ON_POSTGRES = {
    "skipped as a whole for another reason": ('import sys\nimport pytest\nif sys.platform != "win32":\n'
                                              '    pytest.skip("Windows only", allow_module_level=True)\n'),
    "naming it, and run without it": 'import os\nURL = os.environ.get("TEST_POSTGRES_URL", "")\n',
}


def test_a_module_skipped_without_postgres_is_told():
    assert _skips_without_postgres(ONLY_ON_POSTGRES)


@pytest.mark.parametrize("what", NOT_ONLY_ON_POSTGRES)
def test_a_module_that_runs_without_postgres_is_not_asked_for(what):
    assert not _skips_without_postgres(NOT_ONLY_ON_POSTGRES[what])
