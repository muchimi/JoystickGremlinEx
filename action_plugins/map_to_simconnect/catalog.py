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


"""Versioned SimConnect catalog storage and upstream importers."""

import gzip
import json
import os
import re
import sys
import tempfile
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from urllib.parse import quote, urldefrag, urljoin
from urllib.request import Request, urlopen

from lxml import html

import gremlin.config
from gremlin.util import get_root_folder

CATALOG_HEADER = {"format": "gex-simconnect-catalog", "version": 1}
HUBHOP_SITE = "https://hubhop.mobiflight.com/"
HUBHOP_FEED = "https://hubhop-api-mgtm.azure-api.net/api/v1/msfs2020/presets"
SDK_ROOT = "https://docs.flightsimulator.com/msfs2024/retail/programming-apis/"
SDK_INDEXES = {
    "simvar": SDK_ROOT + "simvars/simulation-variables/",
    "event": SDK_ROOT + "key-events/key-events-index/",
}
KINDS = {"event": "SDK Event", "simvar": "SimVar", "calculator": "Calculator"}
DIRECTIONS = {"input": "Input to MSFS", "output": "Output from MSFS", "both": "Both"}
SDK_NAME = re.compile(r"[A-Z0-9][A-Z0-9_ :.-]*", re.IGNORECASE)
RPN_READ = re.compile(r"\(\s*([AL]):\s*([^,)]+?)\s*(?:,\s*([^()]+?)\s*)?\)", re.IGNORECASE)
MAX_DOWNLOAD = 64 * 1024 * 1024
RPN_PARAMETER = re.compile(r"(?<!\S)@(?!\S)")
UNSUPPORTED_UNITS = {"structure", "unsupported"}
SDK_UNITS = {
    "boolean": "Bool",
    "enum": "Enum",
    "percentage": "Percent",
    "integer / hexadecimal": "Number",
    "integer": "Number",
    "float": "Number",
    "on get value": "Unsupported",
    "-": "Unsupported",
    "frequency frequency bcd16": "Frequency BCD16",
    "frequency adf bcd32": "Frequency ADF BCD32",
}


def _get_distribution_catalog() -> Path:
    """Return the action plugin's catalog path."""
    return Path(get_root_folder()) / "action_plugins" / "map_to_simconnect" / "simconnect_catalog.jsonl.gz"


def _get_user_catalog() -> Path:
    """Return the writable catalog path in the current user data folder."""
    return Path(gremlin.config.Configuration().data_path()) / "simconnect_catalog_user.jsonl.gz"


def _slug(value):
    normalized = unicodedata.normalize("NFKD", value)
    return re.sub(r"[^a-z0-9]+", "-", "".join(c for c in normalized.lower() if not unicodedata.combining(c))).strip("-") or "-"


@dataclass(frozen=True)
class CatalogEntry:
    id: str
    kind: str
    direction: str
    label: str
    command: str
    aircraft: str = "Generic"
    system: str = ""
    vendor: str = ""
    units: str = ""
    description: str = ""
    source: str = "GEX"
    url: str = ""
    indexed: bool = False
    parameterized: bool = False
    multiple_parameters: bool = False
    author: str = ""

    def __post_init__(self):
        for key, value in vars(self).items():
            expected = bool if key in {"indexed", "parameterized", "multiple_parameters"} else str
            if not isinstance(value, expected):
                raise ValueError(f"Invalid catalog field {key}.")  # noqa: TRY004
        if not all(value.strip() for value in (self.id, self.label, self.command)):
            raise ValueError("An ID, label and command are required.")
        if "\0" in self.command or self.kind not in KINDS or self.direction not in DIRECTIONS:
            raise ValueError("Invalid command, type or direction.")
        if self.kind == "event" and self.direction != "input":
            raise ValueError("SDK events must be inputs to MSFS.")
        if self.kind != "calculator" and not SDK_NAME.fullmatch(self.command):
            raise ValueError("Enter an SDK event ID or SimVar name.")
        if self.kind == "simvar" and not self.units.strip():
            raise ValueError("SimVars require a unit.")

    @property
    def aircraft_label(self):
        return "Generic" if self.aircraft.casefold() == "generic" else " · ".join(filter(None, (self.vendor, self.aircraft)))

    @property
    def read_definition(self):
        if self.direction == "input":
            return None
        if self.kind == "simvar":
            if self.units.casefold() in UNSUPPORTED_UNITS:
                return None
            name = self.command.replace("_", " ") if self.source == "GEX legacy" else self.command
            return name, self.units
        match = RPN_READ.fullmatch(self.command)
        if match:
            namespace, name, unit = match.groups()
            if namespace.upper() == "L":
                return f"L:{name.strip()}", unit or "Number"
            if unit:
                return name.strip(), unit
        return None

    @property
    def can_send(self):
        if self.direction == "output" or self.multiple_parameters:
            return False
        if self.kind == "calculator":
            expression = self.action_expression.replace("{#}", "-16383.000")
            return expression.isascii() and len(expression) < 1024
        return self.kind != "simvar" or self.units.casefold() not in UNSUPPORTED_UNITS | {"string"}

    @property
    def action_expression(self):
        if not self.parameterized or "{#}" in self.command:
            return self.command
        if self.id.startswith("hubhop:") and RPN_PARAMETER.search(self.command):
            return RPN_PARAMETER.sub("{#}", self.command)
        return "{#} " + self.command

    def with_index(self, index):
        command = re.sub(r":index\b", "", self.command, flags=re.IGNORECASE)
        return replace(self, command=f"{command}:{index}", indexed=False)


