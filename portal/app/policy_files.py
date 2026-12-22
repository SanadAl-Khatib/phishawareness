"""The uploaded policy documents: where they lie, and which can be handed out
(the final security review's po-app-7)."""
from __future__ import annotations

import os

# under the folder the portal is started from (run_portal.bat: portal/) - a stored path is relative to it
FOLDER = os.path.join("data", "policies")


def path_of(policy) -> str | None:
    """Where the document of `policy` lies, as an absolute path. None: it has
    none, its file is gone, or the path kept for it - whatever put it there -
    leads out of the folder. Both are resolved first, so neither ".." nor a
    link leads out."""
    if not policy.file_path:
        return None
    folder, path = os.path.realpath(FOLDER), os.path.realpath(policy.file_path)
    if not path.startswith(folder + os.sep) or not os.path.isfile(path):
        return None
    return path


def available(policy) -> bool | None:
    """Can the policy's document be opened? None: it has none - its text is
    all there is to read."""
    return path_of(policy) is not None if policy.file_name else None
