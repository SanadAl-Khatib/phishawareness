"""One text longer than its column stops nothing but itself: length_cases.py on SQLite, which keeps any length
(test_postgres.py runs them on Postgres, which refuses it) - and the schemas' lengths held to the columns'."""
import pytest

pytest.register_assert_rewrite("app.tests.length_cases")

from app.api import schemas as s  # noqa: E402
from app.api.manage import directory, gophish  # noqa: E402
from app.db import models as m  # noqa: E402
from app.tests import length_cases as cases  # noqa: E402


@pytest.mark.parametrize("case", cases.CASES, ids=lambda case: case.__name__)
def test_a_text_longer_than_its_column(fresh_db, case):
    case()


E, C, T = m.Employee, m.Campaign, m.Tenant
SAME = [
    *((of, name, getattr(E, name)) for of in (s.EmployeeCreate, s.EmployeeUpdate)
      for name in ("full_name", "email", "department", "job_title", "manager_email", "office_location",
                   "primary_tools")),
    *((of, "external_ref", C.external_ref) for of in (s.CampaignCreate, s.CampaignUpdate,
                                                      s.LinkGoPhishRequest)),
    *((of, "name", C.name) for of in (s.CampaignCreate, s.CampaignUpdate, gophish.LaunchCampaignIn)),
    (s.GoPhishConfigIn, "base_url", T.gophish_base_url),
    (directory.EntraConfigIn, "tenant_id", T.entra_tenant_id),
    (directory.EntraConfigIn, "client_id", T.entra_client_id),
    *((directory.LdapConfigIn, name, getattr(T, f"ldap_{name}")) for name in ("uri", "bind_dn", "base_dn",
                                                                              "user_filter"))]


@pytest.mark.parametrize("schema, name, column", SAME, ids=lambda x: getattr(x, "__name__", str(x)))
def test_what_a_request_may_send_is_what_its_column_holds(schema, name, column):
    [most] = [c.max_length for c in schema.model_fields[name].metadata if hasattr(c, "max_length")]
    assert most == column.type.length
