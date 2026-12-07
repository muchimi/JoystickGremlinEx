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

"""Recognize and store player-captured hauling offers for the GEX developer tool."""

from __future__ import annotations

import json
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from PySide6 import QtCore, QtGui

from gremlin.ui.obs_overlay.ocr_engine import recognize


BOX_SIZES = (32, 24, 16, 8, 4, 2, 1)
REGIONS = {
    "offers": (1460, 235, 625, 945),
    "header": (2130, 218, 1500, 165),
    "details": (2160, 390, 700, 715),
    "objectives": (2870, 390, 730, 715),
}
_BOX_SIZE = r"(32|24|16|8|4|2|1)"
_BOX_PATTERNS = (
    rf"\b{_BOX_SIZE}\s*SCU\s*(?:or\s+(?:smaller|less)|(?:cargo\s+)?(?:containers?|boxes))\b",
    rf"\b(?:containers?|boxes)\s+(?:of\s+|up to\s+)?{_BOX_SIZE}\s*SCU\b",
)
_QUANTITY = r"(?:(?:[\d,]+|[Oo])\s*/\s*)?([\d,]+)\s+SCU\s+of\s+"
_DELIVER = re.compile(rf"Deliver\s+{_QUANTITY}(.+?)\s+to\s+(.+)", re.I)
_COLLECT = re.compile(rf"Collect\s+(?:{_QUANTITY})?(.+?)\s+from\s+(.+)", re.I)
_OBJECTIVE_START = re.compile(r"\b(?:Deliver|Collect)\s+(?=\w)", re.I)
# OCR can read the currency icon immediately before the reward as 口 (U+53E3).
_REWARD_AMOUNT = r"(?:[^\w\n]|口)*(\d{1,3}(?:,\d{3})+|\d+)"
_LABELED_REWARD = re.compile(rf"\bReward\s+{_REWARD_AMOUNT}(?![\w,])", re.I)
_POSITIONED_REWARD = re.compile(_REWARD_AMOUNT + r"\s*")


def _rect(region, width, height, scale, x_offset, y_offset):
    """Project the 5120×1440 reference UI around the game client's center."""
    x, y, w, h = region
    factor = min(height / 1440, width / 2400) * scale
    left = width / 2 + (x - 2560) * factor + x_offset
    top = height / 2 + (y - 720) * factor + y_offset
    return QtCore.QRect(round(left), round(top), round(w * factor), round(h * factor))


def _clean(value):
    return value.strip(" .\t")


def _amount(value):
    return int(value.replace(",", "")) if value is not None else None


def _reward_from_header(header):
    match = _LABELED_REWARD.search(header or "")
    return _amount(match[1]) if match else None


def _recover_reward(record, header):
    if record.get("reward_auec") is None:
        reward = _reward_from_header(header)
        if reward is not None:
            record["reward_auec"] = reward
    return record


def _commodity(value):
    value = _clean(value)
    # The game font renders capital I like lowercase l in this commodity.
    return "Iodine" if value == "lodine" else value


def parse_objectives(text):
    """Preserve the delivery → pickup relationship shown by the offer."""
    deliveries = []
    unattached = []
    current = None
    starts = list(_OBJECTIVE_START.finditer(text))
    for index, start in enumerate(starts):
        end = starts[index + 1].start() if index + 1 < len(starts) else len(text)
        clause = _clean(text[start.start():end])
        delivery = _DELIVER.fullmatch(clause)
        if delivery:
            quantity, commodity, location = delivery.groups()
            current = {"commodity": _commodity(commodity), "scu": _amount(quantity),
                       "destination": _clean(location), "pickups": []}
            deliveries.append(current)
            continue
        pickup = _COLLECT.fullmatch(clause)
        if pickup:
            quantity, commodity, location = pickup.groups()
            item = {"location": _clean(location), "scu": _amount(quantity)}
            commodity = _commodity(commodity)
            if current and current["commodity"].casefold() == commodity.casefold():
                current["pickups"].append(item)
            else:
                unattached.append({"commodity": commodity, **item})
        else:
            unattached.append({"text": clause})
            if start.group().casefold().startswith("deliver"):
                current = None

    # Some offers list collection before delivery. A unique commodity links them.
    unresolved = []
    for item in unattached:
        matches = [delivery for delivery in deliveries
                   if delivery["commodity"].casefold() == item.get("commodity", "").casefold()]
        if len(matches) == 1:
            matches[0]["pickups"].append({"location": item["location"], "scu": item["scu"]})
        else:
            unresolved.append(item)
    return deliveries, unresolved


