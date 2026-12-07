// Copyright (C) 2026 EMCS (Gremlin Ex (GEX) contributions)
//
// Written for Gremlin Ex by Muchimi
// Some portions are derived from the original 2019 Joystick Gremlin by Lionel Ott and other contributors.
//
// This program is free software: you can redistribute it and/or modify
// it under the terms of the GNU General Public License as published by
// the Free Software Foundation, either version 3 of the License, or
// (at your option) any later version.
//
// This program is distributed in the hope that it will be useful,
// but WITHOUT ANY WARRANTY; without even the implied warranty of
// MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
// GNU General Public License for more details.
//
// You should have received a copy of the GNU General Public License
// along with this program. If not, see <https://www.gnu.org/licenses/>.


"use strict";

const $ = id => document.getElementById(id);
const number = new Intl.NumberFormat();
const kilometers = new Intl.NumberFormat(undefined, {maximumFractionDigits: 1});
const DISCORD_LIMIT = 2000;
const START_LOCATION_KEY = "gex-sc-hauling-start-location";
const discordActionColors = {"Pickup": "🟠", "Drop-off": "🟢"};
const discordBoxColors = {32: "🟪", 24: "🟦", 16: "🩵", 8: "🟩", 4: "🟨", 2: "🟧", 1: "🩷"};
const haulingImagePreview = createHaulingImagePreview(discordActionColors, discordBoxColors);
const selectedIds = new Set();
const checkedAnchors = new Map();
const chartNames = new Map();
let catalog = [], selected = [], boxSizes = [];
let routePlan = null;
let catalogKey = "", refreshVersion = 0, selectionVersion = 0, routeVersion = 0;
let managing = false, chartReady = false;
let homeBase, loadingSelection = false, routing = false;
let discordKey = "", copyingDiscord = false;

function node(tag, text, className) {
  const element = document.createElement(tag);
  if (text != null) element.textContent = text;
  if (className) element.className = className;
  return element;
}

async function json(path, body) {
  const options = {cache: "no-store"};
  if (body !== undefined) {
    options.method = "POST";
    options.headers = {"Content-Type": "application/json"};
    options.body = JSON.stringify(body);
  }
  const response = await fetch(path, options);
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "Request failed (" + response.status + ").");
  return result;
}

function locationKey(text) {
  return text.toLowerCase().replace(/[^a-z0-9]+/g, "");
}

function groupingLocation(location) {
  const name = locationKey(location);
  const shorter = locationKey(location.split(/\s+(?:above|on|orbiting)\s+/i, 1)[0]);
  for (const key of [name, shorter]) {
    const names = chartNames.get(key);
    if (names?.size === 1) return [...names][0];
  }
  return location.trim();
}

function applyHomeBase(value) {
  if (value === homeBase) return false;
  const input = $("current-location");
  let start = value || input.value;
  if (homeBase === undefined) {
    let saved;
    try {
      saved = JSON.parse(localStorage.getItem(START_LOCATION_KEY));
    } catch {
      // Location memory is optional when browser storage is unavailable.
    }
    const remembered = typeof saved?.start === "string" ? saved.start : "";
    start = input.value || (value && value !== saved?.homeBase ? value : remembered || value);
  }
  homeBase = value;
  if (start === input.value) return false;
  input.value = start;
  invalidateRoute();
  return true;
}

function rememberStart(start) {
  try {
    localStorage.setItem(START_LOCATION_KEY, JSON.stringify({start, homeBase}));
  } catch {
    // The current location still works without browser storage.
  }
}

async function loadChart() {
  try {
    const data = await json("chart.json");
    const systems = new Map(data.systems.map(system => [system.id, system.name]));
    for (const point of data.points) {
      const system = systems.get(point.system);
      const label = point.name + " (" + system + ")";
      const option = node("option");
      option.value = label;
      $("chart-locations").append(option);
      for (const name of [point.name, ...(point.aliases || [])]) {
        for (const value of [name, name + " " + system, system + " " + name]) {
          const key = locationKey(value);
          if (!chartNames.has(key)) chartNames.set(key, new Set());
          chartNames.get(key).add(label);
        }
      }
    }
    const source = node("a", "Chart data source");
    source.href = data.source.url;
    source.target = "_blank";
    source.rel = "noopener";
    $("chart-source").replaceChildren(source, " · " + data.source.build);
    chartReady = true;
    updateControls();
    renderStops();
    findRoute();
  } catch {
    $("route-status").textContent = "Star chart data could not be loaded.";
  }
}

