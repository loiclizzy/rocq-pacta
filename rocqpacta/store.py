"""Sign-offs: the record that a person read a trust base and accepted it.

The file lives in the repository (.trust/signoffs.json) so that every change
to it goes through version control and code review. A sign-off stores the
text the reviewer saw, which makes later diffs self-contained.
"""

from __future__ import annotations

import datetime
import json
import os
from pathlib import Path
from typing import Optional

from .closure import REVIEW_ROLES, TrustBase

SIGNOFF_FILE = ".trust/signoffs.json"
_FORMAT = "rocq-pacta-signoffs/1"


def load(root: Path) -> dict:
    path = root / SIGNOFF_FILE
    if not path.is_file():
        return {"format": _FORMAT, "signoffs": {}}
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("format") != _FORMAT:
        raise ValueError("%s has an unknown format: %r" % (path, data.get("format")))
    return data


def save(root: Path, data: dict) -> Path:
    path = root / SIGNOFF_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    os.replace(str(tmp), str(path))
    return path


def make_record(tb: TrustBase, reviewer: str, note: str, rocq_version: str,
                evidence: Optional[dict] = None) -> dict:
    """`evidence` is what evidence.digest() gives: the examples the reviewer
    was shown. It is not part of the trust hash; it lets a later reader see
    that an example has gone or says something else."""
    items = {}
    for key, item in tb.items.items():
        shown = item.role in REVIEW_ROLES
        items[key] = {
            "name": item.name,
            "role": item.role,
            "digest": item.digest,
            "text": item.text if shown else None,
            "text_explicit": item.text_explicit if shown else None,
        }
    now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
    return {
        "trust_hash": tb.trust_hash,
        "reviewer": reviewer,
        "signed_at": now.isoformat().replace("+00:00", "Z"),
        "note": note,
        "rocq_version": rocq_version,
        "statement": tb.statement,
        "statement_explicit": tb.statement_explicit,
        "statement_digest": tb.statement_digest,
        "items": items,
        "assumptions": [{"kind": a["kind"], "name": a["name"]} for a in tb.assumptions],
        "evidence": evidence or {"examples": {}},
    }


def state(record: Optional[dict], tb: TrustBase) -> str:
    """'unsigned', 'signed' (the reviewed trust base is the current one) or
    'stale' (something in it changed after the review)."""
    if record is None:
        return "unsigned"
    return "signed" if record.get("trust_hash") == tb.trust_hash else "stale"
