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

// Component frames keep only their own content in the document. Shared reset
// handlers still use the original targets when a station or connection changes.
const targets = new Map(Array.from(document.querySelectorAll("[id]"), element => [element.id, element]));
const byId = id => targets.get(id);
const navigation = byId("navigation");
const schemaPicker = byId("schema");
const panel = byId("cockpit");
const component = new URL(location.href).searchParams.get("component");
const editorPage = document.createElement("iframe");
editorPage.id = "editor-page";
editorPage.hidden = true;
if (!component) panel.append(editorPage);
const instrument = /^(speed|altitude)-units$/.exec(component)?.[1];
function makeUnitButton(instrument) {
    const unitButton = document.createElement("button");
    unitButton.className = "unit-selector";
    unitButton.title = "Switch " + instrument + " units";
    unitButton.textContent = instrument.toUpperCase();
    unitButton.onclick = async () => {
        unitButton.disabled = true;
        try {
            const response = await fetch("units", {
                method: "POST", headers: {"Content-Type": "application/json"},
                body: JSON.stringify({instrument}),
            });
            if (!response.ok) throw new Error();
            const result = await response.json();
            unitButton.textContent = instrument.toUpperCase() + " · " + result.unit;
        } catch {
            unitButton.textContent = "Retry " + instrument;
        } finally {
            unitButton.disabled = false;
        }
    };
    return unitButton;
}
const unitButton = instrument && makeUnitButton(instrument);
if (component) {
    document.body.classList.add("component");
    const sections = ["shields", "target", "scanner", "actions", "limiters", "charts", "collections", "countermeasure-counts", "readings"];
    const content = unitButton || (sections.includes(component) && byId(component));
    document.body.replaceChildren(byId("feedback"));
    if (content) document.body.prepend(content);
}
const panelViewport = byId("panel-viewport");
const footer = byId("cockpit-footer");
const fitButton = byId("fit-panel");
const fullscreenButton = byId("panel-fullscreen");
const landscape = matchMedia("(min-aspect-ratio: 4/3)");
let fitOverride = null;
const enterFullscreen = document.documentElement.requestFullscreen || document.documentElement.webkitRequestFullscreen;
const exitFullscreen = document.exitFullscreen || document.webkitExitFullscreen;
const sections = new Map();
const unavailable = {
    "not-in-schema": "Unavailable in schema",
    "not-in-build": "Unavailable in running build",
    "not-reported": "No current data",
    disabled: "Disabled in GremlinEx",
};
const number = new Intl.NumberFormat(undefined, {maximumFractionDigits: 2});
const percent = new Intl.NumberFormat(undefined, {style: "percent", maximumFractionDigits: 1});
const shortLabels = {
    "Landing gear": "Gear",
    "Wings / transformation": "Wings",
    "Exterior lights": "Lights",
    "Breathable atmosphere": "Breathable",
    "Enhanced stick precision (ESP)": "ESP",
    "Coupled flight": "Coupled",
    "G-force safety": "G-safe",
    "Gravity compensation": "Gravity comp",
    "Wind compensation": "Wind comp",
    "Proximity assist": "Proximity",
    "Landing proximity assist": "Landing prox",
    "Command behaviour": "Command",
    "Shield generators": "Shield gen",
    "Gravity generators": "Grav gen",
    "Light amplification": "Light amp",
    "Quantum drive": "Q-drive",
    "Quantum fuel": "Q-fuel",
    "Hydrogen fuel": "H₂ fuel",
    "Vehicle health": "Hull",
    "Engage / disengage quantum": "Engage quantum",
};
let currentView;
let refreshTimer;
let request;
let connection;
let feedbackTimer;

function node(tag, text, className) {
    const element = document.createElement(tag);
    if (text !== undefined) element.textContent = text;
    if (className) element.className = className;
    return element;
}

function graphic(source, className) {
    const image = node("img", undefined, className);
    image.src = source;
    image.alt = "";
    image.draggable = false;
    return image;
}

function paragraph(id, text) {
    const element = byId(id);
    element.textContent = text;
    element.hidden = !text;
}

function selectedSchema() {
    const selected = new URL(location.href).searchParams.get("schema") || "auto";
    return /^(auto|[0-9]{1,9}\.[0-9]{1,9})$/.test(selected) ? selected : "auto";
}

function activePage() {
    const page = location.hash.slice(1);
    return /^[a-z]+$/.test(page) ? page : "main";
}

function schemaOptions(data, selected) {
    const options = ["auto", ...data.revisions];
    if (options.join() !== Array.from(schemaPicker.options, (option) => option.value).join()) {
        schemaPicker.replaceChildren(...options.map((id) => new Option(id === "auto" ? "Automatic" : id, id)));
    }
    schemaPicker.value = selected;
}

function renderNavigation(pages, current) {
    if (!navigation.dataset.loaded) {
        navigation.replaceChildren(...pages.map(({id, label}) => {
            const link = node("a");
            link.href = "#" + id;
            link.dataset.page = id;
            link.append(graphic("art/nav-" + id + ".png", "station-icon"), node("span", label));
            return link;
        }));
        navigation.dataset.loaded = "true";
    }
    for (const link of navigation.children) {
        const id = link.dataset.page;
        const selected = id === current;
        if (selected) link.setAttribute("aria-current", "page");
        else link.removeAttribute("aria-current");
        const artwork = "art/nav-" + id + (selected ? "-active" : "") + ".png";
        if (link.firstElementChild.getAttribute("src") !== artwork) link.firstElementChild.src = artwork;
    }
}

function format(value, path) {
    if (value === null || value === undefined || value === "") return "—";
    if (typeof value === "number") {
        if (path === "vehicle/flight/instruments/heading") {
            const degrees = ((Math.round(value) % 360) + 360) % 360;
            return String(degrees).padStart(3, "0");
        }
        if (path === "vehicle/flight/instruments/speed" || path === "vehicle/flight/instruments/altitude") {
            return number.format(Math.round(value) || 0);
        }
        if (path?.endsWith("ends-at-unix-ms") && value > 0) {
            const date = new Date(value);
            if (!Number.isNaN(date.getTime())) return date.toLocaleString();
        }
        return number.format(value);
    }
    if (typeof value === "boolean") return value ? "On" : "Off";
    return value;
}

