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
class ShipShields extends HTMLElement {
    update(collection) {
        const faces = collection?.faces || [];
        const layout = collection ? JSON.stringify([collection.state, faces.map(face => face.label)]) : null;
        if (this.layout !== layout) {
            this.layout = layout;
            this.replaceChildren();
            this.targets = [];
            if (collection) this.build(collection.state, faces);
        }
        this.targets.forEach(({button, value, arc}, i) => {
            const face = faces[i];
            const ratio = Number.isFinite(face.value) ? Math.min(1, Math.max(0, face.value)) : null;
            const level = ratio === null ? "unknown" : ratio <= .15 ? "critical" : ratio <= .30 ? "low" : "normal";
            value.textContent = ratio === null ? "—" : Math.round(ratio * 100) + "%";
            button.dataset.level = level;
            button.dataset.reinforce = face.command || "";
            button.disabled = !face.command || !this.reinforce || button.pending;
            const label = face.label + " shield · " + value.textContent;
            button.title = face.command ? "Reinforce " + label : label + (face.reason ? " · " + face.reason : "");
            button.setAttribute("aria-label", button.title);
            button.style.setProperty("--charge", (ratio || 0) * 100 + "%");
            if (arc) {
                arc.dataset.level = level;
                arc.classList.toggle("enabled", !button.disabled);
                arc.querySelector(".charge").setAttribute("stroke-dasharray", (ratio || 0) * 100 + " 100");
            }
        });
        if (this.hint?.isConnected && faces.length > 1) {
            this.hint.textContent = faces.some(face => face.command) ? "Tap a shield to reinforce" :
                faces.find(face => face.reason)?.reason || "Directional controls unavailable";
        }
    }

    build(state, faces) {
        const section = node("section", undefined, "card shield-display");
        section.append(node("h3", "Shields"));
        const dial = node("div", undefined, "shield-dial");
        const svg = tag => document.createElementNS("http://www.w3.org/2000/svg", tag);
        const ring = svg("svg");
        ring.setAttribute("viewBox", "0 0 320 320");
        ring.setAttribute("aria-hidden", "true");
        const ship = node("img", undefined, "ship-schematic");
        ship.src = this.getAttribute("ship-src") || "art/ship-schematic.png";
        ship.alt = "";
        ship.draggable = false;
        dial.append(ship, ring);
        const extra = node("div", undefined, "shield-extra");
        const count = faces.length;
        const angles = {Bubble: -90, Front: -90, Aft: 90, Port: 180, Starboard: 0};
        for (const face of faces) {
            const button = node("button", undefined, "shield-face");
            button.type = "button";
            button.dataset.face = face.label;
            const value = node("strong");
            button.append(node("span", face.label === "Starboard" ? "Stbd" : face.label), value);
            button.addEventListener("click", async () => {
                if (!button.dataset.reinforce || button.pending || !this.reinforce) return;
                button.pending = button.disabled = true;
                try {
                    await this.reinforce(button.dataset.reinforce);
                } finally {
                    button.pending = false;
                    button.disabled = !button.dataset.reinforce || !this.reinforce;
                }
            });
            let arc;
            if (Object.hasOwn(angles, face.label)) {
                const angle = angles[face.label];
                const span = count === 1 ? 360 : count === 2 ? 176 : 86;
                const point = degrees => {
                    const radians = degrees * Math.PI / 180;
                    return [160 + 112 * Math.cos(radians), 160 + 112 * Math.sin(radians)].join(" ");
                };
                const path = "M " + point(angle - span / 2) + " A 112 112 0 0 1 " + point(angle) +
                    " A 112 112 0 0 1 " + point(angle + span / 2);
                arc = svg("g");
                for (const layer of ["track", "charge", "hit"]) {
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
