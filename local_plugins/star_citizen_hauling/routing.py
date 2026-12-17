# Copyright (C) 2026 EMCS (Gremlin Ex (GEX) contributions)
#
# Written for Gremlin Ex by Muchimi
# Some portions are derived from the original 2019 Joystick Gremlin by Lionel Ott and other contributors.
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program. If not, see <https://www.gnu.org/licenses/>.

"""Chart distances and an open travelling-salesman search with cargo precedence

This computes the shortest route based on selected mission data and available cargo capacity.
The data comes from published charts and mission information within the game.


"""

import re
from collections import defaultdict
from functools import lru_cache
from heapq import heappop, heappush
from math import dist
from typing import NamedTuple

_SEARCH_LIMIT = 60_000
_CAPACITY_STEP_LIMIT = 4_000
_LOCATION_QUALIFIER = re.compile(r"\s+(?:above|at|on|orbiting)\s+", re.I)
_LAGRANGE_STATION = re.compile(r"^[a-z0-9]+[- ]L[1-5]\s+(.+)$", re.I)
_LAGRANGE_QUALIFIER = re.compile(r"^(.+?)(?:['’]s)?\s+(L[1-5])\s+(?:Lagrange\s+)?point$", re.I)
# Mission text uses numbered planets where the chart uses their common names.
_PLANET_DESIGNATIONS = {
    "pyro:monox": "Pyro II",
    "pyro:bloom": "Pyro III",
    "pyro:terminus": "Pyro VI",
    "stanton:hurston": "Stanton I",
    "stanton:crusader": "Stanton II",
    "stanton:arccorp": "Stanton III",
    "stanton:microtech": "Stanton IV",
}
_PYRO_III_OCR = re.compile(r"\b(pyro\s+)iiil\b", re.I)
_LAGRANGE_PREFIXES = {
    "stanton:arccorp": "ARC", "stanton:crusader": "CRU",
    "stanton:hurston": "HUR", "stanton:microtech": "MIC",
    "pyro:pyro-i": "PYR1", "pyro:monox": "PYR2", "pyro:bloom": "PYR3",
    "pyro:pyro-iv": "PYR4", "pyro:pyro-v": "PYR5", "pyro:terminus": "PYR6",
}


def _key(value):
    return re.sub(r"[^a-z0-9]+", "", value.casefold())


class Chart:
    def __init__(self, data):
        self.systems = {item["id"]: item["name"] for item in data["systems"]}
        self.points = {item["id"]: item for item in data["points"]}
        self.links = {(link["depart"], link["arrive"]) for link in data["links"]}
        self.gates = sorted({gate for edge in self.links for gate in edge})
        self._canonical_names = defaultdict(set)
        self._names = defaultdict(set)
        for ident, point in self.points.items():
            system = self.systems[point["system"]]
            names = [point["name"], *point.get("aliases", [])]
            for name in (point["name"], self.label(ident), f"{system} {point['name']}"):
                self._canonical_names[_key(name)].add(ident)
            if station := _LAGRANGE_STATION.fullmatch(point["name"]):
                names.append(station[1])
            if ident in _PLANET_DESIGNATIONS:
                names.append(_PLANET_DESIGNATIONS[ident])
            self._names[_key(ident)].add(ident)
            for name in names:
                for variant in (name, f"{name} {system}", f"{system} {name}"):
                    self._names[_key(variant)].add(ident)
        self.segment = lru_cache(maxsize=8192)(self._segment)

    def resolve(self, text):
        text = text.strip()
        ident = text.casefold()
        if ident in self.points:
            return ident
        short = _LOCATION_QUALIFIER.split(text, maxsplit=1)[0]
        for name in (text, short):
            key = _key(name)
            matches = self._canonical_names.get(key) or self._names.get(key)
            if matches:
                return next(iter(matches)) if len(matches) == 1 else None
        return None

    def proxy_for(self, text):
        """Use the nearest named chart location in the cargo stop's qualifiers."""
        places = _LOCATION_QUALIFIER.split(text)[1:]
        suffix = re.search(r"\s+\(([^()]+)\)\s*$", text)
        if suffix:
            places.append(suffix[1])
        for place in places:
            if lagrange := _LAGRANGE_QUALIFIER.fullmatch(place):
                body = self.resolve(_PYRO_III_OCR.sub(r"\1III", lagrange[1]))
                if prefix := _LAGRANGE_PREFIXES.get(body):
                    point = self.resolve(f"{prefix} {lagrange[2]} ({self.systems[self.points[body]['system']]})")
                    if point is not None:
                        return point
                continue
            point = self.resolve(place) or self.resolve(_PYRO_III_OCR.sub(r"\1III", place))
            if point is not None:
                return point
        return None

    def label(self, ident):
        point = self.points[ident]
        return f"{point['name']} ({self.systems[point['system']]})"

    def _segment(self, source, target):
        """Shortest chart distance through local quantum legs and linked gateways."""
        candidates = (*self.gates, target)
        best = {source: (0, 0)}
        pending = [(0, 0, source, ())]
        while pending:
            distance, jumps, node, path = heappop(pending)
            if best[node] != (distance, jumps):
                continue
            if node == target:
                return distance, jumps, path
            point = self.points[node]
            for other in candidates:
                if node == other:
                    continue
                destination = self.points[other]
                if point["system"] == destination["system"]:
                    leg = round(dist((point["x"], point["y"], point["z"]),
                                     (destination["x"], destination["y"], destination["z"])))
                    cost = (distance + leg, jumps)
                elif (node, other) in self.links:
                    cost = (distance, jumps + 1)
                else:
                    continue
                if other not in best or cost < best[other]:
                    best[other] = cost
                    heappush(pending, (*cost, other, (*path, other)))
        raise ValueError(f"No chart route from {self.label(source)} to {self.label(target)}.")


