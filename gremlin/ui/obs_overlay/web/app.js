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
  const embedded = window.parent !== window && new URL(location.href).searchParams.has("embedded");
  if (embedded) document.body.classList.add("embedded");
  let webLayer = null;
  let pageStyle = null;
  let pageAbort = null;

  function mountWebLayer() {
    if (webLayer || !(session.components || session.web_js || session.web_css)) return;
    webLayer = document.createElement("div");
    webLayer.id = "gex-components";
    Object.assign(webLayer.style, {position: "absolute", pointerEvents: "none", transformOrigin: "top left",
      width: canvasW + "px", height: canvasH + "px"});
    hitEl.after(webLayer);
    const components = [];
    const cockpit = session.pages?.find(page => page.name === "Star Citizen Cockpit" && page.href);
    for (const item of session.components || []) {
      const box = document.createElement("div");
      box.dataset.component = item.component;
      box.dataset.widget = item.id;
      Object.assign(box.style, {position: "absolute", overflow: "hidden",
        left: item.x + "px", top: item.y + "px", width: item.w + "px", height: item.h + "px",
        transform: "rotate(" + item.rotation + "deg)", zIndex: item.z});
      const match = /^sc:([a-z]+):(shields|actions|limiters|charts|collections|countermeasure-counts|readings)$/.exec(item.component);
      let src = "";
      if (item.component === "sc-shields-demo") src = "/sc-shields-demo.html";
      if (match && cockpit) {
        const url = new URL(cockpit.href, location.origin);
        url.hash = match[1];
        url.searchParams.set("component", match[2]);
        url.searchParams.set("schema", new URL(location.href).searchParams.get("schema") || "auto");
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
    pageAbort = new AbortController();
    window.gexOverlay = {pageId: session.page_id, pages: session.pages, layer: webLayer, components, signal: pageAbort.signal};
    if (session.web_css) {
      pageStyle = document.createElement("style");
      pageStyle.textContent = session.web_css;
      document.head.append(pageStyle);
    }
    if (session.web_js) {
      const script = document.createElement("script");
      script.textContent = "(() => {\n" + session.web_js + "\n})();";
      document.body.append(script);
      script.remove();
    }
    layoutHit();
  }
  const offlineEl = document.getElementById("offline");
  const statusEl = document.getElementById("status");
  const btnFs = document.getElementById("btn-fs");
  const btnFit = document.getElementById("btn-fit");
  const btnPages = document.getElementById("btn-pages");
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
        if (msg.type === "frame") {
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
    if (page.href) {
      location.assign(page.href);
      return false;
    }
    const target = new URL(location.href);
    target.searchParams.delete("index");
    target.searchParams.set("page", page.id);
    if (page.id !== session.page_id) {
      if (embedded) {
        parent.postMessage({gexPage: page.id}, location.origin);
        return false;
      }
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
      showPageError("Could not open the overlay. Try again.");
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
        ? "No web overlay pages in this profile."
        : pages.some((page) => page.visible) ? "Choose an overlay." : "No overlay is visible.";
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
          showPageError("The requested overlay is unavailable or its name matches more than one page.");
        } else {
          try {
            if (!(await openPage(page))) return;
          } catch (_) {
            if (generation !== bootGeneration) return;
            browsePages = true;
            showPageError("Could not open the requested overlay. Choose a page to try again.");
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
  btnPages.addEventListener("click", () => {
    requestedPage = null;
    browsePages = true;
    chooserError.hidden = true;
    boot();
  });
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
