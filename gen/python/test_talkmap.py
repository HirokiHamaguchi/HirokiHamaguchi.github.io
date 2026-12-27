import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from .talkmap import add_location, maps_url, talkmap


class TalkMapTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.data = self.root / "gen/json"
        self.data.mkdir(parents=True)
        self.output = self.root / "files/talkmap/org-locations.js"
        self.venues = {
            "north": {"name": "North", "lat": 35, "lon": 135},
            "south": {"name": "South", "lat": 34, "lon": 135},
        }

    def generate(self, talks):
        for filename, data in (("talks", talks), ("locations", self.venues)):
            (self.data / f"{filename}.json").write_text(json.dumps(data), encoding="utf-8")
        with patch("socket.getaddrinfo", side_effect=AssertionError("Network access")):
            talkmap(str(self.root))
        return json.loads(self.output.read_text().removeprefix("var addressPoints = ").strip()[:-1])

    def test_unique_campuses_in_first_visit_order(self):
        talks = [
            {"date": date, "location": "University", "location_id": key}
            for date, key in (("2026", "south"), ("2025", "north"), ("2027", "north"))
        ]
        expected = [["North", 35, 135], ["South", 34, 135]]
        self.assertEqual(self.generate(talks), expected)
        self.assertNotIn(b"\r", self.output.read_bytes())
        with patch.object(Path, "write_bytes", side_effect=AssertionError("Rewrote file")):
            self.assertEqual(self.generate(talks[::-1]), expected)

    def test_missing_venues_warn_without_dropping_known_markers(self):
        with self.assertWarnsRegex(UserWarning, "location_id"):
            points = self.generate([
                {"date": "2024", "location": "Unknown"},
                {"date": "2025", "location_id": "missing"},
                {"date": "2026", "location_id": "south"},
            ])
        self.assertEqual(points, [["South", 34, 135]])

    def test_invalid_coordinate_preserves_previous_output(self):
        talks = [{"date": "2025", "location_id": "north"}]
        self.generate(talks)
        original = self.output.read_bytes()
        for field, bad in (("lat", 91), ("lon", -181), ("lat", True), ("lon", None)):
            with self.subTest(field=field, value=bad):
                with patch.dict(self.venues["north"], {field: bad}):
                    with self.assertRaisesRegex(ValueError, field):
                        self.generate(talks)
                self.assertEqual(self.output.read_bytes(), original)

    def prepare_empty_map(self):
        self.venues = {}
        with self.assertWarnsRegex(UserWarning, "north"):
            self.assertEqual(self.generate([{
                "date": "2026", "location": "University", "location_id": "north",
                "location_query": "University North",
            }]), [])

    def test_maps_urls(self):
        self.assertEqual(maps_url("University & North"),
                         "https://www.google.com/maps/search/?api=1&query=University+%26+North")
        self.assertTrue(maps_url("35.1,135.2").endswith("query=35.1%2C135.2"))

    @patch("builtins.print")
    def test_register_one_and_correct_coordinates(self, _print):
        self.prepare_empty_map()
        answers = ["1", "nan,0", "135,35", "35,135", "", "r", "35.1, 135.2", "", "y"]
        with patch("builtins.input", side_effect=answers), patch(
            "socket.getaddrinfo", side_effect=AssertionError("Network access")
        ):
            add_location(self.root)
        saved = json.loads((self.data / "locations.json").read_bytes())
        self.assertEqual(saved, {"north": {"name": "University North", "lat": 35.1, "lon": 135.2}})
        data = self.output.read_text().removeprefix("var addressPoints = ").strip()[:-1]
        self.assertEqual(json.loads(data), [["University North", 35.1, 135.2]])
        with self.assertRaises(ValueError):
            add_location(self.root, "north")

    @patch("builtins.print")
    def test_cancel_without_saving(self, _print):
        self.prepare_empty_map()
        with patch("builtins.input", side_effect=["north", "35,135", "North", ""]):
            add_location(self.root)
        self.assertEqual((self.data / "locations.json").read_bytes(), b"{}")
        self.assertEqual(self.output.read_bytes(), b"var addressPoints = [];\n")
