"""Checks for hauling catalog migration and pickup-aware routing."""

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from tools.star_citizen_hauling.catalog import Catalog, _reward_from_header
from tools.star_citizen_hauling.routing import Chart, _solve, plan_route


def contract(name, destination, *pickups):
    return {
        "title": name, "deliveries": [{
            "commodity": name, "destination": destination,
            "pickups": [{"location": location} for location in pickups],
        }],
    }


class CatalogTests(unittest.TestCase):
    def test_reward_recovers_ocr_currency_icon_in_saved_capture(self):
        header = "Reward\n口33,250\nRookie Rank - Direct Small Cargo Haul\nContract Availability\n2h 13m"
        self.assertEqual(_reward_from_header(header), 33250)
        self.assertEqual(_reward_from_header("Reward\n103,000"), 103000)
        self.assertIsNone(_reward_from_header("Reward\nContract Availability\n2h 13m"))
        with tempfile.TemporaryDirectory() as directory:
            catalog = Catalog(Path(directory) / "catalog.sqlite3")
            ident = catalog.add({"title": "Direct Small Cargo Haul", "reward_auec": None,
                                 "ocr": {"header": header}}, b"image")
            self.assertEqual(catalog.entries()[0]["reward_auec"], 33250)
            self.assertEqual(catalog.contract(ident)["reward_auec"], 33250)
            self.assertEqual(catalog.contract(ident)["ocr"]["header"], header)

    def test_existing_captures_survive_and_ids_are_never_reused(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "catalog.sqlite3"
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("""CREATE TABLE captures (
                    id INTEGER PRIMARY KEY, captured_at TEXT NOT NULL,
                    contract TEXT NOT NULL, screenshot BLOB NOT NULL
                )""")
                db.execute("INSERT INTO captures VALUES (3, 'time', ?, ?)", ('{"title":"Old"}', b"image"))
            catalog = Catalog(path)
            self.assertEqual(catalog.entries()[0]["has_screenshot"], 1)
            self.assertEqual(catalog.delete_screenshots([3]), 1)
            self.assertFalse(catalog.screenshot(3))
            self.assertEqual(catalog.contract(3)["title"], "Old")
            ident = Catalog(path).add({"title": "New"}, b"image")
            self.assertEqual(ident, 4)
            self.assertEqual(catalog.delete_contracts([ident]), 1)
            self.assertIsNone(catalog.contract(ident))
            self.assertEqual(catalog.clear(), 1)
            self.assertEqual(catalog.add({"title": "After clear"}, b"image"), 5)


class RouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).parent / "star_citizen_hauling" / "chart.json"
        cls.chart = Chart(json.loads(path.read_bytes()))

    def test_search_improves_on_nearest_neighbor_when_it_can_prove_the_route(self):
        coordinates = (0, 1, -2, 100)
        costs = [[(abs(a - b), 0) for b in coordinates] for a in coordinates]
        route, exact = _solve(costs, {1: 1, 2: 2}, [(3, 3)])
        self.assertTrue(exact)
        self.assertEqual([state[0] for state in route], [0, 2, 1, 3])
        with patch("tools.star_citizen_hauling.routing._SEARCH_LIMIT", 1):
            route, exact = _solve(costs, {1: 1, 2: 2}, [(3, 3)])
            self.assertFalse(exact)
            self.assertEqual([state[0] for state in route], [0, 1, 2, 3])

    def test_route_uses_gateways_and_can_return_to_the_starting_stop(self):
        plan = plan_route(self.chart, "Port Tressler", [
            contract("Waste", "Ruin Station above Pyro VI", "Port Tressler"),
            contract("Scrap", "Port Tressler above microTech", "Covalex Distribution Center S4DC05",
                     "Greycat Stanton IV Production Complex-A"),
        ], {})
        visits = plan["visits"]
        self.assertTrue(plan["exact"])
        self.assertEqual(plan["jumps"], 1)
        self.assertEqual(visits[0]["pickup"], ["Waste"])
        self.assertEqual(visits[-2]["location"], visits[0]["location"])
        self.assertEqual(visits[-2]["dropoff"], ["Scrap"])
        self.assertEqual(visits[-1]["dropoff"], ["Waste"])
        self.assertEqual(visits[-1]["via"], ["Pyro Gateway (Stanton)", "Stanton Gateway (Pyro)"])

    def test_unrecognized_location_requires_a_proxy_and_stays_a_distinct_stop(self):
        task = contract("Waste", "Port Tressler", "Unknown cargo site")
        result = plan_route(self.chart, "Levski", [task], {})
        self.assertEqual(result["missing"], ["Unknown cargo site"])
        route = plan_route(self.chart, "Levski", [task], {"Unknown cargo site": "Port Tressler"})
        self.assertEqual([visit["location"] for visit in route["visits"]],
                         ["Levski (Nyx)", "Unknown cargo site", "Port Tressler (Stanton)"])


if __name__ == "__main__":
    unittest.main()