function readingValue(reading) {
    if (reading.state === "live" && reading.meter) return percent.format(reading.fraction);
    return reading.state === "live" ? format(reading.value, reading.path) : unavailable[reading.state];
}

function card(title, className = "") {
    const element = node("section", undefined, ("card " + className).trim());
    element.append(node("h3", title));
    return element;
}

function renderChanged(id, data, builder) {
    const signature = JSON.stringify(data);
    if (sections.get(id) !== signature) {
        byId(id).replaceChildren(...data.map(builder));
        sections.set(id, signature);
    }
}

function lampGraphic(lamp) {
    return graphic("art/lamp-" + lamp + ".png", "lamp");
}

const deploymentNames = {off: "Stowed", transit: "Transitioning", on: "Deployed"};

function deploymentLights() {
    const lights = node("span", undefined, "deployment-lights");
    lights.setAttribute("role", "img");
    for (const state of Object.keys(deploymentNames)) {
        const lens = graphic("art/lamp-off.png", "deployment-light");
        lens.dataset.state = state;
        lights.append(lens);
    }
    updateDeploymentLights(lights, "unknown");
    return lights;
}

function updateDeploymentLights(lights, state) {
    if (lights.dataset.active === state) return;
    lights.dataset.active = state;
    lights.setAttribute("aria-label", deploymentNames[state] || "Deployment state unavailable");
    for (const lens of lights.children) {
        const lit = lens.dataset.state === state;
        lens.dataset.lit = lit;
        const art = lit ? (state === "transit" ? "transit" : "on") : "off";
        lens.src = "art/lamp-" + art + ".png";
    }
}

function meter(fraction, label, kind) {
    const strip = node("span", undefined, "meter");
    if (kind === "resource") {
        strip.dataset.level = fraction <= .15 ? "critical" : fraction <= .30 ? "low" : "normal";
    } else if (kind === "loss") {
        strip.dataset.level = fraction >= .05 ? "critical" : fraction >= .01 ? "low" : "normal";
    }
    const slots = 16;
    strip.setAttribute("role", "meter");
    strip.setAttribute("aria-label", label);
    strip.setAttribute("aria-valuemin", "0");
    strip.setAttribute("aria-valuemax", "100");
    strip.setAttribute("aria-valuenow", String(Math.round(fraction * 1000) / 10));
    for (let index = 0; index < slots; index++) {
        const segment = node("span");
        segment.style.setProperty("--level", Math.max(0, Math.min(1, fraction * slots - index)));
        strip.append(segment);
    }
    return strip;
}

function renderReadings(group) {
    const element = card(group.title);
    appendReadings(element, group);
    return element;
}

// Reuse the live node when a group is rebuilt for a different reading.
const numericDisplays = new Map();
const displayOptions = new URL(location.href).searchParams;
function numericDisplay(reading) {
    const key = reading.path;
    const smooth = displayOptions.has("smooth") ? displayOptions.get("smooth") === "1" : !!reading.unitControl;
    const whole = displayOptions.has("whole") ? displayOptions.get("whole") === "1" : !!reading.unitControl;
    if (reading.state !== "live" || !Number.isFinite(reading.value) || (!smooth && !whole) ||
        reading.meter || key.endsWith("/heading") || key.endsWith("ends-at-unix-ms")) {
        numericDisplays.delete(key);
        return null;
    }
    let display = numericDisplays.get(key);
    if (!display || display.unit !== reading.unit) {
        const text = node("span", "", "numeric-display");
        display = new GexReadout(text, value => { text.textContent = format(value, key); }, {smooth, whole});
        display.unit = reading.unit;
        numericDisplays.set(key, display);
    }
    display.set(reading.value);
    return display.element;
}

function appendReadings(element, group) {
    const lamps = node("dl", undefined, "annunciators");
    const list = node("dl", undefined, "readouts");
    const metered = new Set(group.readings.filter((reading) => reading.fraction !== undefined).map((reading) => reading.path));
    for (const reading of group.readings) {
        if (reading.path === "vehicle/name" && reading.state === "live") continue;
        if (reading.path.endsWith("/max") && metered.has(reading.path.replace(/\/max$/, "/current"))) continue;
        const description = readingValue(reading);
        const row = node("div", undefined, reading.lamp ? "annunciator" : "readout");
        const name = shortLabels[reading.label] || reading.label;
        const label = node("dt", name);
        if (reading.unitControl) {
            const button = makeUnitButton(reading.unitControl);
            button.textContent = name + " · " + reading.unit;
            label.replaceChildren(button);
        }
        const value = node("dd");
        row.title = reading.label + " · " + description;
        row.dataset.state = reading.state;
        if (reading.lamp) {
            row.dataset.lamp = reading.lamp;
            value.append(lampGraphic(reading.lamp));
            value.append(node("span", description, "visually-hidden"));
            row.append(label, value);
            lamps.append(row);
            continue;
        }
        if (reading.icon) label.prepend(graphic("art/icon-" + reading.icon + ".png", "readout-icon"));
        const display = numericDisplay(reading);
        if (display) value.append(display);
        else if (reading.image) value.append(graphic(reading.image, "segment"), node("span", description, "visually-hidden"));
        else value.append(node("span", reading.state === "live" ? description : "—"));
        if (reading.fraction !== undefined) value.append(meter(reading.fraction, reading.label, reading.meter));
        if (reading.instrument) row.classList.add("instrument-value");
        row.append(label, value);
        if (reading.state !== "live") value.append(node("span", description, "visually-hidden"));
        list.append(row);
    }
    if (lamps.children.length) element.append(lamps);
    if (list.children.length) element.append(list);
}

