"""Checks for hauling catalog migration and pickup-aware routing."""

import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from local_plugins.star_citizen_hauling.catalog import BOX_SIZES, Catalog, _reward_from_header
from local_plugins.star_citizen_hauling.chart_sources import download_chart
from local_plugins.star_citizen_hauling.routing import Chart, _solve, plan_route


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


class DiscordBotTests(unittest.IsolatedAsyncioTestCase):
    def test_console_restores_for_token_prompt_and_uncaught_errors(self):
        try:
            from local_plugins.star_citizen_hauling import discord_bot
        except ImportError:
            self.skipTest("Optional Discord bot dependencies are not installed.")

        arguments = ["discord_bot.py", "--guild-id", "123", "--owner-id", "456",
                     "--origin", "http://127.0.0.1:9100", "--minimized-console"]
        with (
            patch.object(discord_bot.sys, "argv", arguments),
            patch.object(discord_bot, "_set_console_window") as show,
            patch.object(discord_bot, "getpass", return_value=" fixture-token ") as prompt,
            patch.object(discord_bot, "run", new_callable=AsyncMock) as run,
            patch.dict(os.environ, {"HAULING_DISCORD_BOT_TOKEN": ""}),
        ):
            discord_bot.main()
            prompt.assert_called_once()
            self.assertEqual([call.args[0] for call in show.call_args_list],
                             [discord_bot._SW_RESTORE, discord_bot._SW_SHOWMINNOACTIVE])
            self.assertEqual(run.await_args.args[1], "fixture-token")

            show.reset_mock()
            prompt.reset_mock()
            with patch.dict(os.environ, {"HAULING_DISCORD_BOT_TOKEN": "fixture-token"}):
                discord_bot.main()
            prompt.assert_not_called()
            show.assert_not_called()

        failure = RuntimeError("fixture failure")
        with (
            patch.object(discord_bot, "_set_console_window") as show,
            patch.object(discord_bot.sys, "__excepthook__") as report,
            patch.object(discord_bot, "_pause_on_exit_error") as pause,
        ):
            discord_bot._console_exception_hook(type(failure), failure, None)
        show.assert_called_once_with(discord_bot._SW_RESTORE)
        report.assert_called_once_with(type(failure), failure, None)
        pause.assert_called_once()

    async def test_remembers_the_owner_selected_destination_after_restart(self):
        try:
            from local_plugins.star_citizen_hauling import discord_bot
        except ImportError:
            self.skipTest("Optional Discord bot dependencies are not installed.")

        discord = discord_bot.discord
        guild_id, owner_id, application_id = 123, 456, 789
        channel = Mock(spec=discord.Thread)
        channel.id = 321
        channel.guild = SimpleNamespace(id=guild_id, me=object())
        channel.mention = "<#321>"
        permissions = discord.Permissions(view_channel=True, send_messages_in_threads=True, attach_files=True)
        channel.permissions_for.return_value = permissions
        interaction = SimpleNamespace(
            channel=channel, guild_id=guild_id, user=SimpleNamespace(id=987),
            app_permissions=permissions, response=SimpleNamespace(send_message=AsyncMock()),
        )

        with tempfile.TemporaryDirectory() as directory:
            state_dir = Path(directory) / "sc-hauling"

            def new_bot(owner=owner_id):
                bot = discord_bot.HaulingBot(guild_id, owner, state_dir)
                bot._connection.application_id = application_id
                return bot

            async with new_bot() as bot:
                await bot.hauling_here(interaction)
                self.assertIsNone(bot.destination)
                self.assertFalse(state_dir.exists())
                interaction.user.id = owner_id
                await bot.hauling_here(interaction)
                self.assertIs(bot.destination, channel)

            async with new_bot() as restarted:
                with patch.object(restarted, "get_channel", return_value=None), patch.object(
                    restarted, "fetch_channel", new_callable=AsyncMock, return_value=channel,
                ) as fetch:
                    await restarted._restore_destination()
                    fetch.assert_awaited_once_with(channel.id)
                self.assertIs(restarted.destination, channel)

            async with new_bot(owner=987) as other_owner:
                await other_owner._restore_destination()
                self.assertIsNone(other_owner.destination)

            permissions.attach_files = False
            async with new_bot() as unprivileged:
                with patch.object(unprivileged, "get_channel", return_value=channel), patch("builtins.print"):
                    await unprivileged._restore_destination()
                self.assertIsNone(unprivileged.destination)

    async def test_pairing_is_discoverable_only_from_the_configured_origin(self):
        try:
            from aiohttp.test_utils import TestClient, TestServer

            from local_plugins.star_citizen_hauling import discord_bot
        except ImportError:
            self.skipTest("Optional Discord bot dependencies are not installed.")

        origin = "http://127.0.0.1:9100"
        bot = SimpleNamespace(is_ready=lambda: True, destination=None)
        async with TestClient(TestServer(discord_bot.upload_app(bot, origin, "test-key"))) as client:
            host = f"{discord_bot.HOST}:{discord_bot.PORT}"
            async with client.get("/pair", headers={"Host": host}) as response:
                self.assertEqual(response.status, 403)
            async with client.get("/pair", headers={"Host": host, "Origin": "http://127.0.0.1:9101"}) as response:
                self.assertEqual(response.status, 403)
                self.assertNotIn("Access-Control-Allow-Origin", response.headers)
            async with client.get("/pair", headers={"Host": "localhost:8766", "Origin": origin}) as response:
                self.assertEqual(response.status, 403)

            headers = {"Host": host, "Origin": origin}
            async with client.get("/pair", headers=headers) as response:
                self.assertEqual(response.status, 200)
                self.assertEqual(response.headers["Access-Control-Allow-Origin"], origin)
                self.assertEqual(response.headers["Cache-Control"], "no-store")
                self.assertEqual(await response.json(), {"key": "test-key", "ready": True, "channel": None})
            async with client.get("/destination", headers=headers) as response:
                self.assertEqual(response.status, 401)
            async with client.post("/upload", headers=headers) as response:
                self.assertEqual(response.status, 401)
            async with client.get("/destination", headers={**headers, "X-Hauling-Key": "test-key"}) as response:
                self.assertEqual(response.status, 409)


class RouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parents[1] / "local_plugins" / "star_citizen_hauling" / "chart.json"
        cls.chart = Chart(json.loads(path.read_bytes()))

    def test_online_chart_combines_pinned_navigation_markers_and_surface_coordinates(self):
        dumpers = "Sinedrone-Sentinel/dumpers_repo"
        quantum = "Sammmy1036/Quantum"
        revision, supplement = "a" * 40, "b" * 40
        root = f"https://raw.githubusercontent.com/{dumpers}/{revision}/src/data"
        systems = [{"id": name.lower(), "name": name} for name in ("Stanton", "Pyro", "Nyx")]
        microtech = {"id": "stanton:microtech", "system": "stanton", "name": "microTech",
                     "kind": "planet", "aliases": [], "x": 100, "y": 200, "z": 10}
        links = [{"depart": "nyx:gateway", "arrive": "pyro:gateway"}]
        responses = {
            f"https://api.github.com/repos/{dumpers}/commits/main": {"sha": revision},
            f"https://api.github.com/repos/{quantum}/commits/main": {"sha": supplement},
            f"{root}/nav-systems.json": {"systems": systems, "points": [microtech], "links": links},
            f"{root}/game-build-version.json": {"launcherVersion": "Test Live"},
            f"https://raw.githubusercontent.com/{quantum}/{supplement}/locations.json": {
                "locations": [
                    {"name": name, "body": "microTech", "system": "Stanton", "pos": [2, 3, 4]}
                    for name in ("Covalex Distribution Centre S4DC05", "Greycat Stanton IV Production Complex-A")
                ],
            },
        }
        for system in systems:
            ident = system["id"]
            marker = {**microtech, "id": ident + ":gateway", "kind": "gateway", "x": 0}
            responses[f"{root}/star-maps/{ident}.json"] = {
                "id": ident, "markers": [marker, {**microtech, "x": 999}, {**marker, "id": "star", "kind": "star"}],
            }
        result = download_chart(responses.__getitem__)
        chart = Chart(result)
        self.assertEqual(chart.points["stanton:microtech"]["x"], 100)
        self.assertNotIn("star", chart.points)
        self.assertEqual(chart.links, {("nyx:gateway", "pyro:gateway")})
        site = chart.points[chart.resolve("S4DC05")]
        self.assertEqual((site["x"], site["y"], site["z"]), (98, 197, 14))
        self.assertEqual((result["source"]["revision"], result["source"]["build"]), (revision, "Test Live"))

    def test_search_improves_on_nearest_neighbor_when_it_can_prove_the_route(self):
        coordinates = (0, 1, -2, 100)
        costs = [[(abs(a - b), 0) for b in coordinates] for a in coordinates]
        route, exact = _solve(costs, {1: 1, 2: 2}, [(3, 3)])
        self.assertTrue(exact)
        self.assertEqual([state[0] for state in route], [0, 2, 1, 3])
        with patch("local_plugins.star_citizen_hauling.routing._SEARCH_LIMIT", 1):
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

    def test_settlement_uses_named_body_as_its_default_chart_proxy(self):
        beach = "Chawla's Beach on Pyro IV"
        outpost = "Another settlement (Pyro IV)"
        tasks = [contract("Scrap", outpost, beach)]
        route = plan_route(self.chart, "Pyro IV", tasks, {})
        self.assertEqual([visit["location"] for visit in route["visits"]],
                         ["Pyro IV (Pyro)", beach, outpost])
        self.assertEqual(dict(route["proxies"]), {beach: "Pyro IV (Pyro)", outpost: "Pyro IV (Pyro)"})
        self.assertEqual(route["visits"][1]["pickup"], ["Scrap"])
        self.assertEqual(route["visits"][2]["dropoff"], ["Scrap"])

        override = plan_route(self.chart, "Pyro IV", tasks, {beach: "Vatra"})
        self.assertEqual(dict(override["proxies"])[beach], "Vatra (Pyro)")
        self.assertNotEqual(override["distance_m"], route["distance_m"])

    def test_charted_stop_takes_precedence_over_the_body_named_in_the_ocr(self):
        route = plan_route(self.chart, "Pyro IV", [
            contract("Scrap", "Pyro IV", "Ruin Station above Pyro VI"),
        ], {})
        self.assertEqual(route["visits"][1]["location"], "Ruin Station (Pyro)")
        self.assertEqual(route["proxies"], [])

    def test_numbered_planets_and_ocr_variant_resolve_to_chart_names(self):
        cases = {
            "Bueno Ravine on Pyro III": "Bloom (Pyro)",
            "Shepherd's Rest on Pyro IIIl": "Bloom (Pyro)",
            "Canard View on Pyro VI": "Terminus (Pyro)",
            "Unknown stop on Pyro II": "Monox (Pyro)",
            "Unknown stop on Stanton IV": "microTech (Stanton)",
        }
        for location, proxy in cases.items():
            with self.subTest(location=location):
                route = plan_route(self.chart, "Port Tressler", [contract("Scrap", "Port Tressler", location)], {})
                self.assertEqual(dict(route["proxies"]), {location: proxy})
                self.assertEqual(route["visits"][1]["location"], location)
        self.assertIsNone(self.chart.proxy_for("Unknown stop on Pyro VII"))

    def test_lagrange_deliveries_resolve_to_stations_or_independent_proxies(self):
        start = "Port Tressler"
        destinations = {
            "Red Crossroads Station at microTech's L4 Lagrange point": "MIC-L4 Red Crossroads Station (Stanton)",
            "Shallow Frontier Station at microTech's L1 Lagrange point": "MIC-L1 Shallow Frontier Station (Stanton)",
            "Long Forest Station at microTech's L2 Lagrange point": "MIC-L2 Long Forest Station (Stanton)",
        }
        jobs = [contract("Scrap", destination, start) for destination in destinations]
        route = plan_route(self.chart, start, jobs, {})
        self.assertEqual({visit["location"] for visit in route["visits"] if visit["dropoff"]}, set(destinations.values()))
        self.assertFalse(route["proxies"])

        uncharted = "Unknown depot at microTech’s L4 Lagrange point"
        job = contract("Waste", uncharted, start)
        route = plan_route(self.chart, start, [job], {})
        self.assertEqual(dict(route["proxies"]), {uncharted: "MIC L4 (Stanton)"})
        self.assertEqual(route["visits"][-1]["location"], uncharted)
        manual = plan_route(self.chart, start, [job], {uncharted: "ARC L4 (Stanton)"})
        self.assertEqual(dict(manual["proxies"]), {uncharted: "ARC L4 (Stanton)"})
        self.assertEqual(self.chart.resolve("ARC L4 (Stanton)"), "stanton:arc-l4")

    def test_pickup_quantities_split_evenly_and_keep_stated_amounts(self):
        locations = ["Port Tressler", "Everus Harbor", "Baijini Point"]
        task = contract("Scrap", "Seraphim Station", *locations)
        delivery = task["deliveries"][0]
        delivery["scu"] = 11
        for capacity in (None, 8):
            for stated, expected in ((None, [4, 4, 3]), (6, [6, 3, 2])):
                with self.subTest(capacity=capacity, stated=stated):
                    delivery["pickups"][0]["scu"] = stated
                    route = plan_route(self.chart, locations[0], [task], {}, capacity=capacity, box_sizes=BOX_SIZES)
                    pickups = {self.chart.label(self.chart.resolve(place)): 0 for place in locations}
                    for visit in route["visits"]:
                        for action in visit["cargo"]:
                            if action["direction"] == "Pickup":
                                pickups[visit["location"]] += action["scu"]
                                self.assertEqual(action["inferred"], stated is None or visit["location"] != "Port Tressler (Stanton)")
                    self.assertEqual(list(pickups.values()), expected)
                    self.assertEqual(sum(action["scu"] for visit in route["visits"] for action in visit["cargo"]
                                         if action["direction"] == "Drop-off"), 11)

    def test_ship_capacity_splits_one_shipment_into_numberable_visits(self):
        source, destination = "Port Tressler", "Covalex Distribution Center S4DC05"
        task = contract("Scrap", destination, source)
        task["max_box_scu"] = 32
        task["deliveries"][0]["scu"] = 80
        capacity = 40
        plan = plan_route(self.chart, source, [task], {}, capacity=capacity, box_sizes=BOX_SIZES)
        visits = plan["visits"]
        self.assertTrue(plan["exact"])
        self.assertEqual([visit["load_scu"] for visit in visits], [40, 0, 40, 0])
        self.assertEqual(visits[0]["location"], visits[2]["location"])
        self.assertEqual(visits[1]["location"], visits[3]["location"])
        for visit, direction in zip(visits, ["Pickup", "Drop-off", "Pickup", "Drop-off"]):
            self.assertEqual([(action["direction"], action["scu"]) for action in visit["cargo"]],
                             [(direction, 32), (direction, 8)])
        unlimited = plan_route(self.chart, source, [task], {})
        self.assertEqual(len(unlimited["visits"]), 2)
        self.assertEqual(unlimited["visits"][0]["cargo"][0]["scu"], 80)

    def test_capacity_route_combines_loads_and_delivers_partial_multi_source_cargo(self):
        source = "Port Tressler"
        other = "Greycat Stanton IV Production Complex-A"
        destination = "Covalex Distribution Center S4DC05"
        task = contract("Scrap", destination, source, other)
        task["id"] = 3
        delivery = task["deliveries"][0]
        delivery["scu"] = 12
        delivery["pickups"][0]["scu"] = 8
        second = contract("Waste", destination, other)
        second["deliveries"][0]["scu"] = 4
        with patch("local_plugins.star_citizen_hauling.routing._SEARCH_LIMIT", 1):
            plan = plan_route(self.chart, source, [task, second], {}, capacity=8,
                              box_limits={"3": 4}, box_sizes=BOX_SIZES)
        visits = plan["visits"]
        self.assertFalse(plan["exact"])
        self.assertEqual([visit["load_scu"] for visit in visits], [8, 0, 8, 0])
        self.assertEqual(visits[0]["cargo"][0]["boxes"], {4: 2})
        self.assertEqual(sum(action["scu"] for visit in visits for action in visit["cargo"]
                             if action["direction"] == "Drop-off"), 16)
        self.assertTrue(next(action for action in visits[2]["cargo"] if action["commodity"] == "Scrap")["inferred"])

        delivery["pickups"][0]["scu"] = 13
        with self.assertRaisesRegex(ValueError, "matching delivery and pickup quantities for Scrap"):
            plan_route(self.chart, source, [task], {}, capacity=8, box_sizes=BOX_SIZES)


if __name__ == "__main__":
    unittest.main()
