"""safepath — one helper for every user-given path the engine joins onto a folder.

    from safepath import inside, SafePathError
    png = inside(proj / ".map", f"{screen}.png")       # raises SafePathError on anything that could escape

A name taken from a storyboard, a feedback paste, a review page or an archive member is a relative path below one
root, written with forward slashes. `inside(root, rel)` refuses, before touching the disk:
  empty names, NUL or other control characters, absolute paths ("/x", "\\\\server\\x"), Windows drives ("C:x"),
  backslashes, percent-encoding ("%2e%2e" is ".." to anything that decodes it later), "." and ".." segments,
  empty segments ("a//b", "trailing/"), and URLs ("file:…", "http://…");
then resolves the joined path (following symlinks) and refuses it unless it is still inside the resolved root, so a
symlink that points out of the root is refused too. `check(rel)` is the same table without the disk.

Idea seen in Graphite (MIT/Apache-2.0): one validator and one table of hostile paths every backend must refuse.
Pure except `inside`'s final resolve.
"""
from __future__ import annotations

import re
from pathlib import Path


class SafePathError(ValueError):
    pass


_DRIVE = re.compile(r"^[A-Za-z]:")
_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def check(rel: str) -> str:
    """The relative path if it is plain (see the module doc), else SafePathError naming the rule and the fix."""
    def bad(why: str) -> SafePathError:
        return SafePathError(f"unsafe path {rel!r}: {why}\n  fix: give a plain relative name like 'Board.png' or "
                             "'scenes/s01.html' (forward slashes, no '..')")
    if not isinstance(rel, str) or rel == "":
        raise bad("empty")
    if _CONTROL.search(rel):
        raise bad("contains a NUL or control character")
    if "\\" in rel:
        raise bad("contains a backslash")
    if rel.startswith("/"):
        raise bad("is absolute")
    if _DRIVE.match(rel):
        raise bad("names a Windows drive")
    if _SCHEME.match(rel):
        raise bad("is a URL")
    if "%" in rel:
        raise bad("is percent-encoded (decoded later it could mean '..' or '/')")
    for seg in rel.split("/"):
        if seg == "":
            raise bad("has an empty segment ('//' or a trailing '/')")
        if seg in (".", ".."):
            raise bad(f"has a '{seg}' segment")
    return rel


def inside(root: str | Path, rel: str) -> Path:
    """root/rel, resolved, guaranteed to lie inside the resolved root (symlinks followed). Does not need to exist."""
    check(rel)
    base = Path(root).resolve()
    p = (base / rel).resolve()
    if p != base and base not in p.parents:
        raise SafePathError(f"unsafe path {rel!r}: resolves to {p}, outside {base} (a symlink points out)\n"
                            "  fix: copy the file into the folder instead of linking to it")
    return p