function renderCollection(collection) {
    const element = card(collection.title);
    if (!collection.rows.length) {
        const placeholder = node("p", "—", "muted");
        placeholder.title = unavailable[collection.state];
        placeholder.append(node("span", unavailable[collection.state], "visually-hidden"));
        element.append(placeholder);
        return element;
    }
    const table = node("table");
    const header = table.createTHead().insertRow();
    for (const label of collection.columns) {
        const heading = node("th", label);
        heading.scope = "col";
        header.append(heading);
    }
    const body = table.createTBody();
    for (const row of collection.rows) {
        const line = body.insertRow();
        for (const value of row) {
            const cell = node("td");
            if (typeof value === "boolean") {
                cell.append(lampGraphic(value ? "on" : "off"), node("span", format(value), "visually-hidden"));
                cell.title = format(value);
            } else {
                cell.textContent = format(value);
            }
            line.append(cell);
        }
    }
    const wrapper = node("div", undefined, "scroll");
    wrapper.append(table);
    element.append(wrapper);
    return element;
}

function renderActions(group) {
    if (group.switches) return renderSwitches(group);
    const element = card(group.title);
    element.dataset.group = group.title;
    if (["Flight controls", "Target selection", "Mining controls", "Scanning controls", "IFCS modes"].includes(group.title)) {
        element.classList.add("primary-controls");
    }
    if (!group.controls.length) {
        element.append(node("p", "No actions advertised for this schema.", "muted"));
        return element;
    }
    const list = node("div", undefined, "control-list");
    if (group.indicators) list.classList.add("component-buttons");
    if (group.title === "Other game actions") {
        element.classList.add("additional-controls-card");
        list.classList.add("additional-game-controls");
    }
    if (group.controls.some((action) => action.annunciator)) list.classList.add("ifcs-keys");
    if (group.title === "Shield allocation") {
        element.classList.add("shield-controls");
        list.classList.add("shield-pad");
    }
    const power = group.title === "Power distribution";
    if (power) list.classList.add("power-controls");
    const pairs = new Map();
    const unavailableControls = [];
    for (const action of group.controls) {
        const wrapper = node("div", undefined, "control");
        if (group.title === "Shield allocation") wrapper.style.gridArea = action.label.toLowerCase();
        const short = action.label.replace(/^Toggle /, "").replace(/^./, (first) => first.toUpperCase());
        const button = node("button");
        button.type = "button";
        button.disabled = !action.source;
        button.dataset.controlId = action.id;
        button.className = "control-key";
        if (action.annunciator) {
            button.classList.add("annunciator-key");
            button.append(node("span", undefined, "annunciator-face"));
        }
        if (group.title === "Emotes") {
            button.classList.add("emote-key");
            button.append(graphic("emote-key.svg", "emote-cap"));
        } else if (action.symbol) {
            button.classList.add("flight-symbol");
            button.append(graphic("icons/" + action.symbol + ".svg", "key-icon"));
        } else if (action.icon) button.append(graphic("art/icon-" + action.icon + ".png", "key-icon"));
        const adjustment = power ? action.label.match(/^(.*) [−+]$/) : null;
        if (!adjustment) {
            const label = node("span", shortLabels[short] || short, "key-label");
            if (action.gear) label.append(" ", node("span", "", "gear-state"));
            button.append(label);
        }
        if (action.hasFeedback && !action.annunciator && !action.deployment) button.append(lampGraphic("unknown"));
        button.title = action.reason ? action.label + " · " + action.reason : action.label;
        button.setAttribute("aria-label", button.title);
        wrapper.title = button.title;
        wrapper.append(button);
        if (action.deployment) {
            wrapper.classList.add("with-deployment-lights");
            wrapper.append(deploymentLights());
        }
        if (!action.source && !action.annunciator) {
            unavailableControls.push(button.title);
        }
        let hold;
        if (action.holdable && group.title !== "Emotes") {
            const label = node("label", "Hold (ms)", "hold");
            hold = node("input");
            hold.type = "number";
            hold.min = "0";
            hold.max = "60000";
            hold.value = "0";
            hold.required = true;
            hold.setAttribute("aria-label", action.label + " hold duration in milliseconds");
            label.append(hold);
            wrapper.append(label);
        }
        button.addEventListener("click", async () => {
            if (hold && !hold.reportValidity()) return;
            button.disabled = true;
            try {
                await sendAction(action.command || action.id, hold ? hold.valueAsNumber : 0);
            } finally {
                // Refresh may have replaced this button while its request was pending.
                if (button.isConnected) button.disabled = !connection;
            }
        });
        if (adjustment) {
            const name = adjustment[1];
            if (!pairs.has(name)) {
                const component = node("div", undefined, "power-component");
                const keys = node("div", undefined, "power-keys");
                component.append(node("span", name, "power-label"), keys);
                list.append(component);
                pairs.set(name, keys);
            }
            pairs.get(name).append(wrapper);
        } else {
            if (power) wrapper.classList.add("power-reset");
            list.append(wrapper);
        }
    }
    element.append(list);
    if (group.indicators) appendReadings(element, {readings: group.indicators});
    if (unavailableControls.length) {
        const details = node("details", undefined, "control-details");
        const notes = node("ul");
        notes.append(...unavailableControls.map((description) => node("li", description)));
        details.append(node("summary", unavailableControls.length + " unavailable"), notes);
        element.append(details);
    }
    return element;
}

function renderSwitches(group) {
    const element = card(group.title, "switch-group");
    const list = node("div", undefined, "switch-deck");
    for (const control of group.switches) {
        const unit = node("div", undefined, "switch-unit");
        unit.dataset.switchName = control.name;
        unit.dataset.preset = control.preset;
        const face = graphic("art/switch-" + control.preset + "-middle.png", "switch-face");
        unit.append(node("span", control.name, "switch-name"), face);
        for (const [index, action] of control.positions.entries()) {
            const slot = index === 0 ? "first" : "last";
            const button = node("button", action.label, "switch-detent");
            button.type = "button";
            button.disabled = !action.source;
            button.dataset.slot = slot;
            button.setAttribute("aria-label", control.name + " · " + action.label);
            button.title = action.reason || button.getAttribute("aria-label");
            button.addEventListener("click", () => sendAction(action.id, 0));
            unit.append(button);
        }
        list.append(unit);
    }
    element.append(list);
    return element;
}