function containerLots(quantity, maximum) {
  const boxes = new Map();
  for (const size of boxSizes) {
    if (size > maximum) continue;
    const count = Math.floor(quantity / size);
    if (count) boxes.set(size, count);
    quantity %= size;
  }
  return boxes;
}

function loadingPlan() {
  const override = Number($("size").value);
  const groups = new Map();
  let needsQuantity = false, needsSize = false, exceedsSize = false, needsReview = false;

  function add(location, direction, commodity, quantity, inferred, contract) {
    const label = groupingLocation(location);
    const place = locationKey(label);
    if (!groups.has(place)) groups.set(place, {label, rows: new Map()});
    const {rows} = groups.get(place);
    const key = direction + "\n" + commodity.toLowerCase();
    if (!rows.has(key)) rows.set(key, {
      direction, commodity, known: 0, unknown: 0, inferred: false, unestimated: false, boxes: new Map(),
    });
    const row = rows.get(key);
    const maximum = override || contract.max_box_scu;
    exceedsSize ||= Boolean(override && contract.max_box_scu && override > contract.max_box_scu);
    if (quantity == null) {
      row.unknown++;
      needsQuantity = true;
    } else {
      row.known += quantity;
      row.inferred ||= inferred;
      if (!maximum) row.unestimated = needsSize = true;
      else for (const [size, count] of containerLots(quantity, maximum)) {
        row.boxes.set(size, (row.boxes.get(size) || 0) + count);
      }
    }
  }

  for (const contract of selected) {
    for (const delivery of contract.deliveries) {
      needsReview ||= !delivery.pickups.length;
      for (const pickup of delivery.pickups) {
        const inferred = pickup.scu == null && delivery.pickups.length === 1;
        add(pickup.location, "Pickup", delivery.commodity, inferred ? delivery.scu : pickup.scu, inferred, contract);
      }
      add(delivery.destination, "Drop-off", delivery.commodity, delivery.scu, false, contract);
    }
    needsReview ||= contract.unresolved_objectives.length > 0 || !contract.deliveries.length;
    for (const pickup of contract.unresolved_objectives) {
      if (pickup.location) add(pickup.location, "Pickup", pickup.commodity, pickup.scu, false, contract);
    }
  }

  const stops = [...groups.values()].sort((a, b) => a.label.localeCompare(b.label)).map(({label, rows}) => ({
    label,
    rows: [...rows.values()].sort((a, b) => Number(a.direction === "Drop-off") -
      Number(b.direction === "Drop-off") || a.commodity.localeCompare(b.commodity)),
  }));
  const notes = [];
  if (needsQuantity) notes.push("Some pickups have no per-location quantity in the contract.");
  if (needsSize) notes.push("Choose a box size to estimate shipments with no recognized container size.");
  if (exceedsSize) notes.push("The selected estimate size exceeds the stated container size on at least one contract.");
  if (needsReview) notes.push("Some objectives could not be matched. Check the recognized text against the screenshot.");
  return {stops, notes};
}

