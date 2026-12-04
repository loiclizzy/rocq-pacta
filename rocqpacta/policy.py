"""The project's trust policy (trust.json)."""

from __future__ import annotations

import hashlib
import json
import posixpath
import re
from dataclasses import dataclass
from pathlib import Path
from typing import List

POLICY_FILE = "trust.json"

# Names end up inside a generated .v file, so they must be plain qualified
# identifiers: no spaces, quotes or dots that could end a sentence.
_IDENT = r"[^\W\d][\w']*"
QUALID = re.compile(r"^%s(\.%s)+$" % (_IDENT, _IDENT))
MODULE = re.compile(r"^%s(\.%s)*$" % (_IDENT, _IDENT))

_DEFAULTS = {
    "coqproject": "_CoqProject",
    "theorems": None,
    "spec_modules": [],
    "subjects": [],
    "trusted_libraries": ["Corelib", "Stdlib"],
    "allowed_axioms": [],
    "allowed_rocq_args": [],
    "allowed_plugins": [],
    "agent_paths": [],
}


class PolicyError(Exception):
    pass


def _under(name: str, prefixes: List[str]) -> bool:
    return any(name == p or name.startswith(p + ".") for p in prefixes)


@dataclass
class Policy:
    path: Path
    coqproject: str
    theorems: List[str]
    spec_modules: List[str]
    subjects: List[str]
    trusted_libraries: List[str]
    allowed_axioms: List[str]
    allowed_rocq_args: List[str]
    allowed_plugins: List[str]
    agent_paths: List[str]
    digest: str
    # True for the policy of a project that has no trust.json yet: enough to
    # build it and work on its proofs, with no theorem audited and nothing a
    # sign-off could refer to.
    draft: bool = False

    @classmethod
    def load(cls, project: Path) -> "Policy":
        path = project / POLICY_FILE
        if not path.is_file():
            raise PolicyError("no %s in %s" % (POLICY_FILE, project))
        raw = path.read_bytes()
        try:
            data = json.loads(raw.decode("utf-8"))
        except ValueError as exc:
            raise PolicyError("%s is not valid JSON: %s" % (path, exc))
        if not isinstance(data, dict):
            raise PolicyError("%s must contain a JSON object" % path)

        # A typo in a policy key must not silently fall back to a default.
        unknown = sorted(set(data) - set(_DEFAULTS))
        if unknown:
            raise PolicyError("unknown key(s) in %s: %s" % (path, ", ".join(unknown)))

        values = {}
        for key, default in _DEFAULTS.items():
            value = data.get(key, default)
            if key == "coqproject":
                if not isinstance(value, str):
                    raise PolicyError("'coqproject' must be a string")
                # One spelling only: other code compares paths with it.
                value = posixpath.normpath(value)
                if value.startswith("/") or value == ".." or value.startswith("../"):
                    raise PolicyError("'coqproject' must be a path inside the project")
            else:
                if value is None:
                    raise PolicyError("'%s' is required in %s" % (key, path))
                if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
                    raise PolicyError("'%s' must be a list of strings" % key)
            values[key] = value

        if not values["theorems"]:
            raise PolicyError("'theorems' is empty: nothing to audit")
        for name in values["theorems"]:
            if not QUALID.match(name):
                raise PolicyError(
                    "'%s' is not a fully qualified name (expected e.g. Lib.Module.theorem)" % name
                )
        if len(set(values["theorems"])) != len(values["theorems"]):
            raise PolicyError("'theorems' contains duplicates")
        for name in values["subjects"]:
            if not QUALID.match(name):
                raise PolicyError(
                    "'%s' in 'subjects' is not a fully qualified name "
                    "(expected e.g. Lib.Module.function)" % name)
        for key in ("spec_modules", "trusted_libraries"):
            for name in values[key]:
                if not MODULE.match(name):
                    raise PolicyError("'%s' in '%s' is not a module name" % (name, key))

        for pattern in values["agent_paths"]:
            if pattern.startswith("/") or ".." in pattern.split("/"):
                raise PolicyError("'agent_paths' entries are project-relative globs: %s" % pattern)

        return cls(path=path, digest=hashlib.sha256(raw).hexdigest(), **values)

    def classify(self, library: str) -> str:
        """Who vouches for definitions in this library: 'spec' (a human reads
        them), 'trusted' (an external library taken on trust) or 'other'."""
        if _under(library, self.spec_modules):
            return "spec"
        if _under(library, self.trusted_libraries):
            return "trusted"
        return "other"