function renderLimiters(axes) {
    const host = byId("limiters");
    const layout = JSON.stringify([connection, axes.map(({id, label, value}) => [id, label, value != null])]);
    if (host.dataset.layout !== layout) {
        host.dataset.layout = layout;
        host.replaceChildren();
        if (!axes.length) return;
        const element = card(axes[0].id === "laser" ? "Laser" : axes.length === 1 ? "Turret" : "Flight limits", "limiter-card");
        const faders = component === "limiters" && ["main", "combat", "mining"].includes(currentView.page);
        if (faders) element.classList.add("flight-faders");
        const bank = node("div", undefined, "slider-bank");
        for (const axis of axes) {
            const label = node("label", undefined, "limiter");
            label.dataset.axis = axis.id;
            const slider = node("input");
            slider.type = "range";
            slider.min = "0";
            slider.max = "100";
            slider.step = "1";
            slider.disabled = axis.value == null;
            slider.setAttribute("aria-label", axis.label);
            slider.setAttribute("aria-orientation", "vertical");
            if (slider.disabled) label.title = "Requires a connected game and a mapped axis in the active profile.";
            const output = node("output");
            const view = currentView;
            const session = connection;
            let pending = null;
            let sending = false;
            let lastEdit = 0;
            function display() {
                output.textContent = slider.disabled ? "—" : slider.value + "%";
                label.style.setProperty("--level", slider.disabled ? "0%" : slider.value + "%");
                slider.setAttribute("aria-valuetext", output.textContent);
            }
            // Keep one request in flight and coalesce drag events to the most recent position.
            async function flush() {
                sending = true;
                try {
                    while (pending !== null && view === currentView && session === connection && slider.isConnected) {
                        const value = pending;
                        pending = null;
                        const reply = await fetch("axis", {
                            method: "POST", headers: {"Content-Type": "application/json"},
                            body: JSON.stringify({page: view.page, schema: view.schema, session, action: axis.id, value}),
                        });
                        if (!reply.ok) throw new Error((await reply.json()).error || "Limiter unavailable.");
                    }
                } catch (error) {
                    pending = null;
                    if (view === currentView) message(error.message, true);
                } finally {
                    sending = false;
                }
            }
            slider.addEventListener("input", () => {
                lastEdit = performance.now();
                display();
                pending = (slider.valueAsNumber - 50) / 50;
                if (!sending) flush();
            });
            slider.sync = value => {
                if (sending || slider.matches(":active") || (lastEdit && performance.now() - lastEdit < 200)) return;
                slider.value = String(Math.round(((value ?? 0) + 1) * 50));
                display();
            };
            if (faders) {
                const rail = node("div", undefined, "fader-rail");
                rail.append(slider);
                label.append(node("span", axis.id === "laser" ? "Power" : axis.id === "acceleration" ? "Accel" : "Speed"), output, rail);
            } else {
                label.append(node("span", axis.label), slider, output);
            }
            bank.append(label);
        }
        element.append(bank);
        host.append(element);
    }
    host.querySelectorAll("input").forEach((slider, index) => slider.sync(axes[index].value));
}

// The game exposes relative focus commands only. Calibrate at an end stop
// when no level is reported and coalesce changes while the slider moves.
const scanner = byId("scanner");
const focusSlider = scanner.querySelector("input");
const focusOutput = scanner.querySelector("output");
let focusSession, focusLevel, focusGoal, adjusting = false;
function paintFocus(level, estimated) {
    focusSlider.value = level ?? 0;
    focusSlider.closest("label").style.setProperty("--level", focusSlider.valueAsNumber / 6 * 100 + "%");
    focusOutput.textContent = level == null ? "—" : (estimated ? "~" : "") + level + "/6";
    scanner.querySelectorAll("[data-level]").forEach(button =>
        button.setAttribute("aria-pressed", String(Number(button.dataset.level) === level)));
}
async function moveFocus(level) {
    if (!connection || focusSlider.disabled) return;
    focusGoal = level;
    paintFocus(level, true);
    if (adjusting) return;
    adjusting = true;
    const session = connection;
    const view = currentView;
    try {
        // Anchor at the nearer end. Never replay a pending movement on reconnect.
        let anchor = focusLevel == null ? 6 : 0;
        const direction = level > 3 ? 1 : -1;
        while ((anchor || focusLevel !== focusGoal) && session === connection && view === currentView) {
            const step = anchor ? direction : Math.sign(focusGoal - focusLevel);
            if (!await sendAction(step > 0 ? "v_inc_scan_focus_level" : "v_dec_scan_focus_level", 0, true)) {
                focusLevel = null;
                break;
            }
            if (session !== connection || view !== currentView) return;
            if (anchor) {
                if (!--anchor) focusLevel = direction > 0 ? 6 : 0;
            } else focusLevel += step;
            await new Promise(resolve => setTimeout(resolve, 160));
        }
    } finally {
        adjusting = false;
        if (session === connection && view === currentView) paintFocus(focusLevel, true);
    }
}
focusSlider.oninput = () => paintFocus(focusSlider.valueAsNumber, true);
focusSlider.onchange = () => moveFocus(focusSlider.valueAsNumber);
for (const button of scanner.querySelectorAll("[data-level]")) button.onclick = () => moveFocus(Number(button.dataset.level));

function drawGauge(gauge, label, value, detail) {
    const amount = Number.isFinite(value) && value >= 0 && value <= 1 ? value : null;
    gauge.querySelector("small").textContent = label;
    gauge.querySelector(".scan-progress").style.strokeDashoffset = 100 - (amount || 0) * 100;
    gauge.querySelector("strong").textContent = amount == null ? "—" : percent.format(amount);
    gauge.querySelector("span").textContent = detail;
}