def _open(path, mode):
    if path.suffix == ".gz":
        return gzip.open(path, mode, encoding="utf-8", newline="")
    return path.open(mode, encoding="utf-8", newline="")


def load_catalog(path):
    """Read a catalog with a format check before returning any entries."""
    with _open(path, "rt") as stream:
        if json.loads(stream.readline()) != CATALOG_HEADER:
            raise ValueError(f"Unsupported catalog format in {path.name}.")
        entries = {}
        for number, line in enumerate(stream, 2):
            if not line.strip():
                continue
            try:
                entry = CatalogEntry(**json.loads(line))
                if entry.id in entries:
                    raise ValueError(f"Duplicate ID {entry.id}.")
            except (TypeError, ValueError) as error:
                raise ValueError(f"{path.name}, line {number}: {error}") from error
            entries[entry.id] = entry
    return entries


def load_user_catalog():
    path = _get_user_catalog()
    try:
        return load_catalog(path)
    except FileNotFoundError:
        # The first editor stored user entries as uncompressed JSON Lines.
        try:
            return load_catalog(path.with_suffix(""))
        except FileNotFoundError:
            return {}


def ensure_user_catalog():
    """Create an empty user catalog on first use."""
    path = _get_user_catalog()
    if path.exists() or path.with_suffix("").exists():
        return
    try:
        save_catalog(path, (), replace_existing=False)
    except FileExistsError:
        pass


