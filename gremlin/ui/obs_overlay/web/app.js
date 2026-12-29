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



(() => {
  "use strict";

  const FIT_MODES = ["contain", "cover", "stretch"];
  const FRAME_MS = 33;
  const HOLD_MS = 1000;
  const HOLD_MOVE_PX = 12;
  const isMobile =
    window.matchMedia("(pointer: coarse)").matches ||
    /iPhone|iPad|iPod|Android/i.test(navigator.userAgent || "");

  const stage = document.getElementById("stage");
  const frameEl = document.getElementById("frame");
  const hitEl = document.getElementById("hit");
  const embedded = document.body.classList.contains("embedded");
  let webLayer = null;
  let pageStyle = null;
  let pageAbort = null;
  let refreshOnRecovery = false;

  let controlStates = [];
  let controlElements = [];
  let readouts = [];
  let samples = [];

  function updateReadouts(values) {
    samples = values;
    if (values.length === readouts.length) readouts.forEach((dial, index) => dial.set(values[index]));
  }

  function mountCounter(box, item) {
    Object.assign(box.style, {display: "flex", flexDirection: item.horizontal ? "row" : "column",
      boxSizing: "border-box", padding: "4px 6px", textAlign: "center", opacity: item.opacity,
      fontFamily: item.font || "Segoe UI, sans-serif", backgroundColor: item.background,
      border: item.borderWidth + "px solid " + item.border, borderRadius: item.radius + "px"});
    const rows = item.rows.map(([color, caption]) => {
      const cell = document.createElement("div");
      Object.assign(cell.style, {flex: "1", minWidth: "0", minHeight: "0", color,
        display: "flex", flexDirection: "column", justifyContent: "center", overflow: "hidden"});
      if (caption) {
        const title = document.createElement("div");
        title.textContent = caption;
        Object.assign(title.style, {color: item.captionColor || color, fontSize: item.captionSize + "px"});
        cell.append(title);
      }
      const text = document.createElement("div");
      text.style.fontSize = item.size + "px";
      text.style.fontVariantNumeric = "tabular-nums";
      cell.append(text);
      box.append(cell);
      let units, dial;
      return ([value, prefix, suffix, precision]) => {
        const key = JSON.stringify([prefix, suffix, precision]);
        if (key !== units) {
          units = key;
          // A unit switch is a new scale, not a movement between samples.
          if (dial) dial.set(null);
          dial = new GexReadout(text, v => {
            text.textContent = Number.isFinite(v)
              ? prefix + Number(v.toFixed(precision)) + suffix : v;
          }, item);
        }
        dial.set(value);
      };
    });
    readouts[item.counter] = {set(values) {
      if (Array.isArray(values)) values.forEach((row, i) => rows[i]?.(row));
    }};
  }

  function mountReadout(box, item) {
    const {glyphs, segments} = session.segment_geometry[item.layout];
    const canvas = document.createElement("canvas");
    const side = Math.min(item.w, item.h);
    const scale = Math.min(2, 4096 / Math.max(item.w, item.h));
    canvas.width = Math.ceil(item.w * scale);
    canvas.height = Math.ceil(item.h * scale);
    canvas.style.cssText = "width:100%;height:100%;display:block";
    Object.assign(box.style, {background: item.background, opacity: item.opacity,
      borderRadius: side * .1 + "px", boxShadow: "inset 0 0 0 " + side * .075 + "px #303638"});
    box.append(canvas);
    const ctx = canvas.getContext("2d");
    const h = Math.min(item.h - side * .334, (item.w - side * .334) / (item.count * .66));
    const w = h * .66;
    ctx.scale(scale, scale);
    const shapes = Object.entries(segments).map(([key, points]) => {
      const path = new Path2D();
      for (const [x, y] of points) path.lineTo(x, y);
      path.closePath();
      return [key, path];
    });
    let last;
    function draw(value) {
      let text = value;
      if (Number.isFinite(value)) {
        const precision = item.whole ? 0 : item.decimals;
        const fixed = Math.abs(value).toFixed(precision < 0 ? 3 : precision);
        const [integer, fraction] = fixed.split(".");
        const digits = precision < 0 ? fraction?.replace(/0+$/, "") : fraction;
        text = (value < 0 ? "-" : "") + integer.padStart(item.digits, "0") + (digits ? "." + digits : "");
      }
      if (text === last) return;
      last = text;
      ctx.clearRect(0, 0, item.w, item.h);
      if (text == null) return;
      const numeric = /^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$/.test(text);
      const cells = String(text).toUpperCase().match(/[^.]\.?|\./g) || [];
      if (numeric && cells.length > item.count) cells.fill("-");
      ctx.save();
      ctx.translate((item.w - w * item.count) / 2, (item.h - h) / 2);
      ctx.scale(w, h);
      ctx.fillStyle = item.color;
      for (let i = 0; i < item.count; i++) {
        const cell = cells[i - (numeric ? Math.max(0, item.count - cells.length) : 0)] || "";
        const lit = glyphs[cell[0]] || "";
        for (const [key, shape] of shapes) {
          ctx.globalAlpha = lit.includes(key) ? 1 : text ? .09 : .2;
          ctx.fill(shape);
        }
        ctx.globalAlpha = cell.endsWith(".") ? 1 : text ? .09 : .2;
        ctx.beginPath();
        ctx.ellipse(.935, .897, .045, .029, 0, 0, 2 * Math.PI);
        ctx.fill();
        ctx.translate(1, 0);
      }
      ctx.restore();
    }
    readouts[item.readout] = new GexReadout(box, draw, {...item,
      tolerance: item.whole ? .01 : 10 ** -(item.decimals < 0 ? 4 : item.decimals + 1)});
  }

  function mountControl(box, item) {
    const side = Math.min(item.w, item.h);
    box.classList.add("gex-control");
    box.dataset.motion = item.motion;
    function artwork(parent, digest, radius, motion) {
      const image = document.createElement("img");
      image.alt = "";
      image.draggable = false;
      image.src = pageEndpoint("/api/widget.svg?v=" + digest);
      if (radius) image.style.clipPath = "circle(" + (radius * side) + "px)";
      if (motion) image.className = motion;
      parent.append(image);
      return image;
    }
    const frames = item.frames.map(digest => {
      const frame = document.createElement("div");
      frame.className = "control-pose";
      box.append(frame);
      const whole = item.motion === "paddle" || item.motion === "encoder";
      artwork(frame, digest, null, whole ? "shaft" : "");
      // Concentric crops leave the legends, mounting rim and push cap fixed.
      item.radii.forEach((radius, index) => {
        const motion = !index ? "shaft" : index === 1 && item.radii.length === 3 ? "inner-shaft" : "";
        artwork(frame, digest, radius, motion);
      });
      return frame;
    });
    const thumb = item.thumb && artwork(box, item.thumb, null, "control-thumb");
    if (item.caption) artwork(box, item.caption);
    controlElements[item.control] = {box, item, frames, thumb};
  }

  function updateControls(states) {
    controlStates = states;
    controlElements.forEach(control => {
      const {box, item, frames, thumb} = control;
      const state = states[item.control];
      if (!state) return;
      const [index, angle, inner, disabled] = state;
      const prior = control.last;
      if (prior && state.every((n, i) => n === prior[i])) return;
      control.last = state;
      box.style.opacity = disabled ? ".45" : "1";
      // A detent across north should travel 15 degrees, not unwind a full turn.
      const turn = (previous, next) => previous === undefined || !["rotate", "encoder"].includes(item.motion)
        ? next : previous + ((next - previous + 180) % 360 + 360) % 360 - 180;
      control.angle = turn(control.angle, angle);
      control.inner = turn(control.inner, inner);
      box.style.setProperty("--angle", control.angle + "deg");
      box.style.setProperty("--inner-angle", control.inner + "deg");
      if (!prior || prior[0] !== index) {
        frames.forEach((frame, n) => frame.classList.toggle("active", index === n));
        if (thumb) {
          const distance = index ? Math.abs(item.w - item.h) : 0;
          thumb.style.transform = (item.horizontal ? "translateX(" : "translateY(") + distance + "px)";
        }
        if (prior && !window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
          const direction = item.motion === "wheel"
            ? Math.sign(((angle - prior[1] + 540) % 360) - 180) : Math.sign(index - prior[0]);
          const axis = item.horizontal ? "Y" : "X";
          const start = {
            rock: "perspective(350px) rotate" + axis + "(" + (direction * 19) + "deg)",
            press: "scale(" + (direction > 0 ? 1.035 : .94) + ")",
            wheel: (item.horizontal ? "translateX(" : "translateY(") + (direction * 4) + "%)",
          }[item.motion];
          if (start) frames[index].animate([{transform: start}, {transform: "none"}],
            {duration: 110, easing: "ease-out"});
        }
      }
      if (!prior) requestAnimationFrame(() => box.classList.add("ready"));
    });
  }

  let lampStates = "";
  let lampElements = [];
  function updateLamps(states) {
    if (states === lampStates) return;
    lampStates = states;
    lampElements.forEach((box, index) => {
      const state = states.slice(index * 7, index * 7 + 7);
      if (state.length !== 7 || box.dataset.state === state) return;
      box.dataset.state = state;
      const flags = parseInt(state[0], 16);
      box.classList.toggle("flashing", Boolean(flags & 8));
      box.classList.toggle("depressed", Boolean(flags & 1));
      box.classList.toggle("lit", Boolean(flags & 2));
      box.classList.toggle("disabled", Boolean(flags & 4));
      // Keep the last lit tint while the diffuser fades out on release.
      const tint = "#" + state.slice(1);
      if (flags & 10) box.style.setProperty("--lamp", tint);
      const dim = (flags & 8) && tint === box.dataset.offColor;
      box.style.setProperty("--off-lens", dim ? box.dataset.dimColor : box.dataset.offColor);
    });
  }

  function mountLamp(box, item) {
    lampElements[item.lamp] = box;
    box.classList.add("gex-annunciator");
    box.classList.toggle("round", item.circular);
    box.dataset.lens = item.effect;
    const side = Math.min(item.w, item.h);
    box.style.setProperty("--ring", side * .055 + "px");
    box.style.setProperty("--bezel", item.bezel);
    box.style.setProperty("--off-lens", item.off_color);
    box.dataset.offColor = item.off_color;
    box.dataset.dimColor = item.dim_color || item.off_color;
    box.style.setProperty("--flash-period", (1 / item.flash_hz) + "s");
    box.style.opacity = item.opacity;
    box.style.padding = (Math.min(item.w, item.h) * .075) + "px";
    const lens = document.createElement("div");
    lens.className = "lamp-lens";
    const urls = [item.legend_url, "/annunciator-cover.svg"];
    if (item.windows.length) {
      box.classList.add("windowed");
      const ns = "http://www.w3.org/2000/svg";
      const svg = document.createElementNS(ns, "svg");
      svg.setAttribute("viewBox", [0, 0, item.w - side * .15, item.h - side * .15].join(" "));
      for (const [x, y, width, height] of item.windows) {
        const rect = document.createElementNS(ns, "rect");
        const rx = item.effect === "stacked" ? height / 2 : side * .02;
        for (const [key, value] of Object.entries({x, y, width, height, rx})) rect.setAttribute(key, value);
        svg.append(rect);
      }
      lens.append(svg);
    } else if (item.effect === "edge") {
      const center = document.createElement("div");
      center.className = "lamp-center";
      lens.append(center);
    } else {
      const diffuser = document.createElement("img");
      diffuser.className = "lamp-diffuser";
      diffuser.alt = "";
      diffuser.draggable = false;
      diffuser.src = item.effect === "led" ? "/annunciator-led.svg" :
        item.effect === "diffuse" ? "/annunciator-diffuse.svg" : "/annunciator-lit.svg";
      lens.append(diffuser);
    }
    for (const src of urls) {
      const image = document.createElement("img");
      image.alt = "";
      image.draggable = false;
      image.src = src;
      lens.append(image);
    }
    box.append(lens);
  }

  let layerVersions = [];
  function updateLayers(versions) {
    layerVersions = versions;
    for (const image of webLayer?.querySelectorAll("img[data-layer]") || []) {
      const index = image.dataset.layer;
      const version = String(versions[index] || 0);
      if (image.dataset.version === version) continue;
      image.dataset.version = version;
      image.onerror = () => { delete image.dataset.version; };
      image.src = pageEndpoint("/api/layer.png?layer=" + index + "&v=" + version);
    }
  }

  function mountWebLayer() {
    if (webLayer || !(session.components || session.web_js || session.web_css)) return;
    webLayer = document.createElement("div");
    webLayer.id = "gex-components";
    Object.assign(webLayer.style, {position: "absolute", pointerEvents: "none", transformOrigin: "top left",
      width: canvasW + "px", height: canvasH + "px"});
    hitEl.after(webLayer);
    const components = [];
    const clocks = [];
    const cockpit = session.pages?.find(page => page.name === "Star Citizen Cockpit" && page.href);
    for (const item of session.components || []) {
      if (item.layer !== undefined) {
        const image = document.createElement("img");
        image.alt = "";
        image.dataset.layer = item.layer;
        Object.assign(image.style, {position: "absolute", pointerEvents: "none", zIndex: item.z,
          left: item.x + "px", top: item.y + "px", width: item.w + "px", height: item.h + "px"});
        webLayer.append(image);
        continue;
      }
      const box = document.createElement("div");
      box.dataset.component = item.component;
      box.dataset.widget = item.id;
      Object.assign(box.style, {position: "absolute", overflow: "hidden",
        left: item.x + "px", top: item.y + "px", width: item.w + "px", height: item.h + "px",
        transform: "rotate(" + item.rotation + "deg)", zIndex: item.z});
      const match = /^sc:([a-z]+):(shields|target|scanner|actions|limiters|charts|collections|countermeasure-counts|readings|speed-units|altitude-units)$/.exec(item.component);
      let src = "";
      if (item.counter !== undefined) mountCounter(box, item);
      else if (item.readout !== undefined) mountReadout(box, item);
      else if (item.control !== undefined) mountControl(box, item);
      else if (item.lamp !== undefined) mountLamp(box, item);
      else if (item.svg_url) {
        // Keep artwork in image context, isolated from the panel DOM and scripts.
        const image = document.createElement("img");
        image.alt = item.label || "";
        image.draggable = false;
        image.style.pointerEvents = "none";
        Object.assign(image.style, {display: "block", width: "100%", height: "100%",
          objectFit: item.keep_aspect ? "contain" : "fill", opacity: item.opacity});
        image.src = item.svg_url;
        box.append(image);
      } else if (item.component === "sc-shields-demo") src = "/sc-shields-demo.html";
      if (item.control === undefined && item.lamp === undefined && !item.svg_url && match && cockpit) {
        const url = new URL(cockpit.href, location.origin);
        url.hash = match[1];
        url.searchParams.set("component", match[2]);
        url.searchParams.set("schema", new URL(location.href).searchParams.get("schema") || "auto");
        src = url.href;
      }
      if (item.component === "gex-clock") {
        box.style.cssText += ";display:grid;place-items:center;background:#101e29;color:#80e1d6;font:24px Consolas,monospace";
        clocks.push(box);
      } else if (match && !cockpit) {
        box.style.cssText += ";display:grid;place-items:center;background:#132635;color:#83d6d3;text-align:center";
        box.textContent = "Star Citizen cockpit unavailable";
      }
      if (src && item.smooth !== undefined) {
        const url = new URL(src, location.origin);
        url.searchParams.set("smooth", item.smooth ? "1" : "0");
        url.searchParams.set("whole", item.whole ? "1" : "0");
        src = url.href;
      }
      if (src) {
        box.style.pointerEvents = "auto";
        const view = document.createElement("iframe");
        view.title = item.label || item.component;
        view.src = src;
        view.style.cssText = "display:block;border:0;width:100%;height:100%";
        box.append(view);
      }
      webLayer.append(box);
      components.push({...item, element: box});
    }
    updateLayers(layerVersions);
    updateControls(controlStates);
    updateReadouts(samples);
    const initialLamps = lampStates;
    lampStates = "";
    updateLamps(initialLamps);
    pageAbort = new AbortController();
    if (clocks.length) {
      const tick = () => {
        const time = new Date().toLocaleTimeString();
        for (const clock of clocks) clock.textContent = time;
      };
      tick();
      const timer = setInterval(tick, 1000);
      pageAbort.signal.addEventListener("abort", () => clearInterval(timer), {once: true});
    }
    window.gexOverlay = {pageId: session.page_id, pages: session.pages, layer: webLayer, components, signal: pageAbort.signal};
    if (session.web_css) {
      pageStyle = document.createElement("style");
      pageStyle.textContent = session.web_css;
      document.head.append(pageStyle);
    }
    if (session.web_js) {
      // Async scripts can leave timers, listeners and DOM outside the layer.
      // Never run a second copy in this document, even after a layout change.
      refreshOnRecovery = true;
      // Page scripts can mount headers and footers outside the scaled layer.
      // Snapshot the client shell before any synchronous or delayed page work.
      const hosts = [document.body, stage.parentElement, stage, document.getElementById("toolbar")];
      const shellElements = () => hosts.flatMap(host => Array.from(host.children));
      const existing = new Set(shellElements());
      // A live script may prepend a fresh header and append a fresh footer
      // on every update. Keep the newest nodes (and their event handlers)
      // in insertion order. Never touch sections inside individual widgets.
      const regions = new Map();
      const liveShell = new MutationObserver(records => {
        for (const record of records) {
          for (const node of record.addedNodes) {
            if (node.parentElement !== record.target || !node.matches?.("header, footer")) continue;
            const previous = regions.get(node.tagName);
            if (previous !== node && hosts.includes(previous?.parentElement)) previous.remove();
            regions.set(node.tagName, node);
          }
        }
      });
      for (const host of hosts) liveShell.observe(host, {childList: true});
      const script = document.createElement("script");
      script.textContent = "(() => {\n" + session.web_js + "\n})();";
      document.body.append(script);
      script.remove();
      pageAbort.signal.addEventListener("abort", () => {
        liveShell.disconnect();
        // Uncancelled page timers can still append UI while we wait for the
        // recovery reload. Only watch the shell, never the live widget tree.
        const cleanShell = () => {
          for (const element of shellElements()) {
            if (!existing.has(element)) element.remove();
          }
        };
        const observer = new MutationObserver(cleanShell);
        for (const host of hosts) observer.observe(host, {childList: true});
        cleanShell();
      }, {once: true});
    }
    layoutHit();
  }
  const offlineEl = document.getElementById("offline");
  const statusEl = document.getElementById("status");
  const btnFs = document.getElementById("btn-fs");
  const btnFit = document.getElementById("btn-fit");
  const chooser = document.getElementById("chooser");
  const chooserStatus = document.getElementById("chooser-status");
  const chooserPages = document.getElementById("chooser-pages");
  const chooserError = document.getElementById("chooser-error");
  const designModeEl = document.getElementById("design-mode");

  let session = null;
  let ws = null;
  let fitMode = "contain";
  let canvasW = 1280;
  let canvasH = 720;
  let objectUrl = null;
  let reconnectTimer = null;
  let hideToolbarTimer = null;
  let holdTimer = null;
  let holdToken = 0;
  let holdStart = null;
  let pollTimer = null;
  let pollGeneration = 0;
  let bootGeneration = 0;
  let browsePages = new URLSearchParams(location.search).get("index") === "1";
  let chooserKey = "";
  let selectingPage = false;
  let requestedPage = new URLSearchParams(location.search).get("page");
  let lastSeq = "";
  let live = false;
  let offline = false;
  let toolbarHidePending = false;
  const activePointers = new Set();
  let missStreak = 0;
  const MISS_BEFORE_OFFLINE = 6;

  function setStatus(text, cls) {
    statusEl.textContent = text;
    statusEl.className = "badge" + (cls ? " " + cls : "");
  }

  function clearFrame() {
    pageAbort?.abort();
    pageStyle?.remove();
    webLayer?.remove();
    pageAbort = pageStyle = webLayer = null;
    layerVersions = [];
    lampElements = [];
    readouts = [];
    samples = [];
    lampStates = "";
    controlElements = [];
    controlStates = [];
    delete window.gexOverlay;
    frameEl.onload = null;
    frameEl.removeAttribute("src");
    frameEl.style.opacity = "0";
    if (objectUrl) {
      URL.revokeObjectURL(objectUrl);
      objectUrl = null;
    }
  }

  function showOffline() {
    if (offline) {
      setStatus("GEX Offline", "bad");
      return;
    }
    offline = true;
    if (live) refreshOnRecovery = true;
    live = false;
    missStreak = 0;
    clearFrame();
    stopPolling();
    closeSocket();
    chooser.hidden = true;
    designModeEl.hidden = true;
    if (offlineEl) offlineEl.hidden = false;
    setStatus("GEX Offline", "bad");
    scheduleReconnect();
  }

  function closeSocket() {
    if (ws) {
      ws.onopen = ws.onclose = ws.onmessage = null;
      ws.close();
      ws = null;
    }
  }

  function hideOffline() {
    if (!offline) return;
    offline = false;
    if (offlineEl) offlineEl.hidden = true;
  }

  function applyFit() {
    // The cockpit owns the available rectangle. Never crop its canvas or hit targets.
    if (embedded) fitMode = "contain";
    frameEl.style.objectFit = fitMode === "stretch" ? "fill" : fitMode;
    btnFit.textContent = "Fit: " + fitMode;
    layoutHit();
  }

  function cycleFit() {
    const i = FIT_MODES.indexOf(fitMode);
    fitMode = FIT_MODES[(i + 1) % FIT_MODES.length];
    applyFit();
  }

  function layoutHit() {
    const { width: sw, height: sh } = stage.getBoundingClientRect();
    let dw = sw;
    let dh = sh;
    let ox = 0;
    let oy = 0;
    if (fitMode === "contain") {
      const scale = Math.min(sw / canvasW, sh / canvasH);
      dw = canvasW * scale;
      dh = canvasH * scale;
      ox = (sw - dw) / 2;
      oy = (sh - dh) / 2;
    } else if (fitMode === "cover") {
      const scale = Math.max(sw / canvasW, sh / canvasH);
      dw = canvasW * scale;
      dh = canvasH * scale;
      ox = (sw - dw) / 2;
      oy = (sh - dh) / 2;
    }
    hitEl.style.left = ox + "px";
    hitEl.style.top = oy + "px";
    hitEl.style.width = dw + "px";
    hitEl.style.height = dh + "px";
    hitEl.width = Math.max(1, Math.round(dw));
    hitEl.height = Math.max(1, Math.round(dh));
    if (webLayer) {
      Object.assign(webLayer.style, {
        left: ox + "px", top: oy + "px", transform: `scale(${dw / canvasW}, ${dh / canvasH})`,
      });
    }
  }

  function eventToCanvas(ev) {
    const rect = hitEl.getBoundingClientRect();
    const x = ((ev.clientX - rect.left) / Math.max(1, rect.width)) * canvasW;
    const y = ((ev.clientY - rect.top) / Math.max(1, rect.height)) * canvasH;
    return {
      x: Math.max(0, Math.min(canvasW, x)),
      y: Math.max(0, Math.min(canvasH, y)),
    };
  }

  const inputClientId = Array.from(crypto.getRandomValues(new Uint32Array(4))).join("-");
  let httpInput = Promise.resolve();

  function sendInput(event, ev, details) {
    const pt = eventToCanvas(ev);
    const pointerId = ev.pointerId != null ? String(ev.pointerId) : "0";
    const payload = {
      type: "input",
      event,
      x: pt.x,
      y: pt.y,
      buttons: ev.buttons || 0,
      pointerId,
      clientId: inputClientId,
      t_client: performance.now(),
      ...details,
    };
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify(payload));
      return pt;
    }
    const generation = bootGeneration;
    const url = pageEndpoint("/api/input");
    httpInput = httpInput.then(async () => {
      if (generation !== bootGeneration) return;
      await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
        keepalive: true,
      });
    }).catch(() => {});
    return pt;
  }

  function clearHoldTimer() {
    if (holdTimer) {
      clearTimeout(holdTimer);
      holdTimer = null;
    }
    holdStart = null;
    holdToken += 1;
  }

  async function probeEmpty(x, y) {
    try {
      const res = await fetch(
        pageEndpoint("/api/hit?x=" + encodeURIComponent(x) + "&y=" + encodeURIComponent(y)),
        { cache: "no-store" }
      );
      if (!res.ok) return true;
      const data = await res.json();
      return !!data.empty;
    } catch (_) {
      return true;
    }
  }

  async function followPanelLink(start, end) {
    const generation = bootGeneration;
    const query = new URLSearchParams({ x: end.x, y: end.y, start_x: start.x, start_y: start.y });
    try {
      const res = await fetch(pageEndpoint("/api/hit?" + query), { cache: "no-store" });
      if (!res.ok) return;
      const { page } = await res.json();
      if (page && generation === bootGeneration) await openPage(page);
    } catch (_) {}
  }

  function showToolbar() {
    toolbarHidePending = false;
    document.body.classList.remove("toolbar-hidden");
    clearTimeout(hideToolbarTimer);
    hideToolbarTimer = setTimeout(() => {
      if (isMobile || isFsActive()) {
        hideToolbar();
      }
    }, 4000);
  }

  function hideToolbar() {
    clearTimeout(hideToolbarTimer);
    hideToolbarTimer = null;
    if (activePointers.size && !document.body.classList.contains("toolbar-hidden")) {
      toolbarHidePending = true;
      return;
    }
    toolbarHidePending = false;
    document.body.classList.add("toolbar-hidden");
  }

  function bindHit() {
    const tapStarts = new Map();
    const onDown = (ev) => {
      const rightClick = ev.pointerType === "mouse" && ev.button === 2;
      if (ev.button !== 0 && !rightClick) return;
      const pt = sendInput("down", ev, { button: ev.button });
      if (!rightClick && session?.page_links) tapStarts.set(ev.pointerId, pt);
      hitEl.setPointerCapture(ev.pointerId);
      activePointers.add(ev.pointerId);
      ev.preventDefault();

      if (!isMobile) {
        if (!document.body.classList.contains("toolbar-hidden")) showToolbar();
        return;
      }

      // Delay hiding chrome until the gesture ends so the canvas stays under the pointer.
      hideToolbar();
      clearHoldTimer();
      const token = holdToken;
      holdStart = { x: ev.clientX, y: ev.clientY, cx: pt.x, cy: pt.y };
      holdTimer = setTimeout(async () => {
        holdTimer = null;
        if (token !== holdToken || !holdStart) return;
        const empty = await probeEmpty(holdStart.cx, holdStart.cy);
        if (token !== holdToken) return;
        if (empty && activePointers.size === 1) showToolbar();
      }, HOLD_MS);
    };
    const onMove = (ev) => {
      if (ev.buttons || (ev.pointerType === "touch" && hitEl.hasPointerCapture(ev.pointerId))) {
        sendInput("move", ev);
        ev.preventDefault();
        if (holdStart) {
          const dx = ev.clientX - holdStart.x;
          const dy = ev.clientY - holdStart.y;
          if (dx * dx + dy * dy > HOLD_MOVE_PX * HOLD_MOVE_PX) {
            clearHoldTimer();
          }
        }
      }
    };
    const onUp = (ev) => {
      if (!activePointers.delete(ev.pointerId)) return;
      const pt = sendInput(ev.type === "pointerup" ? "up" : "cancel", ev);
      const start = tapStarts.get(ev.pointerId);
      tapStarts.delete(ev.pointerId);
      if (start && ev.type === "pointerup") followPanelLink(start, pt);
      clearHoldTimer();
      try {
        hitEl.releasePointerCapture(ev.pointerId);
      } catch (_) {}
      if (toolbarHidePending && !activePointers.size) hideToolbar();
      if (!isMobile && !activePointers.size && document.body.classList.contains("toolbar-hidden")) {
        showToolbar();
      }
      ev.preventDefault();
    };
    hitEl.addEventListener("wheel", (ev) => {
      if (!live || !chooser.hidden || ev.ctrlKey) return;
      const unit = ev.deltaMode === 1 ? 3 : ev.deltaMode === 2 ? 1 : 100;
      const delta = ev.deltaY;
      if (!Number.isFinite(delta) || !delta || Math.abs(ev.deltaX) > Math.abs(delta)) return;
      const steps = -Math.sign(delta) * Math.min(8, Math.max(1, Math.round(Math.abs(delta) / unit)));
      sendInput("wheel", ev, { steps });
      ev.preventDefault();
    }, { passive: false });
    hitEl.addEventListener("contextmenu", (ev) => {
      if (live && chooser.hidden) ev.preventDefault();
    });
    hitEl.addEventListener("pointerdown", onDown);
    hitEl.addEventListener("pointermove", onMove);
    hitEl.addEventListener("pointerup", onUp);
    hitEl.addEventListener("pointercancel", onUp);
    hitEl.addEventListener("lostpointercapture", onUp);
  }

  function isFsActive() {
    return !!(
      document.fullscreenElement ||
      document.webkitFullscreenElement ||
      document.body.classList.contains("immersive")
    );
  }

  function isIPhoneOrIPod() {
    return /iPhone|iPod/i.test(navigator.userAgent || "");
  }

  function isIPad() {
    const ua = navigator.userAgent || "";
    if (/iPad/i.test(ua)) return true;
    // iPadOS desktop-class Safari reports as MacIntel with touch.
    return navigator.platform === "MacIntel" && (navigator.maxTouchPoints || 0) > 1;
  }

  function isStandaloneWebApp() {
    return (
      window.navigator.standalone === true ||
      window.matchMedia("(display-mode: standalone)").matches ||
      window.matchMedia("(display-mode: fullscreen)").matches
    );
  }

  function nativeFullscreenSupported() {
    const el = document.documentElement;
    return typeof (el.requestFullscreen || el.webkitRequestFullscreen) === "function";
  }

  function syncVisualViewport() {
    const vv = window.visualViewport;
    if (!vv) {
      document.documentElement.style.setProperty("--vv-top", "0px");
      document.documentElement.style.setProperty("--vv-left", "0px");
      document.documentElement.style.setProperty("--vv-width", "100%");
      document.documentElement.style.setProperty("--vv-height", "100%");
      return;
    }
    document.documentElement.style.setProperty("--vv-top", vv.offsetTop + "px");
    document.documentElement.style.setProperty("--vv-left", vv.offsetLeft + "px");
    document.documentElement.style.setProperty("--vv-width", vv.width + "px");
    document.documentElement.style.setProperty("--vv-height", vv.height + "px");
  }

  function enterImmersive() {
    syncVisualViewport();
    document.body.classList.add("immersive");
    // Nudge Safari's chrome to collapse when possible (best-effort on iPhone).
    try {
      window.scrollTo(0, 1);
      setTimeout(() => window.scrollTo(0, 0), 50);
    } catch (_) {}
    updateFsLabel();
    layoutHit();
  }

  function exitImmersive() {
    document.body.classList.remove("immersive");
    if (isMobile) hideToolbar();
    updateFsLabel();
    layoutHit();
  }

  async function requestNativeFullscreen(root) {
    const req = root.requestFullscreen || root.webkitRequestFullscreen;
    if (!req) return false;
    try {
      // navigationUI: "hide" asks the browser to drop system/browser chrome when supported.
      if (root.requestFullscreen) {
        await root.requestFullscreen({ navigationUI: "hide" });
      } else {
        await req.call(root);
      }
      return true;
    } catch (_) {
      try {
        await req.call(root);
        return true;
      } catch (_) {
        return false;
      }
    }
  }

  async function toggleFullscreen() {
    // iPhone/iPod only: element Fullscreen API is unavailable — CSS immersive fallback.
    // iPad supports native Fullscreen and that is what can hide the system status bar.
    if (!nativeFullscreenSupported() || isIPhoneOrIPod()) {
      if (document.body.classList.contains("immersive")) {
        exitImmersive();
      } else {
        enterImmersive();
      }
      return;
    }
    const root = document.documentElement;
    try {
      if (document.fullscreenElement || document.webkitFullscreenElement) {
        const exit = document.exitFullscreen || document.webkitExitFullscreen;
        if (exit) await exit.call(document);
      } else {
        const ok = await requestNativeFullscreen(root);
        if (!ok) enterImmersive();
      }
    } catch (_) {
      if (document.body.classList.contains("immersive")) exitImmersive();
      else enterImmersive();
    }
    updateFsLabel();
    layoutHit();
  }

  function updateFsLabel() {
    btnFs.textContent = isFsActive() ? "Exit fullscreen" : "Fullscreen";
  }

  function showFrameBlob(blob) {
    if (!blob || blob.size < 32) return;
    if (!live && refreshOnRecovery) {
      // Wait for a usable frame, not just /api/session. The panel shell,
      // styles and app.js are served no-store. Reload only this frame/tab.
      stopPolling();
      closeSocket();
      location.reload();
      return;
    }
    hideOffline();
    const url = URL.createObjectURL(blob);
    if (objectUrl) URL.revokeObjectURL(objectUrl);
    objectUrl = url;
    frameEl.onload = () => {
      frameEl.style.opacity = "1";
      mountWebLayer();
    };
    frameEl.src = url;
    missStreak = 0;
    if (!live) {
      live = true;
      const via = ws && ws.readyState === WebSocket.OPEN ? "WS+HTTP" : "HTTP";
      setStatus("Live (" + via + ")", "ok");
    }
  }

  function noteFrameMiss() {
    missStreak += 1;
    if (live || missStreak >= MISS_BEFORE_OFFLINE) {
      showOffline();
    } else if (!live) {
      setStatus("Waiting for frames…", "warn");
    }
  }

  async function pollFrameOnce(generation) {
    try {
      const query = new URLSearchParams({ t: Date.now(), client: inputClientId });
      const res = await fetch(pageEndpoint("/frame.jpg?" + query), { cache: "no-store" });
      if (generation !== pollGeneration) return;
      const destination = res.headers.get("X-Gex-Switch-Page");
      if (destination) {
        await openPage({ id: decodeURIComponent(destination) });
        return;
      }
      if (res.status === 204) {
        boot();
        return;
      }
      if (!res.ok) {
        noteFrameMiss();
        return;
      }
      const revision = res.headers.get("X-Gex-Web-Revision");
      if (revision && Number(revision) !== session.web_revision) {
        boot();
        return;
      }
      const mode = res.headers.get("X-Gex-Design-Mode");
      if (mode !== null) designModeEl.hidden = mode !== "1";
      const controls = res.headers.get("X-Gex-Controls");
      if (controls) updateControls(JSON.parse(controls));
      const lamps = res.headers.get("X-Gex-Lamps");
      if (lamps) updateLamps(lamps);
      // An in-flight HTTP frame can be older than the latest pushed sample.
      const readings = ws?.readyState === WebSocket.OPEN ? null : res.headers.get("X-Gex-Readouts");
      if (readings === "fetch") {
        const response = await fetch(pageEndpoint("/api/readouts"), {cache: "no-store"});
        const data = await response.json();
        if (generation !== pollGeneration) return;
        if (ws?.readyState !== WebSocket.OPEN) updateReadouts(data);
      } else if (readings) updateReadouts(JSON.parse(readings));
      const layers = res.headers.get("X-Gex-Layers");
      if (layers) updateLayers(layers.split(","));
      const seq = res.headers.get("X-Gex-Frame-Seq") || "";
      if (seq && seq === lastSeq) {
        missStreak = 0;
        return;
      }
      lastSeq = seq;
      const blob = await res.blob();
      if (generation === pollGeneration) showFrameBlob(blob);
    } catch (_) {
      if (generation === pollGeneration) noteFrameMiss();
    }
  }

  function startPolling() {
    stopPolling();
    const generation = pollGeneration;
    const tick = async () => {
      await pollFrameOnce(generation);
      if (generation === pollGeneration) pollTimer = setTimeout(tick, FRAME_MS);
    };
    tick();
  }

  function stopPolling() {
    pollGeneration += 1;
    if (pollTimer) {
      clearTimeout(pollTimer);
      pollTimer = null;
    }
  }

  function connectWs(wsPort) {
    if (!wsPort) {
      setStatus("Live path: HTTP", "warn");
      return;
    }
    const proto = location.protocol === "https:" ? "wss:" : "ws:";
    const url = pageEndpoint(`${proto}//${location.hostname}:${wsPort}/`);
    try {
      ws = new WebSocket(url);
    } catch (_) {
      return;
    }
    ws.binaryType = "arraybuffer";
    ws.onopen = () => {
      ws.send(JSON.stringify({ type: "hello" }));
      ws.send(JSON.stringify({ type: "ready" }));
      if (live) setStatus("Live (WS+HTTP)", "ok");
    };
    ws.onclose = () => {
      ws = null;
      if (live && !offline) setStatus("Live (HTTP)", "warn");
    };
    ws.onerror = () => {};
    ws.onmessage = (ev) => {
      if (typeof ev.data === "string") {
        let msg;
        try {
          msg = JSON.parse(ev.data);
        } catch (_) {
          return;
        }
        if (msg.type === "readouts") {
          updateReadouts(msg.states);
          return;
        }
        if (msg.type === "controls") {
          updateControls(msg.states);
          return;
        }
        if (msg.type === "lamps") {
          updateLamps(msg.states);
          return;
        }
        if (msg.type === "frame") {
          if (msg.layers?.length) updateLayers(msg.layers);
          if (msg.w) canvasW = msg.w;
          if (msg.h) canvasH = msg.h;
          return;
        }
        if (msg.type === "switch_page" && msg.page) {
          openPage(msg.page).catch(() => {});
          return;
        }
        if (msg.type === "hello" || msg.type === "ready") {
          if (msg.canvas_w) canvasW = msg.canvas_w;
          if (msg.canvas_h) canvasH = msg.canvas_h;
          if (msg.fit) {
            fitMode = msg.fit;
            applyFit();
          }
          layoutHit();
        }
        return;
      }
      showFrameBlob(new Blob([ev.data], { type: "image/jpeg" }));
    };
  }

  function scheduleReconnect() {
    clearTimeout(reconnectTimer);
    reconnectTimer = setTimeout(boot, 1500);
  }

  function pageEndpoint(path, pageId = session && session.page_id) {
    const url = new URL(path, location.href);
    if (pageId) url.searchParams.set("page", pageId);
    return url;
  }

  function findRequestedPage(pages, value) {
    const byId = pages.find((page) => page.id === value);
    if (byId) return byId;
    const name = value.toLowerCase();
    const matches = pages.filter((page) => page.name.toLowerCase() === name);
    return matches.length === 1 ? matches[0] : null;
  }

  async function openPage(page) {
    // The host owns navigation, including mounted HTML pages. Loading a
    // cockpit inside its own editor iframe would nest another full shell.
    if (embedded && (page.href || page.id !== session.page_id)) {
      parent.postMessage({gexPage: page.id}, location.origin);
      return false;
    }
    if (page.href) {
      location.assign(page.href);
      return false;
    }
    const target = new URL(location.href);
    target.searchParams.delete("index");
    target.searchParams.set("page", page.id);
    if (page.id !== session.page_id) {
      location.assign(target);
      return false;
    }
    if (!session.visible) {
      const res = await fetch(pageEndpoint("/api/show"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ page_id: page.id }),
      });
      if (!res.ok) throw new Error("show " + res.status);
      session.visible = true;
    }
    history.replaceState(history.state, "", target);
    return true;
  }

  function showPageError(message) {
    chooserError.textContent = message;
    chooserError.hidden = false;
  }

  async function selectPage(page, button) {
    if (selectingPage) return;
    selectingPage = true;
    button.disabled = true;
    chooserError.hidden = true;
    try {
      if (await openPage(page)) {
        browsePages = false;
        await boot();
      }
    } catch (_) {
      showPageError("Could not open the panel. Try again.");
    } finally {
      selectingPage = false;
      button.disabled = false;
    }
  }

  function showChooser(pages) {
    hideOffline();
    if (pages.some((page) => page.href)) {
      chooserStatus.textContent = "Choose a page.";
    } else {
      chooserStatus.textContent = pages.length === 0
        ? `No web panels in this profile${session.profile_name ? ` (${session.profile_name})` : ""}.`
        : pages.some((page) => page.visible) ? "Choose a panel." : "No panel is visible.";
    }
    const key = JSON.stringify(pages);
    if (key !== chooserKey) {
      chooserPages.replaceChildren();
      for (const page of pages) {
        const item = document.createElement("li");
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = page.name;
        if (page.visible) {
          const state = document.createElement("span");
          state.className = "page-state";
          state.textContent = "Visible";
          button.append(state);
        }
        button.addEventListener("click", () => selectPage(page, button));
        item.append(button);
        chooserPages.append(item);
      }
      chooserKey = key;
    }
    chooser.hidden = false;
    scheduleReconnect();
  }

  async function boot() {
    clearTimeout(reconnectTimer);
    const generation = ++bootGeneration;
    stopPolling();
    closeSocket();
    live = false;
    lastSeq = "";
    missStreak = 0;
    clearFrame();
    if (!offline) setStatus("Connecting…", "warn");
    else setStatus("GEX Offline", "bad");
    try {
      const res = await fetch(pageEndpoint("/api/session", new URL(location.href).searchParams.get("page")), { cache: "no-store" });
      if (!res.ok) throw new Error("session " + res.status);
      const info = await res.json();
      if (generation !== bootGeneration) return;
      if (!browsePages && !requestedPage && session?.visible && session.page_id &&
          session.listener_id !== info.listener_id) {
        requestedPage = session.page_id;
      }
      session = info;
      const versions = document.getElementById("gex-web-versions");
      if (info.gex_version && info.panel_layout_version != null) {
        versions.textContent = `GEX ${info.gex_version} · Panel layout v${info.panel_layout_version}`;
        versions.hidden = false;
      }
      designModeEl.hidden = !session.design_mode;
      if (requestedPage && !browsePages) {
        const pages = session.pages || [];
        const page = findRequestedPage(pages, requestedPage);
        // A deep link opens the page once. Later hiding it should return to Pages.
        requestedPage = null;
        if (!page) {
          browsePages = true;
          showPageError("The requested panel is unavailable or its name matches more than one page.");
        } else {
          try {
            if (!(await openPage(page))) return;
          } catch (_) {
            if (generation !== bootGeneration) return;
            browsePages = true;
            showPageError("Could not open the requested panel. Choose a page to try again.");
          }
          if (generation !== bootGeneration) return;
        }
      }
      if (session.visible === false || browsePages) {
        showChooser(session.pages || []);
        return;
      }
      chooser.hidden = true;
      canvasW = session.canvas_w || canvasW;
      canvasH = session.canvas_h || canvasH;
      fitMode = session.fit || "contain";
      applyFit();
      layoutHit();
      // Keep the offline screen up until the first real frame arrives.
      startPolling();
      connectWs(session.ws_port || 0);
      if (offline) setStatus("Reconnecting…", "warn");
      else setStatus("Waiting for frames…", "warn");
    } catch (err) {
      if (generation !== bootGeneration) return;
      if (offline) {
        setStatus("GEX Offline", "bad");
        scheduleReconnect();
      } else {
        showOffline();
      }
    }
  }

  btnFs.addEventListener("click", (ev) => {
    ev.preventDefault();
    toggleFullscreen();
  });
  btnFit.addEventListener("click", cycleFit);
  const onFsChange = () => {
    updateFsLabel();
    syncVisualViewport();
    layoutHit();
    if (isFsActive() && isMobile) hideToolbar();
  };
  document.addEventListener("fullscreenchange", onFsChange);
  document.addEventListener("webkitfullscreenchange", onFsChange);
  window.addEventListener("resize", () => {
    syncVisualViewport();
    layoutHit();
  });
  window.addEventListener("orientationchange", () => {
    setTimeout(() => {
      syncVisualViewport();
      layoutHit();
    }, 150);
  });
  if (window.visualViewport) {
    window.visualViewport.addEventListener("resize", () => {
      syncVisualViewport();
      layoutHit();
    });
    window.visualViewport.addEventListener("scroll", syncVisualViewport);
  }

  bindHit();
  syncVisualViewport();
  if (isMobile) hideToolbar();
  applyFit();
  new ResizeObserver(layoutHit).observe(stage);
  // iPad in Safari: native Fullscreen is the only way to clear the system status bar.
  // Home Screen mode still keeps status glyphs (Apple limitation) — prefer Fullscreen button.
  if (isIPad() && !isStandaloneWebApp() && isMobile) {
    btnFs.title = "Fullscreen (hides iPad status bar)";
  }
  boot();
})();