const suitGauges = [
    ["Health", "actor/vitals/health/current", "#6ce8b2"],
    ["Oxygen", "actor/vitals/oxygen/current", "#69cfff"],
    ["Hunger", "actor/vitals/hunger/current", "#f3bc6b"],
    ["Thirst", "actor/vitals/thirst/current", "#69cfff"],
    ["Body temp", "actor/vitals/body-temperature/current", "#6ce8b2"],
    ["Temperature", "actor/environment/external-temperature", "#69cfff"],
    ["Radiation", "actor/environment/ambient-radiation-rate", "#f3bc6b"],
    ["Intoxication", "actor/vitals/intoxication-level", "#cdadff"],
];
const suitNumber = new Intl.NumberFormat(undefined, {maximumSignificantDigits: 4});
function renderVitals(data) {
    const host = byId("readings");
    const rows = new Map(data.groups.flatMap(group => group.readings).map(row => [row.path, row]));
    if (!host.classList.contains("vitals") || !host.childElementCount) {
        host.classList.add("vitals");
        host.replaceChildren(...suitGauges.map(([label, path, color]) => {
            const gauge = scanner.querySelector(".scan-gauge").cloneNode(true);
            gauge.style.setProperty("--ink", color);
            gauge.querySelector("small").textContent = label.toUpperCase();
            gauge.querySelector("span").textContent = "";
            return gauge;
        }));
    }
    suitGauges.forEach(([label, path], i) => {
        const gauge = host.children[i];
        const row = rows.get(path);
        const value = row?.state === "live" && Number.isFinite(row.value) ? row.value : null;
        const temperature = path.includes("temperature");
        const relative = !temperature && Number.isFinite(row?.fraction);
        // Scalar telemetry has no maximum. Use a power-of-ten scale and retain the raw reading.
        const scale = 10 ** Math.ceil(Math.log10(Math.max(1, Math.abs(value))));
        const fraction = value == null ? 0 : row.fraction ?? Math.abs(value) / scale;
        const arc = gauge.querySelector(".scan-progress");
        arc.style.strokeDashoffset = 100 * (1 - fraction);
        arc.style.transformOrigin = "center";
        arc.style.transform = value < 0 ? "scaleX(-1) rotate(-90deg)" : "rotate(-90deg)";
        gauge.querySelector("strong").textContent = value == null ? "—" : relative ? percent.format(fraction)
            : suitNumber.format(value) + (temperature ? "°" : "");
        gauge.title = value == null ? "No telemetry" : label + " " + value +
            (Number.isFinite(row.fraction) ? "" : " · Full ring " + scale);
    });
}

function renderScanner(data) {
    scanner.hidden = false;
    const mining = currentView.page === "mining";
    const industry = mining || currentView.page === "salvage";
    const title = industry ? (mining ? "Mining station" : "Salvage station") : "Scanner";
    scanner.setAttribute("aria-label", title);
    const rows = data.groups.find(group => group.title === title)?.readings || [];
    const read = label => rows.find(row => row.label === label && row.state === "live")?.value;
    const gauge = scanner.querySelector(".scan-gauge");
    scanner.classList.toggle("industry", industry);
    if (industry) {
        if (!scanner.querySelector(".power-gauge")) {
            const power = gauge.cloneNode(true);
            power.classList.add("power-gauge");
            gauge.after(power);
        }
        const label = mining ? "Laser power" : "Beam power";
        drawGauge(gauge, mining ? "TARGET CHARGE" : "SALVAGE PROGRESS", read(mining ? "Charge" : "Progress"),
                  read("Target") || "No contact data");
        drawGauge(scanner.querySelector(".power-gauge"), label.toUpperCase(), read(label), "");
        return;
    }
    drawGauge(gauge, "SCAN PROGRESS", read("Progress"), read("Target") || "No contact data");
    const controls = new Map(data.actions.flatMap(group => group.controls).map(control => [control.id, control]));
    for (const button of scanner.querySelectorAll("[data-scan]")) {
        const command = controls.get(button.dataset.scan);
        button.disabled = !command?.source;
        button.title = command?.reason || command?.label || "";
        button.onpointerdown = () => { button.started = performance.now(); button.session = connection; };
        button.onclick = event => {
            if (event.detail && button.session !== connection) return;
            const held = command.holdable && event.detail ? Math.round(performance.now() - button.started) : 0;
            sendAction(command.id, Math.min(60000, held || 0));
        };
    }
    if (focusSession !== connection) {
        focusSession = connection;
        focusLevel = null;
    }
    const disabled = !controls.get("v_inc_scan_focus_level")?.source || !controls.get("v_dec_scan_focus_level")?.source;
    scanner.querySelectorAll("[data-level], input").forEach(element => { element.disabled = disabled; });
    if (!adjusting && !focusSlider.matches(":active")) {
        const level = read("Focus");
        const live = Number.isInteger(level) && level >= 0 && level <= 6;
        if (live) focusLevel = level;
        paintFocus(focusLevel, !live);
    }
}

function renderTarget(data) {
    const host = byId("target");
    host.hidden = false;
    const values = new Map(data.groups.flatMap(group => group.readings)
        .filter(row => row.state === "live").map(row => [row.label, row.value]));
    function show(field, value) {
        const element = host.querySelector('[data-field="' + field + '"]');
        element.textContent = value ?? "—";
        element.title = element.textContent;
    }
    const weapons = data.collections.find(item => item.title === "Weapons");
    const rows = (weapons?.rows || []).map(row => Object.fromEntries(weapons.columns.map((key, i) => [key, row[i]])));
    const active = rows.filter(row => row.Selected === true);
    const preset = rows.filter(row => row["In preset"] === true);
    const selected = values.get("Selected weapon");
    const guns = selected ? rows.filter(row => row.Name === selected) : active.length ? active : preset.length ? preset : rows;
    const gun = guns.length === 1 ? guns[0] : null;
    const ammo = values.get("Shots remaining") ?? gun?.Ammo ?? values.get("Ammo count");
    const ready = guns.filter(row => row.Ready === true).length;
    const readiness = guns.length && guns.every(row => typeof row.Ready === "boolean");
    show("weapon", selected || gun?.Name || values.get("Weapon preset") || (guns.length ? "Weapon group" : "—"));
    show("ammoLabel", ammo != null ? (values.has("Shots remaining") ? "SHOTS LEFT" : "AMMO") : "READY");
    show("ammo", ammo != null ? format(ammo) : readiness ? ready + " / " + guns.length : "—");
    const distance = values.get("Range");
    const lock = values.get("Locked");
    const locked = [true, 1, "on", "locked", "true"].includes(lock);
    const contact = values.get("Selected target") || values.get("Target class");
    host.dataset.locked = locked;
    show("lock", locked ? "LOCKED" : lock != null ? "UNLOCKED" : "TARGET");
    show("name", contact || (distance != null || locked ? "Contact" : "No target data"));
    show("range", Number.isFinite(distance) ? (distance >= 1000 ? format(distance / 1000) + " km" : format(distance) + " m") : "—");
    show("status", [values.get("Target status"), values.get("Affiliation")].filter(Boolean).join(" · "));
    const level = value => typeof value === "number" && value >= 0 && value <= 1 ? percent.format(value) : format(value);
    const details = [];
    if (values.has("Target hull")) details.push("Hull " + level(values.get("Target hull")));
    if (values.has("Target shields")) details.push("Shields " + level(values.get("Target shields")));
    if (values.has("Closing speed")) details.push(format(values.get("Closing speed")) + " m/s");
    show("detail", details.join(" · "));
    show("subsystem", values.get("Subsystem"));
    show("condition", [values.get("Subsystem status"), values.has("Subsystem health") ? level(values.get("Subsystem health")) : ""].filter(Boolean).join(" · "));
}