def _solve(costs, pickup_locations, objectives):
    """Find an open route, allowing a stop to be revisited for a later delivery."""
    tasks_at = defaultdict(list)
    for index, (destination, required) in enumerate(objectives):
        tasks_at[destination].append((1 << index, required))
    remaining_stops = sorted(set(pickup_locations) | tasks_at.keys())
    all_pickups = sum(pickup_locations.values())
    all_deliveries = (1 << len(objectives)) - 1

    def move(state, stop):
        _, picked, delivered = state
        picked |= pickup_locations.get(stop, 0)
        for bit, prerequisites in tasks_at.get(stop, ()):
            if (picked & prerequisites) == prerequisites:
                delivered |= bit
        return stop, picked, delivered

    def finished(state):
        return state[1:] == (all_pickups, all_deliveries)

    def moves(state):
        for stop in remaining_stops:
            next_state = move(state, stop)
            if next_state[1:] != state[1:]:
                yield next_state

    return _shortest_route(costs, move((0, 0, 0), 0), finished, moves, moves, search_limit=_SEARCH_LIMIT)


def _shortest_route(costs, start, finished, moves, greedy_moves, *, search_limit, step_limit=None):
    # A feasible nearest-neighbor tour supplies an upper bound and fallback.
    chosen = [start]
    upper = (0, 0)
    while not finished(chosen[-1]):
        state = chosen[-1]
        step = min(greedy_moves(state), key=lambda candidate: costs[state[0]][candidate[0]])
        distance, jumps = costs[state[0]][step[0]]
        upper = upper[0] + distance, upper[1] + jumps
        chosen.append(step)
        if step_limit is not None and len(chosen) > step_limit:
            raise ValueError("Too many loading steps. Increase ship capacity or select fewer contracts.")

    best = {start: (0, 0)}
    parents = {}
    queue = [(0, 0, start)]
    while queue and len(best) < search_limit:
        distance, jumps, state = heappop(queue)
        if best[state] != (distance, jumps):
            continue
        if finished(state):
            path = [state]
            while state in parents:
                state = parents[state]
                path.append(state)
            return list(reversed(path)), True
        for step in moves(state):
            leg, transfers = costs[state[0]][step[0]]
            cost = distance + leg, jumps + transfers
            if cost < upper and (step not in best or cost < best[step]):
                best[step] = cost
                parents[step] = state
                heappush(queue, (*cost, step))
    return chosen, not queue


class _CargoLot(NamedTuple):
    source: int
    destination: int
    size: int
    count: int
    cargo: dict


def _cargo(contract, row, direction, scu, inferred=False):
    return {"contract_id": contract.get("id"), "commodity": row["commodity"],
            "direction": direction, "scu": scu, "inferred": inferred}


def pickup_quantities(delivery):
    """Share the remaining whole SCU among pickups without a stated amount."""
    quantities = [pickup.get("scu") for pickup in delivery["pickups"]]
    missing = [index for index, quantity in enumerate(quantities) if quantity is None]
    total = delivery.get("scu")
    known = sum(quantity for quantity in quantities if quantity is not None)
    if missing and total is not None and total >= known:
        share, remainder = divmod(total - known, len(missing))
        for offset, index in enumerate(missing):
            quantities[index] = share + (offset < remainder)
    return quantities


