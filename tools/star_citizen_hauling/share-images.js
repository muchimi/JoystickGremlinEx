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

function createHaulingImagePreview(actionColors, boxColors) {
  const element = name => document.getElementById("discord-" + name);
  const panel = element("images"), selector = element("image-page"), preview = element("image-preview");
  const download = element("download-image"), open = element("open-image");
  const status = element("image-status");
  const exportStatus = element("complete-image-status");
  const exportButtons = [element("preview-images"), element("download-complete-image")];
  const copyControls = element("image-copy-controls"), copyButtons = element("image-copy-buttons");
  const copyStatus = element("image-copy-status");
  const canCopy = Boolean(navigator.clipboard?.write && typeof ClipboardItem === "function" &&
    (!ClipboardItem.supports || ClipboardItem.supports("image/png")));
  const filename = "star-citizen-hauling-plan.png";
  let pages = [], split = false, generated, objectURL = "", generation = 0, exportVersion = 0;

  function setExportBusy(busy) {
    for (const button of exportButtons) button.disabled = busy;
  }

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
    for (const link of [download, open]) {
      link.hidden = true;
      link.removeAttribute("href");
    }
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
      download.download = split ? "star-citizen-hauling-" + (index + 1) + "-of-" + pages.length + ".png" : filename;
      for (const link of [download, open]) {
        link.href = objectURL;
        link.hidden = false;
      }
      preview.alt = split ? "Star Citizen hauling plan, image " + (index + 1) + " of " + pages.length : "Star Citizen hauling plan";
      preview.src = objectURL;
      preview.hidden = false;
      status.hidden = true;
    } catch {
      if (request === generation) status.textContent = "The PNG could not be generated.";
    }
  }

  selector.addEventListener("change", showPage);
  async function copyPage(index) {
    const plan = pages, label = split ? "image " + (index + 1) : "plan image";
    copyControls.disabled = true;
    copyStatus.textContent = "Copying " + label + "…";
    copyStatus.hidden = false;
    try {
      await navigator.clipboard.write([new ClipboardItem({"image/png": pngForPage(index)})]);
      if (plan === pages) copyStatus.textContent = label[0].toUpperCase() + label.slice(1) + " copied. Paste it into Discord.";
    } catch {
      if (plan === pages) copyStatus.textContent = "Could not copy " + label + ". Use Download PNG.";
    } finally {
      if (plan === pages) copyControls.disabled = false;
    }
  }

  return {
    async show(sections, save) {
      const request = ++exportVersion;
      setExportBusy(true);
      exportStatus.hidden = false;
      exportStatus.textContent = "Preparing plan PNG…";
      try {
        if (!pages.length) {
          generated = new Date();
          const blob = await renderCompleteHaulingImage(sections, actionColors, boxColors, generated);
          if (request !== exportVersion) return;
          split = blob.size > MAX_COMPLETE_PNG_BYTES;
          pages = split ? buildHaulingImagePages(sections, actionColors, boxColors).map(page => ({page, png: null})) :
            [{png: Promise.resolve(blob)}];
        }
        exportStatus.hidden = !split;
        if (split) exportStatus.textContent = "The complete PNG exceeds 20 MB. Use the numbered images below.";
        if (save && !split) {
          const blob = await pngForPage(0);
          if (request === exportVersion) save(blob, filename);
          return;
        }
      } catch {
        if (request === exportVersion) {
          exportStatus.hidden = false;
          exportStatus.textContent = "Could not create the complete PNG.";
        }
        return;
      } finally {
        if (request === exportVersion) setExportBusy(false);
      }
      if (!panel.hidden) return;
      selector.hidden = !split;
      element("image-page-label").hidden = !split;
      selector.replaceChildren(...pages.map((_, index) => new Option((index + 1) + " of " + pages.length, index)));
      if (canCopy) {
        copyButtons.replaceChildren(...pages.map((_, index) => {
          const button = document.createElement("button");
          button.type = "button";
          button.textContent = split ? "Copy image " + (index + 1) : "Copy image";
          button.addEventListener("click", () => copyPage(index));
          return button;
        }));
        copyControls.disabled = false;
        copyControls.hidden = false;
        copyStatus.hidden = true;
      }
      panel.hidden = false;
      showPage();
    },
    reset() {
      generation++;
      exportVersion++;
      setExportBusy(false);
      exportStatus.hidden = true;
      panel.hidden = true;
      copyButtons.replaceChildren();
      clearImage();
      pages = [];
    },
  };
}