function renderCounts(collection) {
    const element = card("Countermeasures", "counter-repeater");
    const list = node("dl", undefined, "counter-list");
    const ammo = collection.columns.indexOf("Ammo");
    const type = collection.columns.indexOf("Type");
    if (ammo >= 0) collection.rows.forEach((row, index) => {
        const item = node("div");
        item.dataset.empty = row[ammo] === 0;
        const name = String(row[type] || "Bank " + (index + 1)).replace(/^countermeasure[s]? (type )?/i, "");
        item.append(node("dt", name), node("dd", format(row[ammo])));
        list.append(item);
    });
    element.append(list.children.length ? list : node("p", "No counts reported", "muted"));
    return element;
}

function renderActionPanel(groups, switches) {
    const switchLayout = switches.map((group) => ({
        title: group.title,
        switches: group.switches.map(({position, lamp, ...control}) => control),
    }));
    renderChanged("actions", [...switchLayout, ...groups.map((group) => ({
        title: group.title,
        indicators: group.indicators,
        controls: group.controls.map(({lamp, ...control}) => ({...control, hasFeedback: lamp != null})),
    }))], renderActions);
    const states = new Map(groups.flatMap((group) => group.controls.map(({id, lamp}) => [id, lamp])));
    for (const button of byId("actions").querySelectorAll("[data-control-id]")) {
        const state = states.get(button.dataset.controlId);
        if (state && state !== button.dataset.lamp) {
            button.dataset.lamp = state;
            const native = button.classList.contains("annunciator-key");
            if (native || button.closest(".component-buttons")) {
                button.setAttribute("aria-pressed", state === "on" ? "true" : state === "off" ? "false" : "mixed");
            }
            const indicator = button.parentElement.querySelector(".deployment-lights");
            const gear = button.querySelector(".gear-state");
            if (gear) {
                gear.textContent = ({on: "Down", off: "Up", transit: "Transit"})[state] || "Unknown";
                button.setAttribute("aria-label", "Landing gear · " + gear.textContent);
            }
            if (indicator) updateDeploymentLights(indicator, state);
            else if (!native) button.querySelector(".lamp").src = "art/lamp-" + state + ".png";
        }
    }
    const detents = new Map(switches.flatMap((group) => group.switches.map((control) => [control.name, control])));
    for (const unit of byId("actions").querySelectorAll("[data-switch-name]")) {
        const control = detents.get(unit.dataset.switchName);
        if (control.position !== unit.dataset.position) {
            unit.dataset.position = control.position;
            unit.querySelector(".switch-face").src = "art/switch-" + control.preset + "-" + control.position + ".png";
            for (const button of unit.querySelectorAll("[data-slot]")) {
                button.setAttribute("aria-pressed", String(button.dataset.slot === control.position));
            }
        }
        unit.dataset.lamp = control.lamp;
    }
}

function renderChart(reading) {
    const element = card(reading.label, "chart");
    if (reading.image) {
        element.firstElementChild.classList.add("visually-hidden");
        const image = graphic(reading.image, "history");
        image.alt = reading.label + " over the last 60 seconds. " + readingValue(reading);
        element.append(image);
        const time = node("div", undefined, "history-time");
        time.append(node("span", "60 s ago"), node("span", "Now"));
        element.append(time);
    } else {
        const placeholder = node("p", "—", "muted");
        placeholder.title = readingValue(reading);
        placeholder.append(node("span", placeholder.title, "visually-hidden"));
        element.append(placeholder);
    }
    return element;
}

function message(text, isError) {
    const target = byId("feedback");
    target.dataset.error = isError;
    paragraph("feedback", text);
    clearTimeout(feedbackTimer);
    feedbackTimer = setTimeout(() => paragraph("feedback", ""), 4500);
}

async function sendAction(action, holdMs, quiet = false) {
    const view = currentView;
    try {
        const reply = await fetch("action", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({page: view.page, schema: view.schema, action, holdMs, session: connection}),
        });
        const data = await reply.json();
        if (!reply.ok) throw new Error(data.error || "The control could not be queued.");
        if (!quiet && view === currentView) message(data.message, false);
        return true;
    } catch (error) {
        if (view === currentView) message(error.message, true);
        return false;
    }
}

function renderModes(data) {
    const modes = data.actions.find(group => group.title === "IFCS modes")?.controls.slice() || [];
    if (currentView.page === "ifcs") {
        for (const reading of data.groups.find(group => group.title === "IFCS settings")?.readings || []) {
            if (["not-in-schema", "not-in-build", "disabled"].includes(reading.state)) continue;
            modes.push({id: reading.path, label: reading.label, annunciator: true,
                lamp: reading.lamp || "unknown", reason: "Status only"});
        }
    }
    renderActionPanel([{title: "IFCS modes", controls: modes}], []);
}