def _unlimited_visits(costs, jobs):
    pickups_at = defaultdict(list)
    objectives = defaultdict(list)
    for contract, row, destination, sources in jobs:
        objectives[destination, frozenset(stop for stop, _, _ in sources)].append(
            _cargo(contract, row, "Drop-off", row.get("scu")))
        for stop, quantity, inferred in sources:
            pickups_at[stop].append(_cargo(contract, row, "Pickup", quantity, inferred))

    pickup_bits = {stop: 1 << index for index, stop in enumerate(pickups_at)}
    tasks = [(stop, sum(pickup_bits[source] for source in sources)) for stop, sources in objectives]
    states, exact = _solve(costs, pickup_bits, tasks)
    visits = []
    previous_picked = previous_delivered = 0
    for stop, picked, delivered in states:
        cargo = list(pickups_at[stop]) if (picked ^ previous_picked) & pickup_bits.get(stop, 0) else []
        for index, drops in enumerate(objectives.values()):
            if (delivered ^ previous_delivered) & (1 << index):
                cargo.extend(drops)
        visits.append((stop, cargo, None))
        previous_picked, previous_delivered = picked, delivered
    return visits, exact


def _pack_jobs(jobs, capacity, box_limits, box_sizes):
    lots = []
    assumed_size = False
    for contract, row, destination, sources in jobs:
        total = row.get("scu")
        quantities = [quantity for _, quantity, _ in sources]
        if total is None or any(quantity is None or quantity < 0 for quantity in quantities) or sum(quantities) != total:
            raise ValueError(
                f"Ship capacity needs matching delivery and pickup quantities for {contract['title']} ({row['commodity']})."
            )
        maximum = box_limits.get(str(contract.get("id"))) or contract.get("max_box_scu")
        assumed_size |= maximum is None and total > 0
        maximum = min(capacity, maximum or box_sizes[0])
        for source, quantity, inferred in sources:
            # Estimate full shiploads first so a large box doesn't strand space on every trip.
            full_loads, remaining = divmod(quantity, capacity)
            full_load_scu = capacity if full_loads else 0
            cargo = _cargo(contract, row, "Pickup", None, inferred)
            for size in box_sizes:
                if size <= maximum:
                    per_load, full_load_scu = divmod(full_load_scu, size)
                    extra, remaining = divmod(remaining, size)
                    count = full_loads * per_load + extra
                    if count:
                        lots.append(_CargoLot(source, destination, size, count, cargo))
    return lots, assumed_size


