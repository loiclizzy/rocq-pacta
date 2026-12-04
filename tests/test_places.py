"""Where the tool keeps what it makes for a project (places.py)."""

import os
import shutil
import tempfile
import unittest
from pathlib import Path

from helpers import ROOT  # noqa: F401  (puts the tool on the path)

from rocqpacta import places


class Places(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="rocq-pacta-places-")).resolve()
        self.addCleanup(shutil.rmtree, str(self.dir), True)
        saved = os.environ.get("ROCQ_PACTA_CACHE")
        os.environ["ROCQ_PACTA_CACHE"] = str(self.dir / "cache")
        self.addCleanup(lambda: os.environ.pop("ROCQ_PACTA_CACHE") if saved is None
                        else os.environ.__setitem__("ROCQ_PACTA_CACHE", saved))
        self.project = self.dir / "some project"
        self.project.mkdir()

    def test_a_project_not_set_up_is_kept_outside_and_moved_in_when_it_is(self):
        kept = places.trust_dir(self.project)
        self.assertTrue(str(kept).startswith(str(self.dir / "cache" / "projects")))
        self.assertTrue(kept.name.startswith("some-project-"))
        self.assertEqual(kept, places.outside(self.project))
        (kept / "objects" / "ab").mkdir(parents=True)
        (kept / "objects" / "ab" / "vo").write_text("compiled")
        (kept / "log").mkdir()

        (self.project / "trust.json").write_text("{}")
        self.assertEqual(places.trust_dir(self.project), self.project / ".trust")
        (self.project / ".trust" / "log").mkdir(parents=True)          # already there: left alone
        self.assertEqual(places.adopt(self.project), ["objects"])
        self.assertEqual((self.project / ".trust" / "objects" / "ab" / "vo").read_text(), "compiled")
        self.assertFalse(kept.exists())
        self.assertEqual(places.adopt(self.project), [])

    def test_two_projects_with_one_name_are_kept_apart(self):
        other = self.dir / "elsewhere" / "some project"
        other.mkdir(parents=True)
        self.assertNotEqual(places.outside(self.project), places.outside(other))


if __name__ == "__main__":
    unittest.main()
