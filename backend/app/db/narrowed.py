"""The organisation as a condition of a read, or a DELETE, that is narrowed already - to some people, or to
one campaign (Phase 9c, chat 72: the fourteenth adversarial check's backend-1; the manager's N3661. The
deletes and a draft's department: chat 73, the last check's py-1; N3725)."""
from __future__ import annotations

from sqlalchemy import ColumnElement
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.sql.functions import FunctionElement


class _NoIndexTerm(FunctionElement):
    """A column as it is, that SQLite may not search an index by."""
    inherit_cache = True

    def __init__(self, column):
        super().__init__(column)
        self.type = column.type


@compiles(_NoIndexTerm)
def _as_it_is(element, compiler, **kw):
    return compiler.process(element.clauses, **kw)


@compiles(_NoIndexTerm, "sqlite")
def _unary_plus(element, compiler, **kw):
    return "+" + compiler.process(element.clauses, **kw)


def of_tenant(column, tenant_id: str) -> ColumnElement[bool]:
    """`column` (a tenant_id) is this organisation - for a read, or a DELETE, that also names its people or
    its campaign.

    SQLite has no statistics here: the application never runs ANALYZE. Given `tenant_id = ?` and `employee_id
    IN (...)`, or `campaign_id = ?`, it takes the index that starts with tenant_id and walks every row of the
    organisation for the few asked for - seconds at 12,000 people, for a read that is polled. A unary +
    changes no value; it keeps the term out of the choice of an index (SQLite's documentation, the query
    optimizer's overview: 'Disqualifying WHERE Clause Terms Using Unary-"+"'), so the people or the campaign
    are searched by and the organisation is asked of each row found. Never for a read of the whole
    organisation: there its index is the right one. Postgres has statistics, and no unary + of a text: it is
    sent the plain condition.

    In a DELETE say `synchronize_session=False`: the ORM cannot work this condition out for the objects it
    holds, and would have the database return the id of every row deleted instead."""
    return _NoIndexTerm(column) == tenant_id
