"""
The whole of Phase 5b-1 through the API alone, as a new install would live it
("done when" of the plan): the setup code on the server console -> the
emailed link -> a password -> the super administrator -> an organisation ->
its administrator's invitation -> accepted -> signed in -> an operator
invited -> "Forgot password?" -> the reset link -> signed in with the new
password. No response anywhere carries a password or a link token.
"""
import os

os.environ.setdefault("DATABASE_URL", "sqlite://")

import re  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402

from app.accounts import setup  # noqa: E402
from app.mail import mailer  # noqa: E402
from app.main import app  # noqa: E402
from app.tests.accounts import link_token, login_with, own_code, sent_mail  # noqa: E402

_CODE = re.compile(r"\b([2-9A-HJ-NP-Z]{4}(?:-[2-9A-HJ-NP-Z]{4}){3})\b")


def test_a_new_install_from_the_setup_code_to_a_password_reset(fresh_db, dev_mail, capsys):
    client = TestClient(app)
    answers = []

    def call(method, url, **kw):
        r = getattr(client, method)(url, **kw)
        answers.append(r.text)
        assert r.status_code < 300, (url, r.status_code, r.text)
        return r.json()

    def accept(email, password):
        token = link_token(sent_mail(email)[0])
        assert call("post", "/api/v1/account/link/inspect", json={"token": token})["email"] == email
        call("post", "/api/v1/account/link/complete", json={"token": token, "password": password})
        return token

    # 1. the first start prints the code; the super administrator sets up
    setup.on_startup()
    code, = _CODE.findall(capsys.readouterr().out)
    assert call("get", "/api/v1/setup/status") == {"needed": True}
    call("post", "/api/v1/setup", json={"code": code, "email": "owner@pa.test"})
    tokens = [accept("owner@pa.test", "copper-lantern-meadow-58")]
    assert call("get", "/api/v1/setup/status") == {"needed": False}
    root = {"Authorization": "Bearer " + login_with(client, "owner@pa.test",
                                                    "copper-lantern-meadow-58")}

    # 2. an organisation and its administrator
    org = call("post", "/api/v1/organisations", headers=root,
               json={"name": "Northwind Traders", "admin_email": "boss@northwind.test",
                     "code": own_code(root)})
    tokens.append(accept("boss@northwind.test", "violet-harbor-ceramic-47"))
    boss = {"Authorization": "Bearer " + login_with(client, "boss@northwind.test",
                                                    "violet-harbor-ceramic-47")}

    # 3. the administrator invites an operator, who accepts
    users = f"/api/v1/tenants/{org['id']}/manage/users"
    call("post", users, headers=boss, json={"email": "op@northwind.test", "role": "operator",
                                             "code": own_code(boss)})
    tokens.append(accept("op@northwind.test", "maple-syrup-on-tuesdays"))
    assert login_with(client, "op@northwind.test", "maple-syrup-on-tuesdays")

    # 4. the operator forgets the password and resets it
    call("post", "/api/v1/account/forgot", json={"email": "op@northwind.test"})
    assert mailer.wait_until_sent(10)
    tokens.append(accept("op@northwind.test", "quiet-river-lantern-19"))
    assert login_with(client, "op@northwind.test", "quiet-river-lantern-19")
    assert client.post("/api/v1/auth/login", data={
        "username": "op@northwind.test", "password": "maple-syrup-on-tuesdays"}).status_code == 401

    # 5. who is who, and nothing ever answered with a secret
    listed = {u["email"]: (u["role"], u["status"]) for u in call("get", users, headers=boss)}
    assert listed == {"boss@northwind.test": ("org_admin", "active"),
                      "op@northwind.test": ("operator", "active")}
    everything = " ".join(answers)
    for secret in [code, *tokens, "copper-lantern-meadow-58", "violet-harbor-ceramic-47",
                   "maple-syrup-on-tuesdays", "quiet-river-lantern-19"]:
        assert secret not in everything
