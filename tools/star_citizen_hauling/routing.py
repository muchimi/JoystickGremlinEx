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

"""Chart distances and an open travelling-salesman search with cargo precedence."""

import re
from collections import defaultdict
from functools import lru_cache
from heapq import heappop, heappush
from math import dist


_SEARCH_LIMIT = 60_000


def _key(value):
    return re.sub(r"[^a-z0-9]+", "", value.casefold())


class Chart:
    def __init__(self, data):
        self.systems = {item["id"]: item["name"] for item in data["systems"]}
        self.points = {item["id"]: item for item in data["points"]}
        self.links = {(link["depart"], link["arrive"]) for link in data["links"]}
        self.gates = sorted({gate for edge in self.links for gate in edge})
        self._names = defaultdict(set)
        for ident, point in self.points.items():
            system = self.systems[point["system"]]
            for name in (point["name"], *point.get("aliases", [])):
                for variant in (name, f"{name} {system}", f"{system} {name}", ident):
                    self._names[_key(variant)].add(ident)
        self.segment = lru_cache(maxsize=8192)(self._segment)

    def resolve(self, text):
        names = self._names.get(_key(text), ())
        if not names:
            short = re.split(r"\s+(?:above|on|orbiting)\s+", text, maxsplit=1, flags=re.I)[0]
            names = self._names.get(_key(short), ())
        return next(iter(names)) if len(names) == 1 else None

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

    start = move((0, 0, 0), 0)
    # A feasible nearest-neighbor tour supplies an upper bound and fallback.
    chosen = [start]
    upper = (0, 0)
    while not finished(chosen[-1]):
        state = chosen[-1]
        step = min(moves(state), key=lambda candidate: costs[state[0]][candidate[0]])
        distance, jumps = costs[state[0]][step[0]]
        upper = upper[0] + distance, upper[1] + jumps
        chosen.append(step)

    best = {start: (0, 0)}
    parents = {}
    queue = [(0, 0, start)]
    while queue and len(best) < _SEARCH_LIMIT:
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


def plan_route(chart, start, contracts, anchors):
    """Combine selected job stops and return visit actions in precedence order."""
    start_point = chart.resolve(start)
    if start_point is None:
        raise ValueError("Choose a chart location for your starting point. Include the system for duplicate names.")
    labels = [chart.label(start_point)]
    points = [start_point]
    stop_ids = {("point", start_point): 0}
    missing = {}

    def stop_for(name):
        anchor = anchors.get(name, "")
        point = chart.resolve(anchor or name)
        if point is None:
            missing[name] = None
            return None
        # An explicit proxy supplies coordinates without merging distinct cargo sites.
        key = ("proxy", name.casefold()) if anchor and chart.resolve(name) != point else ("point", point)
        if key not in stop_ids:
            stop_ids[key] = len(points)
            labels.append(name if key[0] == "proxy" else chart.label(point))
            points.append(point)
        return stop_ids[key]

    pickups_at = defaultdict(list)
    objectives = {}
    incomplete = []
    for contract in contracts:
        deliveries = contract.get("deliveries", [])
        if not deliveries or contract.get("unresolved_objectives") or any(not row["pickups"] for row in deliveries):
            incomplete.append(contract["title"])
        for row in deliveries:
            destination = stop_for(row["destination"])
            pickup_stops = []
            for pickup in row["pickups"]:
                pickup_stop = stop_for(pickup["location"])
                pickup_stops.append(pickup_stop)
                pickups_at[pickup_stop].append(row["commodity"])
            if destination is not None and None not in pickup_stops:
                key = (destination, frozenset(pickup_stops))
                objectives.setdefault(key, []).append(row["commodity"])

    if missing or incomplete:
        return {"missing": list(missing), "incomplete": incomplete}
    if not objectives:
        raise ValueError("Select at least one contract with recognized pickup and delivery stops.")
    if len(points) > 100:
        raise ValueError("Select fewer contracts to plan a route with at most 100 locations.")

    pickup_bits = {stop: 1 << index for index, stop in enumerate(pickups_at)}
    tasks = [(stop, sum(pickup_bits[pickup] for pickup in sources)) for stop, sources in objectives]
    segments = [[chart.segment(source, target) for target in points] for source in points]
    states, exact = _solve([[segment[:2] for segment in row] for row in segments], pickup_bits, tasks)
    visits = []
    previous = (0, 0, 0)
    for stop, collected, delivered in states:
        distance, jumps, path = segments[previous[0]][stop]
        picked_here = (collected ^ previous[1]) & pickup_bits.get(stop, 0)
        dropped_here = delivered ^ previous[2]
        intermediate = path[:-1]
        label = labels[stop]
        if path and path[-1] in chart.gates:
            before_arrival = path[-2] if len(path) > 1 else points[previous[0]]
            # Show the arrival gateway as a navigation step when the cargo stop uses it as a proxy.
            if label != chart.label(path[-1]) and (before_arrival, path[-1]) in chart.links:
                intermediate = path
        visits.append({
            "location": label, "via": [chart.label(point) for point in intermediate],
            "distance_m": distance, "jumps": jumps,
            "pickup": sorted(set(pickups_at.get(stop, ()))) if picked_here else [],
            "dropoff": sorted({commodity for index, commodities in enumerate(objectives.values())
                               if dropped_here & (1 << index) for commodity in commodities}),
        })
        previous = (stop, collected, delivered)
    return {"visits": visits, "distance_m": sum(visit["distance_m"] for visit in visits),
            "jumps": sum(visit["jumps"] for visit in visits), "exact": exact}
