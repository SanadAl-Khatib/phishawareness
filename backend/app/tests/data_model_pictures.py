"""The pictures of the data model, docs/diagrams/erd*.mmd, read and held to an application's models (the
final security review's critic-10: the one of September named columns that were not there, and left out most
tables).

Used by test_data_model_pictures.py here and by the portal's test of the same name, which loads this file by
its path: nothing of either application is imported.

What a picture may say, in Mermaid's erDiagram: a table with columns stands in that picture; a table without
any, `name["name (in <file>)"]`, is only the end of a link and stands in the picture it names. A column is
`type name`, then PK, FK or both, then a short text; "encrypted" says that the model encrypts it. A link is a
foreign key, named by the column that holds it, with its ends as the models make them; a dotted one leads into
the other application's database. A line this file does not know is refused, so that a picture cannot say
something no test reads.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import UniqueConstraint

PICTURES = Path(__file__).resolve().parents[3] / "docs" / "diagrams"

# a column's type as the pictures write it, by the class SQLAlchemy has for it
TYPES = {"String": "string", "Text": "text", "Integer": "int", "BigInteger": "bigint", "Float": "float",
         "Boolean": "bool", "Date": "date", "TZDateTime": "datetime", "JSON": "json", "Enum": "enum"}

_TABLE = re.compile(r"(\w+) \{")
_COLUMN = re.compile(r'(\w+) (\w+)(?: (PK, FK|PK|FK))?(?: "([^"]+)")?')
_END = re.compile(r'(\w+)\["(\w+) \(in (\w+)\)"\]')
_LINK = re.compile(r'(\w+) (\|\||\|o)(--|\.\.)(o\{|o\|) (\w+) : "(\w+)"')


@dataclass
class Picture:
    """A column is (type, "PK" and "FK", encrypted); a link (parent, its end, the child's end, child, column);
    a dotted one (parent, child, column); an end the name of a table and the picture it stands in."""
    title: str = ""
    tables: dict[str, dict[str, tuple[str, str, bool]]] = field(default_factory=dict)
    ends: dict[str, str] = field(default_factory=dict)
    links: list[tuple[str, str, str, str, str]] = field(default_factory=list)
    dotted: list[tuple[str, str, str]] = field(default_factory=list)


def read(text: str) -> Picture:
    """What the source of one picture says."""
    found, table = Picture(), None
    head, _, body = text.partition("\nerDiagram\n")
    # in quotes: it holds a colon, and without them Mermaid draws nothing at all
    title = re.match(r'---\ntitle: "([^"\n]+)"\n---\n(?:%%.*\n?)*\Z', head)
    assert title, "the source does not begin with its title, in quotes, and lines of %%"
    found.title = title[1]
    for line in filter(None, map(str.strip, body.splitlines())):
        if line.startswith("%%"):
            continue
        if table is not None:
            if line == "}":
                table = None
                continue
            kind, name, keys, said = _fits(_COLUMN, line)
            assert name not in table, f"{name} stands twice in one table"
            table[name] = (kind, keys or "", said == "encrypted")
            assert "encrypted" not in (said or "") or said == "encrypted", line
        elif line.endswith("{"):
            [name] = _fits(_TABLE, line)
            assert name not in found.tables, f"{name} is drawn twice"
            table = found.tables[name] = {}
        elif "[" in line:
            name, shown, where = _fits(_END, line)
            assert shown == name and name not in found.ends, line
            found.ends[name] = where
        else:
            parent, one, stroke, many, child, column = _fits(_LINK, line)
            if stroke == "..":
                found.dotted.append((parent, child, column))
            else:
                found.links.append((parent, one, many, child, column))
    assert table is None, "a table that does not end"
    return found


def _fits(pattern: re.Pattern, line: str) -> tuple:
    match = pattern.fullmatch(line)
    assert match, f"not a line the pictures are written in: {line}"
    return match.groups()


def of_files(files: list[Path]) -> dict[str, Picture]:
    return {file.stem: read(file.read_text(encoding="utf-8")) for file in files}


def _is_id(column) -> bool:
    """A random id: made by the models' _uuid, or a foreign key to one."""
    made = column.default
    if made is not None and made.is_callable and made.arg.__name__ == "_uuid":
        return True
    return any(_is_id(key.column) for key in column.foreign_keys)


def _once(table, column) -> bool:
    """At most one row for each value of this foreign key: by a unique key of it alone, or of it and the
    organisation, which is its parent's too. An index with a condition (WHERE) is no such key."""
    keys = [table.primary_key.columns] + [index.columns for index in table.indexes
                                          if index.unique and not index.dialect_kwargs]
    keys += [rule.columns for rule in table.constraints if isinstance(rule, UniqueConstraint)]
    names = [{c.name for c in key} for key in keys] + ([{column.name}] if column.unique else [])
    return any(name == {column.name} or name == {column.name, "tenant_id"} for name in names)


def of_models(metadata) -> Picture:
    """The same, of the models themselves: every table, column and foreign key."""
    said = Picture()
    for table in metadata.tables.values():
        columns = said.tables[table.name] = {}
        for column in table.columns:
            # an encrypted column's class is EncryptedSecret or made from it
            secret = any(kind.__name__ == "EncryptedSecret" for kind in type(column.type).__mro__)
            kind = "string" if secret else "uuid" if _is_id(column) else TYPES[type(column.type).__name__]
            keys = ["PK"] * column.primary_key + ["FK"] * bool(column.foreign_keys)
            columns[column.name] = (kind, ", ".join(keys), secret)
            said.links += [(key.column.table.name, "|o" if column.nullable else "||",
                            "o|" if _once(table, column) else "o{", table.name, column.name)
                           for key in column.foreign_keys]
    return said


def faults(pictures: dict[str, Picture], metadata) -> list[str]:
    """Everything the pictures of one database say that its models do not, and every table and link they
    leave out."""
    models, wrong = of_models(metadata), []
    homes: dict[str, list[str]] = {name: [] for name in models.tables}
    for file, picture in pictures.items():
        for name, columns in picture.tables.items():
            if name not in models.tables:
                wrong.append(f"{file}: there is no table {name}")
                continue
            homes[name].append(file)
            wrong += [f"{file}: {name} has no column {column}" if column not in models.tables[name] else
                      f"{file}: {name}.{column} is {models.tables[name][column]}, not {said}"
                      for column, said in columns.items() if models.tables[name].get(column) != said]
            keys = {column for column, said in models.tables[name].items() if said[1]}
            wrong += [f"{file}: {name} is drawn without its key {key}" for key in sorted(keys - set(columns))]
        drawn = {(link[3], link[4]): link for link in picture.links}
        real = {(link[3], link[4]): link for link in models.links if link[3] in picture.tables}
        if len(drawn) != len(picture.links):
            wrong.append(f"{file}: a link is drawn twice")
        wrong += [f"{file}: {link} is no foreign key of the models" for link in drawn.values()
                  if link not in real.values()]
        wrong += [f"{file}: the foreign key {link} is not drawn" for link in real.values()
                  if link not in drawn.values()]
        used = {end for link in picture.links for end in (link[0], link[3])}
        used |= {end for link in picture.dotted for end in link[:2]}
        here = set(picture.tables) | set(picture.ends)
        wrong += [f"{file}: {name} is a link's end and no table of the file" for name in sorted(used - here)]
        wrong += [f"{file}: {name} is the end of no link" for name in sorted(set(picture.ends) - used)]
        wrong += [f"{file}: {name} does not stand in {where}" for name, where in picture.ends.items()
                  if where in pictures and name not in pictures[where].tables]
    return wrong + [f"{name} stands in {len(files)} pictures: {files}" for name, files in homes.items()
                    if len(files) != 1]