function renderComponent(data) {
    if (instrument) {
        unitButton.textContent = instrument.toUpperCase() + " · " + data.displayUnits[instrument];
        return;
    }
    connection = data.session;
    if (component === "scanner") renderScanner(data);
    else if (component === "target") renderTarget(data);
    else if (component === "shields") {
        const shields = byId("shields");
        shields.reinforce = connection ? command => sendAction(command, 0) : null;
        shields.unavailable = unavailable;
        shields.update(data.collections.find(item => item.title === "Shield faces"));
    } else if (component === "actions") {
        if (["combat", "ifcs"].includes(currentView.page)) return renderModes(data);
        const dynamic = data.actions.filter(group => ["Ship power", "IFCS modes", "Emotes", "Other game actions"].includes(group.title));
        if (!dynamic.length && !data.switches?.length) {
            dynamic.push({title: "Game actions", controls: []});
        }
        renderActionPanel(dynamic, data.switches || []);
    } else if (component === "limiters") renderLimiters(data.axes || []);
    else if (component === "charts") renderChanged(component, data.charts, renderChart);
    else if (component === "readings" && currentView.page === "environment") renderVitals(data);
    else if (component === "readings") {
        const extra = data.groups.slice(1);
        renderChanged(component, extra.length ? extra : [{title: "Build-specific telemetry", readings: []}], renderReadings);
    }
    else if (component === "countermeasure-counts") renderChanged(component, data.countermeasures ? [data.countermeasures] : [], renderCounts);
    else if (component === "collections") renderChanged(component, data.collections.filter(item => item.title !== "Shield faces"), renderCollection);
}

function showFallback(view) {
    view.pages = null;
    view.requestedOverlay = false;
    editorPage.hidden = true;
    editorPage.removeAttribute("src");
    panel.classList.remove("editable");
    navigation.hidden = false;
    resizePanel();
}

async function openEditorPage(data, view) {
    const id = data.overlayPages[view.page];
    const url = new URL("/", location.href);
    url.searchParams.set("page", id);
    url.searchParams.set("embedded", "1");
    url.searchParams.set("schema", view.schema);
    const response = await fetch("/api/session?page=" + encodeURIComponent(id), {cache: "no-store"});
    const info = await response.json();
    if (currentView !== view) return;
    if (info.page_id !== id) {
        // The web mount can be ready before an older profile finishes installing its stations.
        showFallback(view);
        return;
    }
    view.pages = data.overlayPages;
    editorPage.title = data.title;
    editorPage.style.aspectRatio = info.canvas_w + " / " + info.canvas_h;
    editorPage.src = url.href;
    editorPage.hidden = false;
    panel.classList.add("editable");
    navigation.hidden = true;
    resizePanel();
}

window.addEventListener("message", event => {
    if (!currentView?.pages || event.origin !== location.origin || event.source !== editorPage.contentWindow || !event.data?.gexPage) return;
    const station = Object.keys(currentView.pages || {}).find(key => currentView.pages[key] === event.data.gexPage);
    if (station) location.hash = station;
    else location.assign("/?page=" + encodeURIComponent(event.data.gexPage));
});

function render(data, view) {
    if (component) return renderComponent(data);
    if (!view.requestedOverlay && data.overlayPages?.[view.page]) {
        view.requestedOverlay = true;
        openEditorPage(data, view).catch(() => {
            if (currentView !== view) return;
            showFallback(view);
        });
    } else if (!data.overlayPages?.[view.page] && !editorPage.hidden) {
        showFallback(view);
    }
    schemaOptions(data, view.schema);
    renderNavigation(data.navigation, view.page);
    byId("title").textContent = data.title;
    const ship = byId("ship-name");
    if (data.vehicleImage) {
        if (ship.firstElementChild?.alt !== data.vehicle) {
            const display = graphic(data.vehicleImage, "ship-display");
            display.alt = display.title = data.vehicle;
            ship.replaceChildren(display);
            ship.hidden = false;
        }
    } else {
        paragraph("ship-name", data.vehicle || "");
    }
    byId("cockpit").dataset.page = view.page;
    byId("status").textContent = data.status;
    byId("status").dataset.live = Boolean(data.session);
    paragraph("cockpit-versions", `GEX ${data.gexVersion} · Cockpit panels v${data.panelVersion}`);
    paragraph("build", data.build);
    let notice = "";
    if (!data.schemaKnown) {
        notice = "Import telemetry schema " + data.revision + " in Telemetry Configuration to use this build.";
    } else if (data.runningRevision && data.runningRevision !== data.revision) {
        notice = "Viewing schema " + data.revision + " with game " + data.runningRevision +
            " running. Shared readings and actions are available.";
    } else if (data.revision) {
        notice = view.schema === "auto" && !data.runningRevision ? "Using profile schema " + data.revision + " until the build is detected." : "";
    }
    paragraph("notice", notice);
    if (!editorPage.hidden) return;
    connection = data.session;
    const compact = ["combat", "ifcs", "emotes", "scanning"].includes(view.page);
    byId("shields").hidden = view.page === "environment" || (compact && view.page !== "scanning");
    scanner.hidden = view.page !== "scanning";
    if (view.page === "scanning") renderScanner(data);
    byId("target").hidden = view.page !== "combat";
    if (view.page === "combat") renderTarget(data);
    renderLimiters(data.axes || []);
    renderChanged("countermeasure-counts", data.countermeasures ? [data.countermeasures] : [], renderCounts);
    renderChanged("readings", compact ? [] : data.groups, renderReadings);
    byId("shields").reinforce = connection ? command => sendAction(command, 0) : null;
    byId("shields").unavailable = unavailable;
    byId("shields").update(data.collections.find(item => item.title === "Shield faces"));
    renderChanged("collections", compact ? [] : data.collections.filter(item => item.title !== "Shield faces"), renderCollection);
    if (view.page === "scanning") renderActionPanel([], []);
    else if (view.page === "ifcs") renderModes(data);
    else renderActionPanel(data.actions, data.switches || []);
    renderChanged("charts", data.charts, renderChart);
}

