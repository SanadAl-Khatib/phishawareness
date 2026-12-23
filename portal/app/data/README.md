# Bundled data

## common_passwords.txt.gz

The list of common and leaked passwords that the portal's password policy
refuses (`app/accounts/passwords.py`). It is always checked. It is the only
check for leaked passwords when Have I Been Pwned cannot be reached, or with
`PORTAL_PASSWORD_BREACH_CHECK=local`.

It is a byte-identical copy of `backend/app/data/common_passwords.txt.gz`,
because the portal runs without the backend's files. A test compares the two. To
change it, build the backend's file again, copy it here, and put its new SHA-256
into `LIST_SHA256` in `app/accounts/passwords.py` of both apps. An app whose
list has another SHA-256 than its code refuses it, and no password can be set
there.

| | |
|---|---|
| Source | [SecLists](https://github.com/danielmiessler/SecLists) `Passwords/Common-Credentials/Pwdb_top-10000000.txt` |
| Source commit | `12274c98fdebe98c7a7284914436a472ed469aed` (2025-03-22) |
| Source file | 94,461,698 bytes, 10,000,000 lines, SHA-256 `18dc49ca32b62455a61e3398f4ab9f93eb700ff142fa0d4b9fd11a727f3b80e4` |
| Licence | MIT, see `SECLISTS_LICENSE` (copyright (c) 2018 Daniel Miessler) |
| Kept | 702,091 entries |
| This file | 4,142,919 bytes, SHA-256 `42dfa9b9a3cb49c630cecb3d9069add70eb689b87df94519f0755782ea701b6d` |

What was kept: every entry is NFKC-normalised and case-folded, because the
policy compares a new password the same way. Entries shorter than 12 characters
are left out: the policy refuses those by their length first, and case-folding
never shortens a text, so none of them could match a password that is long
enough. Duplicates are merged, and the rest is sorted, one entry per line. Lines
end with `\n` only. A few leaked passwords contain other line-break characters,
so never read this file with `str.splitlines()`.

To build it again, byte for byte the same, download the source file at the
commit above, run this in `backend/` with the backend's own Python 3.12, and copy
the result here:

```
.venv\Scripts\python.exe scripts\build_password_list.py Pwdb_top-10000000.txt
```

Another Python version can write other bytes (3.14 on Windows does). Both apps
refuse such a file, and then no password can be set.

The script refuses a file with a different SHA-256.
