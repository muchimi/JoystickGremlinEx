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

(() => {
function node(tag, text, className) {
    const element = document.createElement(tag);
    if (text !== undefined) element.textContent = text;
    if (className) element.className = className;
    return element;
}

// Keep touch targets mounted across telemetry ticks. The host supplies the action handler.
const options = new URL(location.href).searchParams;
const smooth = options.get("smooth") !== "0";
const whole = options.get("whole") !== "0";

function showCharge(value, ratio, meter, button) {
    // Use the unrounded position for both the arc and fill. Only the legend rounds.
    value.readout ??= new GexReadout(value, percent => {
        value.textContent = percent === null ? "—" : percent.toFixed(whole ? 0 : 1) + "%";
        if (meter) meter.style.strokeDashoffset = 100 - (percent ?? 0);
        if (button) button.style.setProperty("--charge", (percent ?? 0) + "%");
    }, {smooth, scale: 12, tolerance: .005});
    value.readout.set(ratio === null ? null : ratio * 100);
}

class ShipShields extends HTMLElement {
    showTap(button) {
        // Acknowledge the tap independently of charge changes and network latency.
        const highlight = element => {
            clearTimeout(element.tapTimer);
            element.classList.add("shield-tapped");
            element.tapTimer = setTimeout(() => element.classList.remove("shield-tapped"), 350);
        };
        const balance = button === this.center;
        if (balance) highlight(this.center);
        for (const target of this.targets) {
            if (!balance && target.button !== button) continue;
            highlight(target.button);
            highlight(target.arc);
        }
    }

    bindCommand(button) {
        button.addEventListener("click", async () => {
            if (!button.dataset.reinforce || button.pending || !this.reinforce) return;
            this.showTap(button);
            button.pending = button.disabled = true;
            try {
                await this.reinforce(button.dataset.reinforce);
            } finally {
                button.pending = false;
                button.disabled = !button.dataset.reinforce || !this.reinforce;
            }
        });
    }

    update(collection) {
        const faces = collection?.faces || [];
        const layout = collection ? JSON.stringify([collection.state, faces.map(face => face.label)]) : null;
        if (this.layout !== layout) {
            this.layout = layout;
            this.replaceChildren();
            this.targets = [];
            if (collection) this.build(collection.state, faces);
        }
        if (!collection) return;
        const levelOf = ratio => ratio === null ? "unknown" : ratio <= .15 ? "critical" : ratio <= .30 ? "low" : "normal";
        const hull = Number.isFinite(collection.hull) ? collection.hull : null;
        this.center.dataset.level = levelOf(hull);
        this.center.dataset.reinforce = collection.balance || "";
        this.center.disabled = !collection.balance || !this.reinforce || this.center.pending;
        this.center.title = collection.balance ? "Balance shields" : "Ship";
        this.center.setAttribute("aria-label", this.center.title);
        for (const {key, gauge, meter, value} of this.gauges) {
            gauge.hidden = key !== "hull" && !(key in collection);
            const ratio = Number.isFinite(collection[key]) ? Math.max(0, Math.min(1, collection[key])) : null;
            gauge.dataset.level = levelOf(ratio);
            showCharge(value, ratio, meter);
        }
        this.targets.forEach(({button, value, arc}, i) => {
            const face = faces[i];
            const ratio = Number.isFinite(face.value) ? Math.min(1, Math.max(0, face.value)) : null;
            const level = levelOf(ratio);
            showCharge(value, ratio, arc?.querySelector(".charge"), button);
            button.dataset.level = level;
            button.dataset.reinforce = face.command || "";
            button.disabled = !face.command || !this.reinforce || button.pending;
            const label = face.label + " shield health · " + (ratio === null ? "—" : (ratio * 100).toFixed(whole ? 0 : 1) + "%");
            button.title = face.command ? "Reinforce " + label : label + (face.reason ? " · " + face.reason : "");
            button.setAttribute("aria-label", button.title);
            if (arc) {
                arc.dataset.level = level;
                arc.classList.toggle("enabled", !button.disabled);
                const target = this.targets[i];
                if (target.ratio !== ratio) {
                    const delta = (ratio || 0) - (target.ratio || 0);
                    target.ratio = ratio;
                    if (delta && ratio !== null && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
                        // Restart only this face. Identical telemetry never restarts the pulse.
                        if (target.pulse?.playState === "running" && target.gaining === (delta > 0)) return;
                        target.gaining = delta > 0;
                        target.pulse?.cancel();
                        target.pulse = arc.querySelector(".pulse").animate([
                            {opacity: .58, strokeWidth: "8px", stroke: delta < 0 ? "#ff705a" : "white"},
                            {opacity: 0, strokeWidth: "26px", stroke: "var(--signal)"}
                        ], {duration: 630, easing: "ease-out"});
                    }
                }
            }
        });
        if (this.hint?.isConnected && faces.length > 1) {
            this.hint.textContent = collection.balance ? "Tap face to reinforce · tap ship to balance" :
                faces.some(face => face.command) ? "Tap a shield to reinforce" :
                faces.find(face => face.reason)?.reason || "Directional controls unavailable";
        }
    }

    build(state, faces) {
        const section = node("section", undefined, "card shield-display");
        section.append(node("h3", "Shield health"));
        const dial = node("div", undefined, "shield-dial");
        const svg = tag => document.createElementNS("http://www.w3.org/2000/svg", tag);
        const ring = svg("svg");
        ring.setAttribute("viewBox", "0 0 320 320");
        ring.setAttribute("aria-hidden", "true");
        const ship = node("img", undefined, "ship-schematic");
        ship.src = this.getAttribute("ship-src") || "art/ship-schematic.png";
        ship.alt = "";
        ship.draggable = false;
        this.center = node("button", undefined, "hull-target");
        this.center.type = "button";
        this.bindCommand(this.center);
        dial.append(ship, ring, this.center);
        this.gauges = [
            ["hydrogen", "Hydrogen"], ["quantum", "Quantum"], ["boost", "Boost"],
            ["hull", "Hull"], ["vehicleHealth", "Vehicle"]
        ].map(([key, label]) => {
            const gauge = node("div", undefined, "health-gauge");
            gauge.dataset.reading = key;
            const graphic = svg("svg");
            graphic.setAttribute("viewBox", "0 0 100 100");
            graphic.setAttribute("aria-hidden", "true");
            const meter = svg("circle");
            for (const [name, attr] of Object.entries({cx: 50, cy: 50, r: 44, pathLength: 100,
                    transform: "rotate(-90 50 50)"})) meter.setAttribute(name, attr);
            const track = meter.cloneNode();
            track.setAttribute("class", "track");
            meter.setAttribute("class", "charge");
            graphic.append(track, meter);
            const value = node("strong");
            gauge.append(graphic, node("span", label), value);
            dial.append(gauge);
            return {key, gauge, meter, value};
        });
        const extra = node("div", undefined, "shield-extra");
        const count = faces.length;
        const angles = {Bubble: -90, Front: -90, Aft: 90, Port: 180, Starboard: 0};
        for (const face of faces) {
            const button = node("button", undefined, "shield-face");
            button.type = "button";
            button.dataset.face = face.label;
            const value = node("strong");
            button.append(node("span", face.label === "Starboard" ? "Stbd" : face.label), value);
            this.bindCommand(button);
            let arc;
            if (Object.hasOwn(angles, face.label)) {
                const angle = angles[face.label];
                const span = count === 1 ? 360 : count === 2 ? 176 : 86;
                const radius = 132;
                const point = degrees => {
                    const radians = degrees * Math.PI / 180;
                    return [160 + radius * Math.cos(radians), 160 + radius * Math.sin(radians)].join(" ");
                };
                const arcTo = " A " + radius + " " + radius + " 0 0 1 ";
                const path = "M " + point(angle - span / 2) + arcTo + point(angle) + arcTo + point(angle + span / 2);
                arc = svg("g");
                for (const layer of ["track", "charge", "pulse", "hit"]) {
                    const stroke = svg("path");
                    stroke.setAttribute("d", path);
                    stroke.setAttribute("pathLength", "100");
                    stroke.setAttribute("class", layer);
                    arc.append(stroke);
                }
                arc.addEventListener("click", () => button.click());
                ring.append(arc);
                dial.append(button);
            } else {
                // Dorsal and ventral faces have no unambiguous arc on a plan view.
                // Mount a linear SVG meter inside the existing full-size button.
                const meter = svg("svg");
                meter.setAttribute("viewBox", "0 0 100 12");
                meter.setAttribute("preserveAspectRatio", "none");
                meter.setAttribute("aria-hidden", "true");
                arc = svg("g");
                for (const layer of ["track", "charge", "pulse"]) {
                    const line = svg("path");
                    line.setAttribute("d", "M0 6H100");
                    line.setAttribute("pathLength", "100");
                    line.setAttribute("class", layer);
                    arc.append(line);
                }
                meter.append(arc);
                button.append(meter);
                extra.append(button);
            }
            this.targets.push({button, value, arc});
        }
        this.hint = node("p", count ? "Single bubble shield" : this.unavailable?.[state] || "No shield data", "muted");
        section.append(dial, extra, this.hint);
        this.append(section);
    }
}
customElements.define("sc-shields", ShipShields);
})();