function resizePanel() {
    if (component) return;
    const fit = fitOverride ?? landscape.matches;
    const fitEditor = fit && !editorPage.hidden;
    document.body.classList.toggle("fit-editor", fitEditor);
    document.body.style.paddingBottom = fitEditor ? "" : footer.getBoundingClientRect().height + "px";
    fitButton.setAttribute("aria-pressed", String(fit));
    panelViewport.dataset.fit = String(fit);
    if (!fit || fitEditor) {
        panel.style.transform = "";
        panelViewport.style.height = "";
        return;
    }
    // The fallback HTML view has no embedded canvas to perform its own scaling.
    const height = parseFloat(getComputedStyle(panel).height);
    const top = panelViewport.getBoundingClientRect().top + window.scrollY;
    const available = Math.floor(footer.getBoundingClientRect().top - top);
    const scale = available > 0 ? Math.min(1, available / height) : 1;
    panel.style.transform = `scale(${scale})`;
    panelViewport.style.height = Math.ceil(height * scale) + "px";
}

fitButton.addEventListener("click", () => {
    fitOverride = fitButton.getAttribute("aria-pressed") !== "true";
    resizePanel();
    if (fitOverride) window.scrollTo(0, 0);
});

function fullscreenActive() {
    return Boolean(document.fullscreenElement || document.webkitFullscreenElement);
}

fullscreenButton.disabled = !enterFullscreen || !exitFullscreen ||
    (document.fullscreenEnabled ?? document.webkitFullscreenEnabled) === false;
if (fullscreenButton.disabled) fullscreenButton.title = "Fullscreen is unavailable in this browser";
fullscreenButton.addEventListener("click", async () => {
    try {
        if (fullscreenActive()) await exitFullscreen.call(document);
        else await enterFullscreen.call(document.documentElement);
    } catch {
        message("The browser could not change fullscreen mode.", true);
    }
});

function fullscreenChanged() {
    fullscreenButton.setAttribute("aria-pressed", String(fullscreenActive()));
    resizePanel();
}

document.addEventListener("fullscreenchange", fullscreenChanged);
document.addEventListener("webkitfullscreenchange", fullscreenChanged);
window.addEventListener("resize", resizePanel);
const panelResizeObserver = new ResizeObserver(() => requestAnimationFrame(resizePanel));
for (const element of [panel, navigation, footer]) {
    panelResizeObserver.observe(element);
}

// Share a single live snapshot across the components hosted by the editor page.
function embeddedSnapshot(view) {
    if (!component || window.parent === window) return null;
    try {
        const host = window.parent.parent;
        if (host !== window.parent && host.location.origin === location.origin) {
            const cached = host.cockpitSnapshot;
            if (cached?.page === view.page && cached.schema === view.schema && Date.now() - cached.at < 2500) {
                return cached.data;
            }
        }
    } catch {
        // Standalone browser embeds may have an unrelated cross-origin parent.
    }
    return null;
}

async function poll(view) {
    const started = performance.now();
    request = new AbortController();
    const signal = request.signal;
    const timeout = setTimeout(() => request?.signal === signal && request.abort(), 5000);
    let receivedState = false;
    try {
        if (component === "limiters") {
            const reply = await fetch("axes/" + view.page, {cache: "no-store", signal});
            if (!reply.ok) throw new Error("Limiter feedback unavailable.");
            const data = await reply.json();
            receivedState = true;
            if (view === currentView) renderComponent(data);
            return;
        }
        const cached = embeddedSnapshot(view);
        if (cached) {
            receivedState = true;
            render(cached, view);
            return;
        }
        const reply = await fetch("state/" + view.page + "/" + view.schema, {cache: "no-store", signal});
        if (view !== currentView) return;
        if (reply.status === 404) {
            const url = new URL(location.href);
            if (view.schema !== "auto") url.searchParams.delete("schema");
            else if (view.page !== "main") url.hash = "main";
            else throw new Error("Cockpit configuration is unavailable.");
            history.replaceState(null, "", url);
            switchView();
            return;
        }
        if (!reply.ok) throw new Error("Cockpit connection unavailable.");
        const data = await reply.json();
        if (view === currentView) {
            receivedState = true;
            if (!component) window.cockpitSnapshot = {page: view.page, schema: view.schema, at: Date.now(), data};
            render(data, view);
        }
    } catch {
        if (view === currentView) {
            window.cockpitSnapshot = null;
            if (!component && !editorPage.hasAttribute("src") && !editorPage.hidden) showFallback(view);
            connection = null;
            byId("target").hidden = true;
            scanner.hidden = true;
            focusSession = null;
            byId("shields").update(null);
            byId("status").dataset.live = "false";
            byId("status").textContent = receivedState
                ? "Panel display error. Retrying…"
                : "GEX disconnected. Reconnecting…";
            paragraph("ship-name", "");
            renderLimiters([]);
            for (const id of ["readings", "collections", "actions", "countermeasure-counts"]) byId(id).replaceChildren();
            sections.clear();
            numericDisplays.clear();
            byId("charts").replaceChildren();
        }
    } finally {
        clearTimeout(timeout);
        const fast = component === "limiters" && connection && !document.hidden;
        const interval = fast ? 100 : 1000;
        if (view === currentView) refreshTimer = setTimeout(() => poll(view), Math.max(fast ? 50 : 250, interval - (performance.now() - started)));
    }
}

function switchView() {
    window.cockpitSnapshot = null;
    // Reuse the same editor frame across stations. Only a missing editor
    // session should bring the standalone navigation and header back.
    if (!editorPage.hidden) editorPage.removeAttribute("src");
    else if (!component) resizePanel();
    currentView = {page: activePage(), schema: selectedSchema()};
    document.body.dataset.station = currentView.page;
    scanner.hidden = true;
    focusSession = null;
    byId("target").hidden = true;
    clearTimeout(refreshTimer);
    request?.abort();
    sections.clear();
    numericDisplays.clear();
    connection = null;
    byId("shields").update(null);
    paragraph("notice", "");
    paragraph("ship-name", "");
    paragraph("feedback", "");
    renderLimiters([]);
    for (const id of ["readings", "collections", "actions", "countermeasure-counts"]) byId(id).replaceChildren();
    byId("charts").replaceChildren();
    poll(currentView);
}

schemaPicker.addEventListener("change", () => {
    const url = new URL(location.href);
    if (schemaPicker.value === "auto") url.searchParams.delete("schema");
    else url.searchParams.set("schema", schemaPicker.value);
    history.replaceState(null, "", url);
    switchView();
});
window.addEventListener("hashchange", switchView);
switchView();