def _text(hits):
    return "\n".join(hit["text"] for hit in hits)


def _position(hit):
    box = hit["box"]
    if box is None:
        return -1, -1
    return tuple(sum(point[axis] for point in box) / len(box) for axis in (0, 1))


def _selected_offer(image, hits):
    """Use the green selection stripe to read a title obscured by glare."""
    groups = []
    x = round(image.width() * 65 / 625)
    for y in range(image.height()):
        color = image.pixelColor(x, y)
        if color.green() - color.red() > 12 and color.green() - color.blue() > 4:
            if groups and groups[-1][1] == y - 1:
                groups[-1][1] = y
            else:
                groups.append([y, y])
    if not groups:
        return "", None
    top, bottom = max(groups, key=lambda run: run[1] - run[0])
    if bottom - top < image.height() * 0.04:
        return "", None

    category = None
    row = []
    for hit in sorted(hits, key=lambda hit: _position(hit)[1]):
        x, y = _position(hit)
        label = hit["text"]
        if y < top and 0 <= x < image.width() * 0.8:
            category_match = re.fullmatch(r"Hauling(?:\s*[-–]\s*\w+)?", label, re.I)
            if category_match:
                category = label.title()
            elif re.fullmatch(r"PVP Missions|Collection|Investigation|Mercenary|Salvage", label, re.I):
                category = None
        if top <= y <= bottom and 0 <= x < image.width() * 0.8:
            row.append(label)
    # The last line in an offer row is the issuer.
    return " ".join(row[:-1]), category


def recognize_contract(image, *, scale=1.0, x_offset=0, y_offset=0):
    rects = {name: _rect(region, image.width(), image.height(), scale, x_offset, y_offset)
             for name, region in REGIONS.items()}
    if any(rect.isEmpty() or not image.rect().contains(rect) for rect in rects.values()):
        raise ValueError("The contract crops fall outside the game window. Adjust capture calibration.")
    crops = {name: image.copy(rect) for name, rect in rects.items()}
    reads = {name: recognize(crop, engine="rapid") for name, crop in crops.items()}
    raw = {name: _text(hits) for name, (hits, _) in reads.items()}
    if not re.search(r"\bdetails\b", raw["details"], re.I) or not re.search(
        r"\bprimary objectives\b", raw["objectives"], re.I
    ):
        raise ValueError("Contract panes were unreadable. Open an offer and check capture calibration.")

    header = reads["header"][0]
    header_width = crops["header"].width()
    title = " ".join(hit["text"] for hit in header
                     if 0 <= _position(hit)[0] < header_width * 0.55)
    selected, category = _selected_offer(crops["offers"], reads["offers"][0])
    if selected and (not title or selected.split()[0].casefold() == title.split()[0].casefold()):
        title = selected
    reward = _reward_from_header(raw["header"])
    if reward is None:
        # The left title can sit between the reward label and number in OCR order.
        for hit in header:
            x, y = _position(hit)
            amount = _POSITIONED_REWARD.fullmatch(hit["text"])
            if x > header_width * 0.8 and 0 <= y < crops["header"].height() * 0.46 and amount:
                reward = _amount(amount[1])
                break
    sizes = sorted({int(size) for pattern in _BOX_PATTERNS
                    for size in re.findall(pattern, raw["details"], re.I)}, reverse=True)
    # Ignore standalone OCR of the objective bullets, while preserving wrapped lines.
    objectives = " ".join(line for line in raw["objectives"].splitlines() if len(line.strip()) > 2)
    deliveries, unresolved = parse_objectives(objectives)
    contract = {
        "title": title or "Unreadable contract title",
        "mission_type": re.sub(r"^.+?\bRank\s*[-–]\s*", "", title, flags=re.I) or None,
        "category": category,
        "reward_auec": reward,
        "mentioned_box_sizes_scu": sizes,
        "max_box_scu": max(sizes, default=None),
        "deliveries": deliveries,
        "unresolved_objectives": unresolved,
        "ocr": raw,
    }
    evidence = QtCore.QRect(rects["offers"])
    for rect in rects.values():
        evidence = evidence.united(rect)
    buffer = QtCore.QBuffer()
    buffer.open(QtCore.QIODevice.OpenModeFlag.WriteOnly)
    if not image.copy(evidence).save(buffer, "PNG"):
        raise RuntimeError("Could not encode the contract screenshot.")
    return contract, bytes(buffer.data())


