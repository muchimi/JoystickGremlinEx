// Copyright (C) 2026 EMCS (Gremlin Ex (GEX) contributions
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

const HAULING_IMAGE = {
  width: 1600,
  maxHeight: 2000,
  padding: 64,
  header: 158,
  footer: 64,
  background: "#101821",
  panel: "#172432",
  foreground: "#e8eff6",
  muted: "#b0c2d3",
  border: "#314659",
};
const MAX_COMPLETE_PNG_BYTES = 20_000_000;
const haulingImageDate = new Intl.DateTimeFormat(undefined, {
  year: "numeric", month: "short", day: "numeric", hour: "numeric", minute: "2-digit", timeZoneName: "short",
});

function haulingImageRows(context, text, tokens, colors, style) {
  const {width, padding} = HAULING_IMAGE;
  const lineWidth = width - padding * 2 - style.indent;
  const rows = [];
  let color = style.color, bold = style.bold, parts = [], x = 0, previous = 0;

  function wrap() {
    if (parts.length) rows.push({parts, ...style});
    parts = [];
    x = 0;
  }

  function append(text) {
    const font = (bold ? "600 " : "400 ") + style.size + "px system-ui, sans-serif";
    context.font = font;
    for (const token of text.match(/\s+|\S+/g) || []) {
      const space = /^\s+$/.test(token);
      if (space && !x) continue;
      const measured = context.measureText(token).width;
      if (measured <= lineWidth) {
        if (x + measured > lineWidth) {
          wrap();
          if (space) continue;
        }
        parts.push({text: token, x, color, font});
        x += measured;
      } else {
        // Preserve long location names or OCR tokens that have no word breaks.
        for (const character of token) {
          const amount = context.measureText(character).width;
          if (x + amount > lineWidth) wrap();
          parts.push({text: character, x, color, font});
          x += amount;
        }
      }
    }
  }

  for (const token of text.matchAll(tokens)) {
    append(text.slice(previous, token.index));
    if (token[1]) append(token[1]); // Literal character escaped by the Markdown formatter.
    else if (token[2]) bold = !bold;
    else if (token[3]) {
      color = colors.get(token[3]);
      append("■");
    } else {
      color = style.color;
      append(token[4]);
    }
    previous = token.index + token[0].length;
  }
  append(text.slice(previous));
  wrap();
  return rows;
}

function buildHaulingImagePages(sections, actionColors, boxColors,
  maxBodyHeight = HAULING_IMAGE.maxHeight - HAULING_IMAGE.header - HAULING_IMAGE.footer) {
  const context = document.createElement("canvas").getContext("2d");
  const css = getComputedStyle(document.documentElement);
  const pickup = css.getPropertyValue("--pickup").trim();
  const dropoff = css.getPropertyValue("--dropoff").trim();
  const colors = new Map([[actionColors.Pickup, pickup], [actionColors["Drop-off"], dropoff]]);
  for (const [size, marker] of Object.entries(boxColors)) {
    colors.set(marker, css.getPropertyValue("--box-" + size).trim());
  }
  const tokens = new RegExp("\\\\(.)|(\\*\\*)|(" + [...colors.keys()].join("|") + ")|( · | \\+ )", "gu");
  const pages = [];
  let page = {rows: [], height: 0};

  function newPage() {
    if (page.rows.length) pages.push(page);
    page = {rows: [], height: 0};
  }

  function add(row) {
    page.rows.push(row);
    page.height += row.height;
  }

  for (const {title, blocks} of sections) {
    const section = haulingImageRows(context, title, tokens, colors, {
      size: 37, height: 69, color: dropoff, bold: true, indent: 18, section: true,
    })[0];
    let started = false;
    for (const block of blocks.length ? blocks : ["No route calculated."]) {
      const rows = block.split("\n").flatMap(line => {
        const heading = line.startsWith("### ");
        const nested = /^\s+- /.test(line);
        const text = heading ? line.slice(4) : line.replace(/^\s*- /, "• ");
        return haulingImageRows(context, text, tokens, colors, {
          size: heading ? 34 : 29, height: heading ? 48 : 41, indent: nested ? 28 : 0,
          color: heading ? HAULING_IMAGE.foreground : "#d3deea", bold: heading,
        });
      });
      const blockHeight = rows.reduce((height, row) => height + row.height, 0);
      // Keep a cargo stop or route leg together when it can fit on a fresh page.
      const firstHeight = blockHeight <= maxBodyHeight - section.height ? blockHeight : (rows[0]?.height || 0);
      if (page.height + firstHeight + (started ? 0 : section.height) > maxBodyHeight) {
        newPage();
        started = false;
      }
      if (!started) {
        add(section);
        started = true;
      }
      for (const row of rows) {
        if (page.height + row.height > maxBodyHeight) {
          newPage();
          add(section);
        }
        add(row);
      }
      if (page.height + 14 <= maxBodyHeight) add({parts: [], height: 14, indent: 0});
    }
  }
  newPage();
  return pages;
}