function renderStops() {
  const container = $("stops");
  container.replaceChildren();
  if (!selected.length) return;
  const {stops, notes} = loadingPlan();
  for (const {label, rows} of stops) {
    const stop = node("section", null, "stop");
    const table = node("table");
    const header = table.createTHead().insertRow();
    for (const title of ["Action", "Commodity", "Total quantity", "Estimated boxes"]) {
      const cell = node("th", title);
      cell.scope = "col";
      header.append(cell);
    }
    const tableBody = table.createTBody();
    for (const row of rows) {
      const cells = tableBody.insertRow();
      const color = row.direction === "Pickup" ? "pickup" : "dropoff";
      cells.insertCell().append(node("span", row.direction, color));
      cells.insertCell().textContent = row.commodity;
      const amount = cells.insertCell();
      if (row.known || !row.unknown) {
        amount.append(node("span", number.format(row.known) + " SCU", "amount " + color));
      }
      if (row.inferred) amount.append(node("small", "Includes inferred pickup "));
      if (row.unknown) amount.append(node("small", row.known ? "+ unknown" : "Unknown"));
      const boxes = cells.insertCell();
      for (const size of boxSizes) {
        if (!row.boxes.has(size)) continue;
        const badge = node("span", number.format(row.boxes.get(size)) + " × " + size + " SCU", "box");
        badge.dataset.size = size;
        boxes.append(badge);
      }
      if (!row.boxes.size) boxes.textContent = row.unknown ? "Quantity needed" : "—";
      else if (row.unknown || row.unestimated) boxes.append(node("small", "Known estimates only"));
    }
    const scroll = node("div", null, "scroll");
    scroll.append(table);
    stop.append(node("h3", label), scroll);
    container.append(stop);
  }
  $("review").textContent = notes.join(" ");
  $("review").hidden = !notes.length;
}

function renderEvidence() {
  const contract = selected.find(item => String(item.id) === $("evidence-contract").value);
  if (!contract) return;
  $("evidence-metadata").textContent = [
    contract.category, contract.mission_type,
    contract.reward_auec == null ? "Reward unreadable" : number.format(contract.reward_auec) + " aUEC",
    contract.mentioned_box_sizes_scu.length ?
      "Container sizes: " + contract.mentioned_box_sizes_scu.map(size => size + " SCU").join(", ") : "",
  ].filter(Boolean).join(" · ");
  $("screenshot-link").hidden = !contract.has_screenshot;
  $("no-screenshot").hidden = contract.has_screenshot;
  if (contract.has_screenshot) {
    const path = "capture/" + contract.id + ".png";
    $("screenshot").src = $("screenshot-link").href = path;
  } else {
    $("screenshot").removeAttribute("src");
    $("screenshot-link").removeAttribute("href");
  }
  $("ocr").replaceChildren();
  for (const [field, label] of Object.entries({
    header: "Header and reward", details: "Details", objectives: "Primary objectives", offers: "Offer list",
  })) {
    $("ocr").append(node("h3", label), node("pre", contract.ocr[field] || "No text recognized."));
  }
}

function invalidateRoute() {
  routeVersion++;
  routePlan = null;
  routing = false;
  $("route-result").replaceChildren();
  $("route-status").textContent = "";
  updateControls();
}

function updateControls() {
  const count = selectedIds.size;
  $("selection-count").textContent = count + " selected";
  $("select-all").disabled = !catalog.length || count === catalog.length || managing;
  $("select-none").disabled = !count || managing;
  $("delete-screenshots").disabled = managing || !catalog.some(record => record.has_screenshot && selectedIds.has(record.id));
  $("delete-contracts").disabled = managing || !count;
  $("clear").disabled = managing || !catalog.length;
  $("plan-route").disabled = !chartReady || !selected.length || loadingSelection || routing;
  renderDiscordSections();
}

async function loadSelection({keepRoute = false} = {}) {
  const version = ++selectionVersion;
  const ids = [...selectedIds];
  loadingSelection = Boolean(ids.length);
  if (!keepRoute) {
    invalidateRoute();
    $("route-anchors").replaceChildren();
  }
  updateControls();
  const sections = ["plan", "route", "evidence"];
  if (!ids.length) {
    selected = [];
    for (const section of sections) $(section).hidden = true;
    updateControls();
    return;
  }
  try {
    const contracts = await Promise.all(ids.map(id => json("contract/" + id + ".json")));
    if (version !== selectionVersion) return;
    loadingSelection = false;
    selected = contracts;
    for (const section of sections) $(section).hidden = false;
    const previous = $("evidence-contract").value;
    $("evidence-contract").replaceChildren(...selected.map(contract => new Option(contract.title, contract.id)));
    if (ids.some(id => String(id) === previous)) $("evidence-contract").value = previous;
    renderEvidence();
    renderStops();
    updateControls();
    if (!routePlan) findRoute();
  } catch (error) {
    if (version !== selectionVersion) return;
    loadingSelection = false;
    selected = [];
    for (const section of sections) $(section).hidden = true;
    $("status").textContent = error.message;
    updateControls();
  }
}