def save_catalog(path, entries, *, replace_existing=True):
    """Publish a complete catalog atomically, with stable ordering and gzip bytes."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(dir=path.parent, suffix=path.suffix)
    os.close(fd)
    temporary = Path(temp_name)
    try:
        with temporary.open("wb") as raw:
            if path.suffix == ".gz":
                with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as stream:
                    _write_entries(stream, entries)
            else:
                _write_entries(raw, entries)
        if replace_existing:
            temporary.replace(path)
        else:
            # On Windows, rename fails if another writer already created the catalog.
            temporary.rename(path)
    finally:
        temporary.unlink(missing_ok=True)


def _write_entries(stream, entries):
    stream.write((json.dumps(CATALOG_HEADER) + "\n").encode())
    for entry in sorted(entries, key=lambda item: item.id):
        data = {k: v for k, v in asdict(entry).items() if v or k in {"id", "kind", "direction", "label", "command"}}
        stream.write((json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n").encode())


def can_publish():
    """Return whether the running application can refresh its plugin catalog."""
    return not (getattr(sys, "frozen", False) or "__compiled__" in globals())


def download(url):
    with urlopen(Request(url, headers={"User-Agent": "GremlinEx-SimConnectCatalog/1"}), timeout=20) as response:
        data = response.read(MAX_DOWNLOAD + 1)
    if len(data) > MAX_DOWNLOAD:
        raise ValueError("The catalog download exceeds the supported size.")
    return data


def hubhop_entries(data):
    rows = json.loads(data)
    if not isinstance(rows, list) or not rows:
        raise ValueError("HubHop returned no MSFS presets.")
    entries = {}
    directions = {"Input": "input", "Input (Potentiometer)": "input", "Output": "output", "InputOutput": "both"}
    for row in rows:
        preset_type = row.get("presetType")
        if preset_type not in directions or not row.get("code", "").strip():
            continue
        vendor, aircraft, label = row["vendor"], row["aircraft"], row["label"]
        url = HUBHOP_SITE + f"presets/msfs/{_slug(vendor)}/{_slug(aircraft)}/{_slug(label)}-{quote(row['id'], safe='')}/"
        entry = CatalogEntry(
            id=f"hubhop:{row['id']}",
            kind="calculator",
            direction=directions[preset_type],
            label=label,
            command=row["code"].strip(),
            aircraft=aircraft or "Generic",
            system=row["system"],
            vendor=vendor,
            source="HubHop",
            url=url,
            description=row.get("description") or "",
            author=row.get("author") or "",
            parameterized=preset_type == "Input (Potentiometer)",
        )
        entries[entry.id] = entry
    if len(entries) < len(rows) * 0.9:
        raise ValueError("The HubHop feed format has changed.")
    return entries


def _text(node):
    return " ".join(node.text_content().split())


def _command_names(cell, *, event=False):
    codes = cell.xpath(".//code")
    if codes:
        names = [_text(code) for code in codes]
    else:
        names = [" ".join(value.split()) for value in cell.xpath(".//text()") if value.strip()]
    for name in names:
        if event:
            name = name.removeprefix("KEY_")
        if SDK_NAME.fullmatch(name):
            yield name.upper()


def sdk_page(kind, system, url, data):
    doc = html.fromstring(data)
    entries = {}
    for table in doc.xpath("//main//table"):
        rows = table.xpath("./thead/tr | ./tbody/tr | ./tr")
        if not rows:
            continue
        headers = [_text(cell).lower() for cell in rows[0].xpath("./th|./td")]
        name_header = "key name" if kind == "event" else "simulation variable"
        if name_header not in headers:
            continue
        for row in rows[1:]:
            cells = row.xpath("./td")
            if len(cells) <= headers.index(name_header):
                continue
            names_cell = cells[headers.index(name_header)]
            anchor = next(iter(names_cell.xpath(".//*[@id]/@id")), "")
            source_url = f"{url}#{anchor}" if anchor else url
            if kind == "event":
                parameters = _text(cells[headers.index("parameters")]) if "parameters" in headers else ""
                options = {
                    "direction": "input",
                    "parameterized": parameters.upper() not in {"", "N/A", "NONE"},
                    "multiple_parameters": bool(re.search(r"\[[1-9]\d*\]", parameters)),
                }
            else:
                # A few pages omit the Index heading even though rows contain the field.
                unit_index = headers.index("units") if "units" in headers else -1
                if unit_index < 0 or len(cells) < 3:
                    continue
                if len(cells) == 5 and (cells[-1].xpath(".//*[contains(@class,'checkmark')]") or (unit_index == 2 and headers[-1] == "")):
                    unit_index = 3
                settable = bool(cells[-1].xpath(".//*[contains(@class,'checkmark_stem')]")) or _text(cells[-1]).lower() == "yes"
                unit = _text(cells[unit_index])
                if not unit:
                    continue
                unit = re.split(r"\s*\(|\s*:|\s*,|\s+or\s+", unit, maxsplit=1)[0].strip().rstrip(".")
                key = unit.casefold()
                if "struct" in key or key in {"latlonalt", "latlonaltpbh", "xyz"} or key.startswith("simconnect_data_"):
                    unit = "Structure"
                else:
                    unit = SDK_UNITS.get(key, unit)
                if not unit:
                    continue
                options = {
                    "direction": "both" if settable else "output",
                    "units": unit,
                    "indexed": unit_index == 3 and _text(cells[1]).upper() not in {"", "N/A", "NONE", "-"},
                }
            for name in _command_names(names_cell, event=kind == "event"):
                identifier = f"sdk:{kind}:{name}"
                entries[identifier] = CatalogEntry(
                    identifier,
                    kind,
                    label=name,
                    command=name,
                    system=system,
                    source="MSFS 2024 SDK",
                    url=source_url,
                    **options,
                )
    if not entries:
        raise ValueError(f"No SDK {kind} rows found at {url}.")
    return entries


def scan_sdk():
    """Discover SimVar and key event tables from the MSFS retail documentation."""
    pages = {}
    for kind, index in SDK_INDEXES.items():
        doc = html.fromstring(download(index))
        prefix = urljoin(index, "../")
        ending = (" Variables",) if kind == "simvar" else (" Events",)
        if kind == "event":
            ending += (" Event IDs",)
        for link in doc.xpath("//main//a[@href]"):
            label = _text(link)
            url, fragment = urldefrag(urljoin(index, link.get("href")))
            if (
                not fragment
                and url.startswith(prefix)
                and url != prefix
                and url not in SDK_INDEXES.values()
                and label.endswith(ending)
                and "Simulation Variable Units" != label
            ):
                pages[url] = (kind, label)
    if any(sum(kind == page_kind for page_kind, _ in pages.values()) < 8 for kind in SDK_INDEXES):
        raise ValueError("The Microsoft SDK indexes no longer list the expected command pages.")

    def fetch(item):
        url, (kind, label) = item
        return sdk_page(kind, label, url, download(url))

    entries = {}
    with ThreadPoolExecutor(max_workers=5) as pool:
        for page in pool.map(fetch, sorted(pages.items())):
            entries.update(page)
    return entries


def _replace_source(entries, incoming, source):
    preserved = {key: entry for key, entry in entries.items() if entry.source != source}
    return {**incoming, **preserved}


def refresh_hubhop():
    incoming = hubhop_entries(download(HUBHOP_FEED))
    if can_publish():
        path = _get_distribution_catalog()
        entries = load_catalog(path) if path.exists() else {}
    else:
        path = _get_user_catalog()
        entries = load_user_catalog()
    save_catalog(path, _replace_source(entries, incoming, "HubHop").values())
    return len(incoming)


def rebuild_distribution():
    if not can_publish():
        raise RuntimeError("The SDK catalog can be rebuilt when running GEX from source.")
    path = _get_distribution_catalog()
    incoming = scan_sdk()
    entries = load_catalog(path) if path.exists() else {}
    save_catalog(path, _replace_source(entries, incoming, "MSFS 2024 SDK").values())
    return len(incoming)
