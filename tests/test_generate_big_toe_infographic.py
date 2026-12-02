import tempfile
import unittest
from pathlib import Path

from scripts.generate_big_toe_infographic import (
    build_infographic_data,
    render_infographic_html,
)


class BigToeInfographicDataTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.backblasts = Path(self.tempdir.name)

    def tearDown(self) -> None:
        self.tempdir.cleanup()

    def write_backblast(
        self,
        filename: str,
        *,
        date: str,
        ao: str,
        q: str,
        pax: list[str],
        total_pax: int,
        title: str = "Fixture workout",
    ) -> None:
        pax_lines = "\n".join(f"- {name}" for name in pax)
        (self.backblasts / filename).write_text(
            "\n".join(
                [
                    "---",
                    f"date: '{date}'",
                    f"title: {title}",
                    f"ao: {ao}",
                    f"q: {q}",
                    f"total_pax: {total_pax}",
                    "pax:",
                    pax_lines,
                    "---",
                    "The Thang.",
                ]
            ),
            encoding="utf-8",
        )

    def populate_fixture(self) -> None:
        self.write_backblast(
            "2024-01-02-first.md",
            date="2024-01-02",
            ao="beehive",
            q="Big Toe",
            pax=["Waco", "'404'"],
            total_pax=3,
            title="First Light",
        )
        self.write_backblast(
            "2024-01-04-second.md",
            date="2024-01-04",
            ao="ad-astra",
            q="Waco",
            pax=["Big Toe", "Dizzy", "Waco"],
            total_pax=4,
        )
        self.write_backblast(
            "2024-01-09-third.md",
            date="2024-01-09",
            ao="beehive",
            q="'404'",
            pax=["Big Toe", "Waco"],
            total_pax=3,
        )
        self.write_backblast(
            "2024-01-11-fourth.md",
            date="2024-01-11",
            ao="ad-astra",
            q="Big Toe",
            pax=["404", "Dizzy"],
            total_pax=3,
        )
        self.write_backblast(
            "2024-01-16-absence.md",
            date="2024-01-16",
            ao="beehive",
            q="Dizzy",
            pax=["Waco", "'404'"],
            total_pax=3,
        )

    def test_builds_big_toe_summary_from_archive(self) -> None:
        self.populate_fixture()

        data = build_infographic_data(self.backblasts)

        self.assertEqual(
            data["summary"],
            {
                "posts": 4,
                "qs": 2,
                "first": "2024-01-02",
                "latest": "2024-01-11",
                "cutoff": "2024-01-16",
                "eligible": 5,
                "absences": 1,
                "attendance_rate": 80.0,
                "pax_appearances": 13,
                "average_attendance": 3.25,
                "median_attendance": 3.0,
                "min_attendance": 3,
                "max_attendance": 4,
                "attendance_derived_count": 0,
                "longest_streak": {
                    "count": 4,
                    "start": "2024-01-02",
                    "end": "2024-01-11",
                },
                "people_led": 3,
                "co_attendances_led": 4,
                "unique_companions": 3,
            },
        )
        self.assertEqual(data["aos"], {"ad-astra": 2, "beehive": 2})
        self.assertEqual(data["years"], {"2024": 4})
        self.assertEqual(data["q_years"], {"2024": 2})
        self.assertEqual(data["attendance_distribution"], {"3": 3, "4": 1})

    def test_excludes_big_toe_from_companions_and_counts_featured_overlaps(self) -> None:
        self.populate_fixture()

        data = build_infographic_data(self.backblasts)

        self.assertEqual(
            data["companions"],
            [
                {"slug": "404", "count": 3},
                {"slug": "waco", "count": 3},
                {"slug": "dizzy", "count": 2},
            ],
        )
        self.assertNotIn("big-toe", {item["slug"] for item in data["companions"]})
        self.assertEqual(data["overlaps"]["404"]["shared"], 3)
        self.assertEqual(data["overlaps"]["waco"]["shared"], 3)
        self.assertEqual(data["overlaps"]["dizzy"]["shared"], 2)
        self.assertEqual(data["overlaps"]["all_four"], 0)

    def test_includes_q_in_roster_and_normalizes_numeric_names(self) -> None:
        self.populate_fixture()

        data = build_infographic_data(self.backblasts)

        first, _, third, fourth = data["workouts"]
        self.assertEqual(first["q"], "big-toe")
        self.assertIn("404", first["companions"])
        self.assertEqual(third["q"], "404")
        self.assertIn("404", fourth["companions"])

    def test_ranks_ties_without_penalty(self) -> None:
        self.populate_fixture()

        data = build_infographic_data(self.backblasts)

        self.assertEqual(
            data["rankings"],
            {"all_time_posts": 1, "all_time_qs": 1, "current_year_posts": 1},
        )

    def test_exercises_count_each_q_once_and_exclude_other_qs(self) -> None:
        self.populate_fixture()
        for name, body in {
            "first": "## The Thang\n\n- 10 Burpees\n- 5 Burpees\n",
            "second": "## The Thang\n\n- 10 Merkins\n",
            "fourth": "## The Thang\n\n- 10 Burpees\n",
        }.items():
            path = next(self.backblasts.glob(f"*-{name}.md"))
            path.write_text(path.read_text().replace("The Thang.", body))

        data = build_infographic_data(self.backblasts)

        self.assertEqual(data["exercises"], [{"name": "burpee", "count": 2}])
        self.assertIn("Top exercises", render_infographic_html(data))

    def test_empty_archive_fails_clearly(self) -> None:
        with self.assertRaisesRegex(ValueError, "No workouts found for 'big-toe'"):
            build_infographic_data(self.backblasts)

    def test_renders_one_semantic_scroll_with_embedded_data(self) -> None:
        self.populate_fixture()
        data = build_infographic_data(self.backblasts)

        rendered = render_infographic_html(data)

        self.assertIn('<main id="story">', rendered)
        for section_id in (
            "hero",
            "record",
            "attendance",
            "places",
            "companions",
            "leadership",
            "arc",
            "index",
            "finale",
        ):
            self.assertIn(f'id="{section_id}"', rendered)
        self.assertIn('<script id="infographic-data" type="application/json">', rendered)
        self.assertIn('"target":"big-toe"', rendered)
        self.assertIn("4 POSTS", rendered)
        self.assertIn("2 Qs", rendered)

    def test_renders_accessible_responsive_charts_without_booklet_controls(self) -> None:
        self.populate_fixture()

        rendered = render_infographic_html(build_infographic_data(self.backblasts))

        self.assertIn('aria-label="Attendance timeline"', rendered)
        self.assertIn('aria-label="Posts by AO"', rendered)
        self.assertIn('aria-label="Posts and Qs by year"', rendered)
        self.assertIn("@media (max-width: 760px)", rendered)
        self.assertIn("@media (prefers-reduced-motion: reduce)", rendered)
        self.assertIn("IntersectionObserver", rendered)
        self.assertNotIn("window.print", rendered)
        self.assertNotIn("reviewbar", rendered.lower())
        self.assertNotIn("booklet", rendered.lower())

    def test_escapes_script_end_tags_inside_embedded_payload(self) -> None:
        self.populate_fixture()
        data = build_infographic_data(self.backblasts)
        data["workouts"][0]["title"] = "</script><script>alert('x')</script>"

        rendered = render_infographic_html(data)

        payload = rendered.split('<script id="infographic-data" type="application/json">', 1)[1]
        payload = payload.split("</script>", 1)[0]
        self.assertNotIn("</script>", payload)
        self.assertIn("<\\/script>", payload)


if __name__ == "__main__":
    unittest.main()