class Catalog:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS captures (
                id INTEGER PRIMARY KEY, captured_at TEXT NOT NULL,
                contract TEXT NOT NULL, screenshot BLOB NOT NULL
            )""")
            db.execute("""CREATE TABLE IF NOT EXISTS capture_sequence (
                singleton INTEGER PRIMARY KEY CHECK (singleton = 1), last_id INTEGER NOT NULL
            )""")
            db.execute("""INSERT OR IGNORE INTO capture_sequence (singleton, last_id)
                          SELECT 1, COALESCE(MAX(id), 0) FROM captures""")

    def add(self, contract, screenshot, captured_at=None):
        with closing(sqlite3.connect(self.path)) as db, db:
            ident, = db.execute("UPDATE capture_sequence SET last_id = last_id + 1 RETURNING last_id").fetchone()
            db.execute(
                "INSERT INTO captures (id, captured_at, contract, screenshot) VALUES (?, ?, ?, ?)",
                (ident, captured_at or datetime.now(timezone.utc).isoformat(), json.dumps(contract), screenshot),
            )
            return ident

    def entries(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            rows = db.execute(
                """SELECT id, captured_at, json_extract(contract, '$.title') AS title,
                          json_extract(contract, '$.reward_auec') AS reward_auec,
                          length(screenshot) > 0 AS has_screenshot,
                          CASE WHEN json_extract(contract, '$.reward_auec') IS NULL
                               THEN json_extract(contract, '$.ocr.header') END AS header
                   FROM captures ORDER BY id DESC"""
            )
            entries = []
            for row in rows:
                entry = dict(row)
                entries.append(_recover_reward(entry, entry.pop("header")))
            return entries

    def contract(self, ident):
        return next(iter(self.contracts([ident])), None)

    def contracts(self, ids):
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute(
                """SELECT id, captured_at, contract, length(screenshot) > 0
                   FROM captures WHERE id IN (SELECT value FROM json_each(?)) ORDER BY id DESC""",
                (json.dumps(ids),),
            )
            contracts = []
            for ident, timestamp, contract, has_screenshot in rows:
                record = {"id": ident, "captured_at": timestamp, **json.loads(contract),
                          "has_screenshot": bool(has_screenshot)}
                contracts.append(_recover_reward(record, (record.get("ocr") or {}).get("header")))
            return contracts

    def screenshot(self, ident):
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT screenshot FROM captures WHERE id = ?", (ident,)).fetchone()
            return row[0] if row else None

    def delete_screenshots(self, ids):
        with closing(sqlite3.connect(self.path)) as db, db:
            return db.execute(
                """UPDATE captures SET screenshot = X'' WHERE length(screenshot) > 0
                   AND id IN (SELECT value FROM json_each(?))""", (json.dumps(ids),),
            ).rowcount

    def delete_contracts(self, ids):
        with closing(sqlite3.connect(self.path)) as db, db:
            return db.execute(
                "DELETE FROM captures WHERE id IN (SELECT value FROM json_each(?))",
                (json.dumps(ids),),
            ).rowcount

    def clear(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            return db.execute("DELETE FROM captures").rowcount