def _capacity_visits(costs, lots, capacity):
    """Search over waiting and onboard box counts, unloading whenever the ship arrives."""
    sources = defaultdict(list)
    destinations = defaultdict(list)
    for index, lot in enumerate(lots):
        sources[lot.source].append(index)
        destinations[lot.destination].append(index)
    stops = [(stop, sources.get(stop, ()), destinations.get(stop, ()))
             for stop in sorted(sources.keys() | destinations.keys())]
    full_manifest_fits = sum(lot.count * lot.size for lot in lots) <= capacity
    zero = (0,) * len(lots)

    def moves(state, greedy=False):
        _, waiting, aboard = state
        free = capacity - sum(count * lot.size for count, lot in zip(aboard, lots))
        for stop, pickups, dropoffs in stops:
            unload = [index for index in dropoffs if aboard[index]]
            active_pickups = [index for index in pickups if waiting[index]]
            if not unload and not active_pickups:
                continue
            available = free + sum(aboard[index] * lots[index].size for index in unload)
            landed = list(aboard)
            for index in unload:
                landed[index] = 0
            if full_manifest_fits:
                # No competition for space. Take every waiting box when visiting its source.
                remaining = list(waiting)
                for index in active_pickups:
                    remaining[index] = 0
                    if lots[index].destination != stop:
                        landed[index] += waiting[index]
                yield stop, tuple(remaining), tuple(landed)
                continue
            if unload:
                yield stop, waiting, tuple(landed)
            for index in active_pickups:
                lot = lots[index]
                count = min(waiting[index], available // lot.size)
                if not count:
                    continue
                count = count if greedy else 1
                remaining = list(waiting)
                remaining[index] -= count
                loaded = landed.copy()
                if lot.destination != stop:
                    loaded[index] += count
                yield stop, tuple(remaining), tuple(loaded)

    # Larger manifests have wider states. Keep their search memory bounded as well.
    limit = max(1, _SEARCH_LIMIT // max(1, len(lots) // 8))
    states, exact = _shortest_route(
        costs, (0, tuple(lot.count for lot in lots), zero),
        lambda state: state[1:] == (zero, zero), moves,
        lambda state: moves(state, greedy=True), search_limit=limit, step_limit=_CAPACITY_STEP_LIMIT,
    )
    visits = []
    previous_waiting, previous_aboard = states[0][1:]
    for stop, waiting, aboard in states:
        if not visits or visits[-1][0] != stop:
            visits.append((stop, defaultdict(int), 0))
        actions = visits[-1][1]
        for index, (before, remaining) in enumerate(zip(previous_waiting, waiting)):
            picked = before - remaining
            dropped = previous_aboard[index] + picked - aboard[index]
            if picked:
                actions[index, "Pickup"] += picked
            if dropped:
                actions[index, "Drop-off"] += dropped
        visits[-1] = stop, actions, sum(count * lot.size for count, lot in zip(aboard, lots))
        previous_waiting, previous_aboard = waiting, aboard
    return [
        (stop, [{**lots[index].cargo, "direction": direction, "scu": count * lots[index].size,
                 "inferred": direction == "Pickup" and lots[index].cargo["inferred"],
                 "boxes": {lots[index].size: count}} for (index, direction), count in actions.items()], load)
        for stop, actions, load in visits
    ], exact


def plan_route(chart, start, contracts, anchors, *, capacity=None, box_limits=None, box_sizes=()):
    """Combine selected job stops and return visit actions in precedence order."""
    start_point = chart.resolve(start)
    if start_point is None:
        raise ValueError("Choose a chart location for your starting point. Include the system for duplicate names.")
    labels = [chart.label(start_point)]
    points = [start_point]
    stop_ids = {("point", start_point): 0}
    missing = {}
    proxies = {}

    def stop_for(name):
        matched = chart.resolve(name)
        anchor = anchors.get(name, "")
        point = chart.resolve(anchor) if anchor else matched or chart.proxy_for(name)
        if point is None:
            missing[name] = None
            return None
        # Proxies supply coordinates while preserving distinct cargo sites.
        is_proxy = matched != point
        if is_proxy:
            proxies[name] = chart.label(point)
        key = ("proxy", name.casefold()) if is_proxy else ("point", point)
        if key not in stop_ids:
            stop_ids[key] = len(points)
            labels.append(name if is_proxy else chart.label(point))
            points.append(point)
        return stop_ids[key]

    jobs = []
    incomplete = []
    for contract in contracts:
        deliveries = contract.get("deliveries", [])
        if not deliveries or contract.get("unresolved_objectives") or any(not row["pickups"] for row in deliveries):
            incomplete.append(contract["title"])
        for row in deliveries:
            destination = stop_for(row["destination"])
            pickup_stops = []
            for pickup, quantity in zip(row["pickups"], pickup_quantities(row)):
                if quantity == 0:
                    continue
                pickup_stop = stop_for(pickup["location"])
                pickup_stops.append((pickup_stop, quantity, pickup.get("scu") is None and quantity is not None))
            jobs.append((contract, row, destination, pickup_stops))

    if missing or incomplete:
        return {"missing": list(missing), "incomplete": incomplete, "proxies": list(proxies.items())}
    if not jobs:
        raise ValueError("Select at least one contract with recognized pickup and delivery stops.")
    if len(points) > 100:
        raise ValueError("Select fewer contracts to plan a route with at most 100 locations.")

    segments = [[chart.segment(source, target) for target in points] for source in points]
    costs = [[segment[:2] for segment in row] for row in segments]
    assumed_size = False
    if capacity is None:
        stops, exact = _unlimited_visits(costs, jobs)
    else:
        if type(capacity) is not int or capacity <= 0 or not box_sizes:
            raise ValueError("Capacity planning requires a positive capacity and supported box sizes.")
        lots, assumed_size = _pack_jobs(jobs, capacity, box_limits or {}, box_sizes)
        if not lots:
            raise ValueError("Ship capacity routing needs a positive cargo quantity.")
        stops, exact = _capacity_visits(costs, lots, capacity)
    visits = []
    previous = 0
    for stop, cargo, load in stops:
        distance, jumps, path = segments[previous][stop]
        intermediate = path[:-1]
        label = labels[stop]
        if path and path[-1] in chart.gates:
            before_arrival = path[-2] if len(path) > 1 else points[previous]
            # Show the arrival gateway as a navigation step when the cargo stop uses it as a proxy.
            if label != chart.label(path[-1]) and (before_arrival, path[-1]) in chart.links:
                intermediate = path
        visits.append({
            "location": label, "via": [chart.label(point) for point in intermediate],
            "distance_m": distance, "jumps": jumps,
            "cargo": cargo, "load_scu": load,
            "pickup": sorted({action["commodity"] for action in cargo if action["direction"] == "Pickup"}),
            "dropoff": sorted({action["commodity"] for action in cargo if action["direction"] == "Drop-off"}),
        })
        previous = stop
    return {"visits": visits, "distance_m": sum(visit["distance_m"] for visit in visits),
            "jumps": sum(visit["jumps"] for visit in visits), "exact": exact,
            "capacity_scu": capacity, "assumed_box_size": assumed_size, "proxies": list(proxies.items())}