function populateList() {
  const choices = $("choices");
  choices.replaceChildren();
  for (const record of catalog) {
    const item = node("li");
    const label = node("label");
    const check = node("input");
    check.type = "checkbox";
    check.value = record.id;
    check.checked = selectedIds.has(record.id);
    const text = node("span", record.title);
    const metadata = [
      record.reward_auec == null ? "" : number.format(record.reward_auec) + " aUEC",
      new Date(record.captured_at).toLocaleString(),
      record.has_screenshot ? "" : "Screenshot removed",
    ].filter(Boolean).join(" · ");
    text.append(node("small", metadata));
    check.addEventListener("change", () => {
      if (check.checked) selectedIds.add(record.id);
      else selectedIds.delete(record.id);
      loadSelection();
    });
    label.append(check, text);
    item.append(label);
    choices.append(item);
  }
  $("empty").hidden = Boolean(catalog.length);
  updateControls();
}

async function refresh() {
  const version = ++refreshVersion;
  try {
    const data = await json("catalog.json");
    if (version !== refreshVersion) return;
    const startChanged = applyHomeBase(data.home_base || "");
    $("status").textContent = data.status;
    if (!boxSizes.length) {
      boxSizes = data.box_sizes_scu;
      $("size").add(new Option("Use each contract’s stated size", ""));
      for (const size of boxSizes) $("size").add(new Option(size + " SCU", size));
    }
    const key = JSON.stringify(data.contracts);
    if (catalogKey === key) {
      if (startChanged) findRoute();
      return;
    }
    const before = new Map(catalog.map(record => [record.id, record]));
    const wasEmpty = !catalog.length;
    catalog = data.contracts;
    catalogKey = key;
    const ids = new Set(catalog.map(record => record.id));
    let selectionChanged = false;
    for (const id of selectedIds) {
      if (!ids.has(id)) {
        selectedIds.delete(id);
        selectionChanged = true;
      }
    }
    if (wasEmpty && catalog.length) {
      selectedIds.add(catalog[0].id);
      selectionChanged = true;
    }
    const evidenceChanged = catalog.some(record => selectedIds.has(record.id) &&
      before.get(record.id)?.has_screenshot !== record.has_screenshot);
    populateList();
    if (selectionChanged || evidenceChanged) loadSelection({keepRoute: !selectionChanged});
    else if (startChanged) findRoute();
  } catch {
    if (version === refreshVersion) {
      $("status").textContent = "Catalog unavailable. Check that the GEX profile and Overlay/Web are running.";
    }
  }
}

async function manage(path, prompt, success) {
  if (managing || !window.confirm(prompt)) return;
  managing = true;
  updateControls();
  const status = $("manage-status");
  status.hidden = false;
  try {
    const result = await json(path, {ids: [...selectedIds]});
    status.textContent = success(result.count);
    await refresh();
  } catch (error) {
    status.textContent = error.message;
  } finally {
    managing = false;
    updateControls();
  }
}

function showMissing(locations) {
  const anchors = $("route-anchors");
  anchors.replaceChildren();
  for (const location of locations) {
    const label = node("label", location + " · chart proxy");
    const input = node("input");
    input.setAttribute("list", "chart-locations");
    input.value = checkedAnchors.get(location) || "";
    input.addEventListener("input", () => {
      checkedAnchors.set(location, input.value.trim());
      invalidateRoute();
    });
    label.append(input);
    anchors.append(label);
  }
}

