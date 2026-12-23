"""Shared helpers: read an upload with a hard size cap so a large file can't
exhaust memory in the parsing path, and read a CSV file at a cost that grows
with its size alone."""
from __future__ import annotations

import csv
import io
from collections.abc import Collection, Iterator

from fastapi import HTTPException, UploadFile

from app.config import settings

# what the csv module cannot read (csv.Error): a cell above its field_size_limit(), or a lone CR
UNREADABLE = ("Row {row} of the file cannot be read as CSV, so nothing was imported: a cell in it is longer "
              "than 131,072 characters - often a quotation mark that is never closed - or a line in it ends "
              "in a carriage return without a line feed.")


async def read_upload_capped(file: UploadFile) -> bytes:
    max_bytes = max(1, settings.MAX_UPLOAD_MB) * 1024 * 1024
    data = await file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise HTTPException(
            413, f"file too large (max {settings.MAX_UPLOAD_MB} MB)")
    return data


def csv_lines(raw: str) -> Iterator[list[str]]:
    """The rows of a CSV file, each as wide as it is: first its column names - row 1, there even when the
    file's first line is empty -, then every row that is not an empty line. One that cannot be read refuses
    the file, by its number."""
    number = 1
    try:
        for line in csv.reader(io.StringIO(raw)):
            if line or number == 1:
                yield line
                number += 1
    except csv.Error:
        raise HTTPException(400, UNREADABLE.format(row=number)) from None


def _named(header: list[str]) -> list[str]:
    return [name.strip().lower() for name in header]


def column_names(raw: str) -> list[str]:
    """The file's column names as an import knows them: "Full_Name " is full_name (N3843)."""
    return _named(next(csv_lines(raw), []))


def csv_rows(raw: str, columns: Collection[str]) -> Iterator[dict[str, str | None]]:
    """The rows under the column names (as column_names has them), one at a time, as csv.DictReader reads
    them - a column named twice: the last one; a cell the row does not have: None - but with those of
    `columns` alone that the file has. DictReader fills every column a row lacks, so a small file of many
    names over short rows cost its columns times its rows (Phase 9c, I-d - the last check's last-sec-1;
    N3735)."""
    lines = csv_lines(raw)
    at = {name: n for n, name in enumerate(_named(next(lines, []))) if name in columns}
    for line in lines:
        yield {name: line[n] if n < len(line) else None for name, n in at.items()}
