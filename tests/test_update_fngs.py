import importlib.util
import shutil
import tempfile
import unittest
from pathlib import Path

from scripts import regenerate_data

ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "scripts" / "update_fngs.py"


def load_updater():
    spec = importlib.util.spec_from_file_location("update_fngs", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class FngOverrideTests(unittest.TestCase):
    def test_named_fng_is_distinct_from_anonymous_fngs_in_the_leaderboard(self):
        data = regenerate_data.build_data(regenerate_data.load_backblasts(), {})
        grant = next(row for row in data["leaderboard"] if row["slug"] == "fng-grant")
        self.assertEqual((grant["posts"], grant["earliest"]), (1, "2026-11-03"))

    def test_cross_over_has_two_posts_and_only_the_july_debut_counts_as_an_fng(self):
        updater = load_updater()
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / "backblasts"
            shutil.copytree(ROOT / "content" / "backblasts", archive)
            updater.BACKBLASTS_DIR = archive
            updater.main()

            posts = []
            for path in sorted(archive.glob("*.md")):
                record = updater.parse_frontmatter(path.read_text(encoding="utf-8"))
                if "cross-over" in updater.pax_slugs(record):
                    posts.append((record["date"], record["fngs"]))

        self.assertEqual(posts, [("2026-07-02", 1), ("2026-11-24", 0)])

    def test_named_fng_jacob_keeps_his_caffeine_fng_count(self):
        updater = load_updater()
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / "backblasts"
            shutil.copytree(ROOT / "content" / "backblasts", archive)
            updater.BACKBLASTS_DIR = archive
            updater.main()

            source = archive / "2026-12-12-12s-big-loop.md"
            record = updater.parse_frontmatter(source.read_text(encoding="utf-8"))

        self.assertEqual(record["fngs"], 1)

    def test_hayhay_is_recorded_as_a_downrange_guest(self):
        updater = load_updater()
        records = [
            updater.parse_frontmatter(path.read_text(encoding="utf-8"))
            for path in (ROOT / "content" / "backblasts").glob("2026-11-26-*.md")
        ]
        self.assertEqual(len(records), 1)
        self.assertIn("HayHay (Downrange)", records[0]["pax"])
        self.assertNotIn("hayhay", updater.pax_slugs(records[0]))
        self.assertEqual(records[0]["fngs"], 0)

    def test_breakfast_pizza_downrange_q_remains_zero_after_date_correction(self):
        updater = load_updater()
        source = ROOT / "content" / "backblasts" / "2026-03-26-this-is-my-coupon.md"

        with tempfile.TemporaryDirectory() as directory:
            copied = Path(directory) / source.name
            copied.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
            updater.BACKBLASTS_DIR = directory

            updater.main()

            result = copied.read_text(encoding="utf-8")

        self.assertIn("fngs: 0", result)


if __name__ == "__main__":
    unittest.main()