async function findRoute() {
  const start = $("current-location").value.trim();
  if (!start || !selected.length || !chartReady || loadingSelection || routing) return;
  const version = ++routeVersion;
  routing = true;
  routePlan = null;
  $("plan-route").disabled = true;
  $("route-status").textContent = "Finding a route…";
  $("route-result").replaceChildren();
  renderDiscordSections();
  try {
    const anchors = Object.fromEntries(checkedAnchors);
    const result = await json("route", {ids: selected.map(contract => contract.id), start, anchors});
    if (version !== routeVersion) return;
    rememberStart(result.visits?.[0]?.location || start);
    if (!result.visits) {
      showMissing(result.missing);
      const notes = [];
      if (result.missing.length) notes.push("Choose a chart proxy for each unrecognized stop, then retry.");
      if (result.incomplete.length) notes.push("Some contracts have missing or unresolved objectives: " +
        [...new Set(result.incomplete)].join(", ") + ".");
      $("route-status").textContent = notes.join(" ");
      return;
    }
    routePlan = {...result, proxies: Object.entries(anchors).filter(([location]) =>
      result.visits.some(visit => visit.location === location))};
    $("route-status").textContent = routeSummary(routePlan);
    for (const [index, visit] of result.visits.entries()) {
      const row = node("li", null, "waypoint");
      row.append(node("strong", (index === 0 ? "Start at " : "") + visit.location));
      if (visit.via.length) row.append(node("div", "Via " + visit.via.join(" → "), "muted"));
      if (index) row.append(node("div", routeDistance(visit), "muted"));
      if (visit.pickup.length) row.append(node("div", "Pickup: " + visit.pickup.join(", "), "pickup"));
      if (visit.dropoff.length) row.append(node("div", "Drop-off: " + visit.dropoff.join(", "), "dropoff"));
      $("route-result").append(row);
    }
  } catch (error) {
    if (version === routeVersion) $("route-status").textContent = error.message;
  } finally {
    if (version === routeVersion) {
      routing = false;
      updateControls();
    }
  }
}

function routeDistance(leg) {
  const distance = kilometers.format(leg.distance_m / 1000) + " km";
  return leg.jumps ? distance + " · " + leg.jumps + (leg.jumps === 1 ? " jump" : " jumps") : distance;
}

function routeSummary(route) {
  return (route.exact ? "Shortest chart route" : "Approximate route (search limit reached)") + " · " + routeDistance(route);
}