function drawHaulingImage(page, generated, {index = 0, total = 0, scale = 1} = {}) {
  const {width, padding, header, footer, foreground, muted, border, panel, background} = HAULING_IMAGE;
  const height = header + page.height + footer;
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.floor(width * scale));
  canvas.height = Math.max(1, Math.floor(height * scale));
  const context = canvas.getContext("2d");
  if (!context) return null;
  context.scale(canvas.width / width, canvas.height / height);
  context.fillStyle = background;
  context.fillRect(0, 0, width, height);
  context.fillStyle = panel;
  context.fillRect(0, 0, width, 120);
  context.fillStyle = foreground;
  context.font = "600 49px system-ui, sans-serif";
  context.fillText("Star Citizen Hauling Plan", padding, 63);
  context.fillStyle = muted;
  context.font = "400 25px system-ui, sans-serif";
  context.fillText("Generated " + haulingImageDate.format(generated), padding, 102);
  if (total) {
    context.textAlign = "right";
    context.fillStyle = muted;
    context.font = "400 29px system-ui, sans-serif";
    context.fillText("Image " + (index + 1) + " / " + total, width - padding, 63);
    context.textAlign = "left";
  }
  let y = header;
  for (const row of page.rows) {
    if (row.section) {
      context.fillStyle = panel;
      context.fillRect(padding, y, width - padding * 2, row.height - 11);
    }
    for (const part of row.parts) {
      context.font = part.font;
      context.fillStyle = part.color;
      context.fillText(part.text, padding + row.indent + part.x, y + row.size);
    }
    y += row.height;
  }
  context.fillStyle = border;
  context.fillRect(padding, y + 7, width - padding * 2, 1);
  context.fillStyle = muted;
  context.font = "400 25px system-ui, sans-serif";
  context.fillText("Made with GEX", padding, y + 45);
  return new Promise(resolve => canvas.toBlob(resolve, "image/png"));
}

async function renderCompleteHaulingImage(sections, actionColors, boxColors, generated) {
  const [page] = buildHaulingImagePages(sections, actionColors, boxColors, Infinity);
  const height = HAULING_IMAGE.header + page.height + HAULING_IMAGE.footer;
  let blob = await drawHaulingImage(page, generated, {scale: Math.min(1, 16384 / height)});
  if (!blob && height > 4096) {
    // Retry within the smaller canvas limit used by some browsers.
    blob = await drawHaulingImage(page, generated, {scale: 4096 / height});
  }
  if (!blob) throw new Error("No PNG produced");
  return blob;
}

