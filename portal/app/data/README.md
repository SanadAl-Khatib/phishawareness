# Bundled data

## common_passwords.txt.gz

The list of common and leaked passwords the portal's password policy refuses
(`app/accounts/passwords.py`, Phase 5c, decision D). It is always checked,
and it is the ONLY breach check when Have I Been Pwned cannot be reached or
`PORTAL_PASSWORD_BREACH_CHECK=local`.

**A byte-identical copy of `backend/app/data/common_passwords.txt.gz`**
(Phase 5c Gate 1, Q4: the portal is self-contained). A test compares the two;
rebuild the backend's file and copy it here - never change only one.

| | |
|---|---|
| Source | [SecLists](https://github.com/danielmiessler/SecLists) `Passwords/Common-Credentials/Pwdb_top-10000000.txt` |
| Source commit | `12274c98fdebe98c7a7284914436a472ed469aed` (2025-03-22) |
| Source file | 94,461,698 bytes, 10,000,000 lines, SHA-256 `18dc49ca32b62455a61e3398f4ab9f93eb700ff142fa0d4b9fd11a727f3b80e4` |
| Licence | MIT - see `SECLISTS_LICENSE` (copyright (c) 2018 Daniel Miessler) |
| Kept | 702,091 entries |
| This file | 4,142,919 bytes, SHA-256 `42dfa9b9a3cb49c630cecb3d9069add70eb689b87df94519f0755782ea701b6d` |

**What was kept:** every entry NFKC-normalised and case-folded (the policy
compares a new password the same way), entries shorter than 12 characters
dropped (the policy refuses those by length first, and case-folding never
shortens a string, so none of them could match a password that passes the
length rule), duplicates merged, sorted, one entry per line separated by
`\n` only - a few leaked passwords contain other line-break characters, so
never read this file with `str.splitlines()`.

**Rebuild** (byte-identical): in `backend/`, download the source file at the
commit above and run `python scripts/build_password_list.py
Pwdb_top-10000000.txt` (the script refuses a file with a different SHA-256),
then copy the result here.