function markdownText(value) {
  return String(value).replace(/\s+/g, " ").trim()
    .replace(/[\\*_~|\[\]<>#\u0060]/g, "\\$&")
    .replace(/@/g, "@\u200b");
}

function discordSections() {
  const {stops, notes} = loadingPlan();
  const route = [], cargo = [], contracts = [];
  if (routePlan) {
    route.push(routeSummary(routePlan));
    for (const [index, visit] of routePlan.visits.entries()) {
      const actions = [
        visit.pickup.length ? discordActionColors.Pickup + " **Pickup** " + visit.pickup.map(markdownText).join(", ") : "",
        visit.dropoff.length ? discordActionColors["Drop-off"] + " **Drop-off** " + visit.dropoff.map(markdownText).join(", ") : "",
      ].filter(Boolean);
      const lines = [(index + 1) + ". **" + markdownText(visit.location) + "**" +
        (index ? " · " + routeDistance(visit) : " · Start")];
      if (visit.via.length) lines.push("   - Via " + visit.via.map(markdownText).join(" → "));
      if (actions.length) lines.push("   - " + actions.join(" · "));
      route.push(lines.join("\n"));
    }
    for (const [location, anchor] of routePlan.proxies) {
      route.push("- Chart proxy for " + markdownText(location) + " → " + markdownText(anchor));
    }
  }

  const maximum = Number($("size").value);
  cargo.push(maximum ? "Box estimates use up to **" + maximum + " SCU**." :
    "Box estimates use each contract’s stated container size.");
  for (const stop of stops) {
    const lines = ["### " + markdownText(stop.label)];
    for (const row of stop.rows) {
      const known = row.known || !row.unknown ? number.format(row.known) + " SCU" : "Unknown SCU";
      const quantity = known + (row.unknown && row.known ? " + unknown" : "") + (row.inferred ? " (includes inferred pickup)" : "");
      const boxes = boxSizes.filter(size => row.boxes.has(size))
        .map(size => discordBoxColors[size] + " " + number.format(row.boxes.get(size)) + " × " + size + " SCU");
      lines.push("- " + discordActionColors[row.direction] + " **" + row.direction + "** " +
        markdownText(row.commodity) + " · " + quantity +
        (boxes.length ? " · Est. " + boxes.join(" + ") + (row.unknown || row.unestimated ? " (known estimates only)" : "") : ""));
    }
    cargo.push(lines.join("\n"));
  }
  if (notes.length) cargo.push(notes.map(note => "- " + note).join("\n"));

  const reward = selected.reduce((sum, contract) => sum + (contract.reward_auec || 0), 0);
  const rewardUnknown = selected.some(contract => contract.reward_auec == null);
  if (selected.some(contract => contract.reward_auec != null)) {
    contracts.push((rewardUnknown ? "Known payout" : "Total payout") + " **" + number.format(reward) + " aUEC**");
  }
  for (const contract of selected) {
    const metadata = [
      contract.category, contract.mission_type,
      contract.reward_auec == null ? "Reward unreadable" : number.format(contract.reward_auec) + " aUEC",
      contract.mentioned_box_sizes_scu.length ?
        "Stated sizes " + contract.mentioned_box_sizes_scu.map(size => (discordBoxColors[size] || "") + " " + size + " SCU").join(", ") :
        "Box size unstated or unreadable",
    ].filter(Boolean).map(markdownText);
    const lines = ["### " + markdownText(contract.title), metadata.join(" · ")];
    for (const delivery of contract.deliveries) {
      lines.push("- " + discordActionColors["Drop-off"] + " Deliver " + number.format(delivery.scu) + " SCU of " +
        markdownText(delivery.commodity) +
        " to " + markdownText(delivery.destination));
      for (const pickup of delivery.pickups) {
        const quantity = pickup.scu == null ? (delivery.pickups.length === 1 ?
          number.format(delivery.scu) + " SCU inferred" : "quantity unknown") : number.format(pickup.scu) + " SCU";
        lines.push("  - " + discordActionColors.Pickup + " Collect from " + markdownText(pickup.location) + " (" + quantity + ")");
      }
    }
    for (const objective of contract.unresolved_objectives) {
      const text = objective.text || [objective.commodity, objective.location,
        objective.scu == null ? "quantity unknown" : number.format(objective.scu) + " SCU"].join(" · ");
      lines.push("- Unresolved objective · " + markdownText(text));
    }
    contracts.push(lines.join("\n"));
  }
  return [
    {title: "Route", copyLabel: "route", blocks: route},
    {title: "Cargo by location", copyLabel: "cargo", blocks: cargo},
    {title: "Contracts", copyLabel: "contracts", blocks: contracts},
  ];
}

function splitDiscordBlock(block, limit) {
  const parts = [];
  // Prefer a line or word boundary. A single long OCR token still has to fit.
  while (block.length > limit) {
    let split = block.lastIndexOf("\n", limit);
    if (split < limit / 2) split = block.lastIndexOf(" ", limit);
    if (split < limit / 2) {
      split = limit;
      const trailing = block.charCodeAt(split - 1);
      if (trailing >= 0xd800 && trailing <= 0xdbff) split--;
    }
    parts.push(block.slice(0, split).trimEnd());
    block = block.slice(split).trimStart();
  }
  if (block) parts.push(block);
  return parts;
}

function discordMessages(section) {
  const heading = "## Hauling plan · " + section.title;
  // Reserve space for the part numbers before choosing boundaries.
  const digits = String(section.blocks.join("\n\n").length).length;
  const limit = DISCORD_LIMIT - heading.length - 2 - (4 + 2 * digits);
  const bodies = [];
  let body = "";
  for (const block of section.blocks) {
    for (const part of splitDiscordBlock(block, limit)) {
      const joined = body ? body + "\n\n" + part : part;
      if (joined.length > limit) {
        bodies.push(body);
        body = part;
      } else {
        body = joined;
      }
    }
  }
  if (body) bodies.push(body);
  return bodies.map((text, index) => heading +
    (bodies.length > 1 ? " (" + (index + 1) + "/" + bodies.length + ")" : "") + "\n\n" + text);
}

function renderDiscordSections() {
  const ready = selectedIds.size && selected.length === selectedIds.size &&
    selected.every(record => selectedIds.has(record.id));
  $("discord-share").hidden = !ready;
  const sections = ready ? discordSections() : [];
  const key = JSON.stringify(sections);
  if (key === discordKey) return;
  discordKey = key;
  haulingImagePreview.reset();
  $("discord-sections").replaceChildren();
  $("discord-status").hidden = true;
  $("discord-markdown").hidden = true;
  for (const section of sections) {
    const group = node("div");
    group.append(node("h3", section.title));
    const messages = discordMessages(section);
    if (!messages.length) {
      group.append(node("p", "Calculate a route to copy it.", "muted"));
    } else {
      const buttons = node("div", null, "toolbar");
      messages.forEach((markdown, index) => {
        const part = messages.length > 1 ? " " + (index + 1) + "/" + messages.length : "";
        const button = node("button", "Copy " + section.copyLabel + part, "primary");
        button.type = "button";
        button.addEventListener("click", () => copyForDiscord(markdown, section.title + part, button));
        buttons.append(button);
      });
      group.append(buttons);
    }
    $("discord-sections").append(group);
  }
}

async function copyForDiscord(markdown, label, button) {
  if (copyingDiscord || markdown.length > DISCORD_LIMIT) return;
  copyingDiscord = true;
  try {
    await writeDiscordPart(markdown, label, button);
  } finally {
    copyingDiscord = false;
  }
}

async function writeDiscordPart(markdown, label, button) {
  const field = $("discord-markdown");
  const notice = $("discord-status");
  field.value = markdown;
  field.hidden = true;
  let copied = false;
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(markdown);
      copied = true;
    }
  } catch {
    // Fall back for browsers that restrict clipboard access on an HTTP LAN page.
  }
  if (!copied) {
    field.hidden = false;
    field.focus();
    field.select();
    try {
      copied = document.execCommand("copy");
    } catch {
      // Keep the selected text available for manual copying.
    }
    if (copied) {
      field.hidden = true;
      button.focus();
    }
  }
  notice.hidden = false;
  notice.textContent = copied ? label + " copied (" + number.format(markdown.length) + " characters). Paste it into Discord." :
    "Automatic copying is unavailable. Copy the selected Markdown for " + label + ".";
}