async function* discordUploadImages(sections, actionColors, boxColors, maxBytes) {
  const generated = new Date();
  let complete;
  try {
    complete = await renderCompleteHaulingImage(sections, actionColors, boxColors, generated);
  } catch {
    // The full plan can exceed a browser's canvas limit even when individual pages fit.
  }
  if (complete?.size <= maxBytes) {
    yield {blob: complete, part: 1, total: 1};
    return;
  }
  const pages = buildHaulingImagePages(sections, actionColors, boxColors);
  for (const [index, page] of pages.entries()) {
    let blob;
    for (let scale = 1; scale >= 0.25; scale *= 0.75) {
      blob = await drawHaulingImage(page, generated, {index, total: pages.length, scale});
      if (blob && blob.size <= maxBytes) break;
    }
    if (!blob || blob.size > maxBytes) throw new Error("An image could not fit this Discord server's upload limit.");
    yield {blob, part: index + 1, total: pages.length};
  }
}

function createHaulingDiscordUpload(actionColors, boxColors) {
  const enabled = document.getElementById("discord-auto-upload");
  const botNotice = document.getElementById("discord-bot-status");
  const notice = document.getElementById("discord-upload-status");
  const manualControls = document.getElementById("discord-manual");
  const sync = document.getElementById("discord-sync");
  const syncNotice = document.getElementById("discord-sync-status");
  const origin = "http://127.0.0.1:8766";
  let plan = [], pending = null, session = null, uploading = false, routeReady = false;
  let connectionCheck = null, botChannel = null, waitingForBot = false;

  function report(message, status = notice) {
    if (status.textContent !== message) status.textContent = message;
    status.hidden = !message;
  }

  function updateSyncButton() {
    manualControls.hidden = enabled.checked;
    sync.disabled = enabled.checked || uploading || !routeReady;
  }

  updateSyncButton();

  if (!["127.0.0.1", "localhost", "[::1]"].includes(location.hostname)) {
    enabled.disabled = true;
    report("Open the hauling catalog on the GEX computer to use the local Discord bot.", botNotice);
    return {update() {}, setRouteReady() {}, checkConnection() {}};
  }

  async function botRequest(path, {key, blob, signal} = {}) {
    const headers = {};
    if (key) headers["X-Hauling-Key"] = key;
    if (blob) headers["Content-Type"] = "image/png";
    const response = await fetch(origin + path, {
      method: blob ? "POST" : "GET", body: blob, headers, signal, credentials: "omit", redirect: "error",
    });
    if (path === "/pair" && (response.status === 401 || response.status === 404)) {
      throw new Error("Restart the local Discord bot to enable automatic connection.");
    }
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "The local bot did not accept the request.");
    return data;
  }

  function botError(error) {
    return error instanceof TypeError || error.name === "TimeoutError" ?
      "Local Discord bot unavailable. Start it in the hauling plugin settings and open the catalog from GEX." : error.message;
  }

  function connectToBot() {
    if (!connectionCheck) {
      connectionCheck = (async () => {
        try {
          const bot = await botRequest("/pair", {signal: AbortSignal.timeout(3000)});
          if (typeof bot.key !== "string" || !bot.key) throw new Error("The local bot returned an invalid connection response.");
          botChannel = bot.channel;
          report(botChannel ? "Discord bot ready in #" + botChannel + "." : bot.ready ?
            "Discord bot connected. Run /hauling_here in your Discord channel." : "The local bot is connecting to Discord.", botNotice);
          if (botChannel && waitingForBot && !uploading) queueAutomaticUpload();
          return bot.key;
        } catch (error) {
          botChannel = null;
          report(botError(error), botNotice);
          throw error;
        }
      })().finally(() => { connectionCheck = null; });
    }
    return connectionCheck;
  }

  async function uploadPending() {
    if (uploading || !pending) return;
    uploading = true;
    updateSyncButton();
    try {
      while (pending) {
        const {current, sections, manual} = pending;
        pending = null;
        const active = () => manual || current === session;
        const status = manual ? syncNotice : notice;
        let posted = 0;
        try {
          report("Connecting to the local Discord bot…", status);
          const key = await connectToBot();
          if (!active()) continue;
          const destination = await botRequest("/destination", {key});
          if (!active()) continue;
          report("Preparing images for #" + destination.name + "…", status);
          for await (const {blob, part, total} of discordUploadImages(sections, actionColors, boxColors, destination.max_bytes)) {
            if (!active()) break;
            report("Uploading image " + part + "/" + total + " to #" + destination.name + "…", status);
            const query = new URLSearchParams({channel: destination.id, part, total});
            await botRequest("/upload?" + query, {key, blob});
            posted++;
          }
          if (active()) report("Posted " + posted + (posted === 1 ? " image" : " images") + " to #" + destination.name + ".", status);
        } catch (error) {
          if (active()) {
            if (!manual && !posted && !botChannel) waitingForBot = true;
            report((posted ? posted + " images posted before an error. " : "") + botError(error), status);
          }
        }
      }
    } finally {
      uploading = false;
      updateSyncButton();
    }
  }

  function queueAutomaticUpload() {
    waitingForBot = false;
    pending = session && plan.length ? {current: session, sections: plan} : null;
    uploadPending();
  }

  sync.addEventListener("click", () => {
    if (!routeReady || uploading || !plan.length) return;
    pending = {sections: plan, manual: true};
    uploadPending();
  });

  enabled.addEventListener("change", () => {
    session = enabled.checked ? {} : null;
    updateSyncButton();
    report(session ? "Waiting for a hauling plan…" : "");
    queueAutomaticUpload();
  });

  return {
    update(sections) {
      plan = sections;
      queueAutomaticUpload();
    },
    setRouteReady(ready) {
      routeReady = ready;
      updateSyncButton();
    },
    checkConnection() {
      return connectToBot().catch(() => {});
    },
  };
}

function createHaulingImagePreview(actionColors, boxColors) {
  const element = name => document.getElementById("discord-" + name);
  const panel = element("images"), selector = element("image-page"), preview = element("image-preview");
  const pageControls = element("image-controls"), status = element("image-status");
  const copyControls = element("image-copy-controls"), copyButtons = element("image-copy-buttons");
  const copyStatus = element("image-copy-status");
  const autoCopy = element("auto-copy-png"), autoCopyStatus = element("auto-copy-status");
  const canCopy = Boolean(navigator.clipboard?.write && typeof ClipboardItem === "function" &&
    (!ClipboardItem.supports || ClipboardItem.supports("image/png")));
  let sections = [], pages = [], preparing = false, generated, objectURL = "", generation = 0;
  let autoCopyPending = false, copying = false;

  autoCopy.disabled = !canCopy;
  if (!canCopy) {
    autoCopyStatus.hidden = false;
    autoCopyStatus.textContent = window.isSecureContext ? "This browser cannot copy PNGs to the clipboard." :
      "Clipboard copying requires HTTPS or localhost.";
  }

  autoCopy.addEventListener("change", () => {
    autoCopyPending = false;
    autoCopyStatus.hidden = !autoCopy.checked;
    if (autoCopy.checked) autoCopyStatus.textContent = "The next plan update will be copied.";
  });

  function pngForPage(index) {
    const entry = pages[index], total = pages.length;
    const timestamp = generated;
    // Defer encoding so a copy click can request clipboard access immediately.
    return entry.png ??= Promise.resolve().then(() => drawHaulingImage(entry.page, timestamp, {index, total})).then(blob => {
      if (!blob) throw new Error("No PNG produced");
      return blob;
    }).catch(error => {
      entry.png = null;
      throw error;
    });
  }

  function clearImage() {
    if (objectURL) URL.revokeObjectURL(objectURL);
    objectURL = "";
    preview.hidden = true;
    preview.removeAttribute("src");
    status.hidden = true;
  }

  async function showPage() {
    const request = ++generation;
    const index = Number(selector.value);
    clearImage();
    status.textContent = "Rendering PNG…";
    status.hidden = false;
    try {
      const blob = await pngForPage(index);
      if (request !== generation) return;
      objectURL = URL.createObjectURL(blob);
      preview.alt = pages.length > 1 ?
        "Star Citizen hauling plan, image " + (index + 1) + " of " + pages.length : "Star Citizen hauling plan";
      preview.src = objectURL;
      preview.hidden = false;
      status.hidden = true;
    } catch {
      if (request === generation) status.textContent = "The PNG could not be generated.";
    }
  }

  selector.addEventListener("change", showPage);
  async function copyPage(index, automatic = false) {
    if (copying) return;
    const plan = pages;
    const split = pages.length > 1;
    const notice = automatic ? autoCopyStatus : copyStatus;
    const label = split ? "Image " + (index + 1) + " of " + pages.length : "Plan PNG";
    autoCopyPending = false;
    copying = true;
    copyControls.disabled = true;
    notice.hidden = false;
    notice.textContent = "Copying " + label + "…";
    try {
      await navigator.clipboard.write([new ClipboardItem({"image/png": pngForPage(index)})]);
      if (plan === pages && (!automatic || autoCopy.checked)) {
        notice.textContent = label + " copied. Paste it into Discord." +
          (automatic && split ? " Use Preview PNG to copy the remaining images." : "");
      }
    } catch {
      if (plan === pages && (!automatic || autoCopy.checked)) {
        autoCopyPending = automatic && !document.hasFocus();
        notice.textContent = automatic ? "Automatic copying was blocked. Use Copy image in Preview PNG." :
          "Could not copy the PNG.";
      }
    } finally {
      copying = false;
      copyControls.disabled = false;
      copyLatest();
    }
  }

  function copyLatest() {
    if (!autoCopyPending || !pages.length || copying) return;
    if (!document.hasFocus()) {
      autoCopyStatus.hidden = false;
      autoCopyStatus.textContent = "Return to this tab to copy the latest PNG.";
      return;
    }
    copyPage(0, true);
  }

  window.addEventListener("focus", copyLatest);

  async function preparePreview() {
    if ((!panel.open && !autoCopyPending) || !sections.length || preparing || pages.length) return;
    const plan = sections;
    preparing = true;
    generated = new Date();
    status.hidden = false;
    status.textContent = "Preparing plan PNG…";
    try {
      const blob = await renderCompleteHaulingImage(plan, actionColors, boxColors, generated);
      if (plan !== sections) return;
      pages = blob.size > MAX_COMPLETE_PNG_BYTES ?
        buildHaulingImagePages(plan, actionColors, boxColors).map(page => ({page, png: null})) :
        [{png: Promise.resolve(blob)}];
    } catch {
      if (plan === sections) {
        status.textContent = "Could not create the plan PNG.";
        if (autoCopyPending) {
          autoCopyStatus.hidden = false;
          autoCopyStatus.textContent = status.textContent;
        }
      }
      return;
    } finally {
      if (plan === sections) preparing = false;
    }
    const split = pages.length > 1;
    pageControls.hidden = !split;
    selector.replaceChildren(...pages.map((_, index) => new Option((index + 1) + " of " + pages.length, index)));
    if (canCopy) {
      copyButtons.replaceChildren(...pages.map((_, index) => {
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = split ? "Copy image " + (index + 1) : "Copy image";
        button.addEventListener("click", () => copyPage(index));
        return button;
      }));
      copyControls.disabled = copying;
      copyControls.hidden = false;
      copyStatus.hidden = true;
    }
    showPage();
    copyLatest();
  }

  panel.addEventListener("toggle", preparePreview);
  return {
    update(plan) {
      generation++;
      sections = plan;
      pages = [];
      preparing = false;
      autoCopyPending = canCopy && autoCopy.checked && sections.length > 0;
      if (canCopy) autoCopyStatus.hidden = true;
      pageControls.hidden = true;
      copyControls.hidden = true;
      clearImage();
      if (sections.length) preparePreview();
      else panel.open = false;
    },
  };
}