function downloadShareFile(file, filename) {
  const url = URL.createObjectURL(file);
  const link = node("a");
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function downloadDiscordMarkdown() {
  const markdown = ["# Star Citizen Hauling Plan", ...discordSections().map(section =>
    ["## " + section.title, ...(section.blocks.length ? section.blocks : ["No route calculated."])].join("\n\n"))];
  const file = new Blob([markdown.join("\n\n")], {type: "text/markdown;charset=utf-8"});
  downloadShareFile(file, "star-citizen-hauling-plan.md");
}

async function refreshDesignMode() {
  try {
    const info = await json("/api/session");
    $("design-mode").hidden = !info.design_mode;
  } catch {
    $("design-mode").hidden = true;
  }
}

$("select-all").addEventListener("click", () => {
  for (const record of catalog) selectedIds.add(record.id);
  populateList();
  loadSelection();
});
$("select-none").addEventListener("click", () => {
  selectedIds.clear();
  populateList();
  loadSelection();
});
$("delete-screenshots").addEventListener("click", () =>
  manage("manage/screenshots", "Delete screenshots for the selected contracts? Their records and text will be kept.",
    count => count + (count === 1 ? " screenshot deleted." : " screenshots deleted.")));
$("delete-contracts").addEventListener("click", () =>
  manage("manage/contracts", "Delete the selected contracts and their screenshots?",
    count => count + (count === 1 ? " record deleted." : " records deleted.")));
$("clear").addEventListener("click", () =>
  manage("manage/clear", "Permanently delete all contracts and screenshots from this catalog?",
    count => "Catalog cleared. " + count + (count === 1 ? " record deleted." : " records deleted.")));
$("discord-download").addEventListener("click", downloadDiscordMarkdown);
$("discord-download-complete-image").addEventListener("click", () => haulingImagePreview.show(discordSections(), downloadShareFile));
$("discord-preview-images").addEventListener("click", () => haulingImagePreview.show(discordSections()));
$("evidence-contract").addEventListener("change", renderEvidence);
$("size").addEventListener("change", () => {
  renderStops();
  renderDiscordSections();
});
$("route-form").addEventListener("submit", event => {
  event.preventDefault();
  findRoute();
});
$("current-location").addEventListener("input", invalidateRoute);
$("current-location").addEventListener("change", findRoute);
loadChart();

async function poll() {
  await Promise.all([refreshDesignMode(), managing ? null : refresh()]);
  setTimeout(poll, 2000);
}
poll();
