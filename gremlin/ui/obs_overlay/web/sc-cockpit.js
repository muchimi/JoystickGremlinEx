// Editable feedback layer. Native GEX widgets handle all button presses.
const {components, pages, signal} = window.gexOverlay;
const station = components.find(item => item.component.startsWith("station:"))?.component.slice(8);
const cockpit = pages.find(page => page.name === "Star Citizen Cockpit" && page.href);
const schema = new URL(location.href).searchParams.get("schema") || "auto";

async function refresh() {
    let state;
    try {
        const cached = parent !== window && parent.location.origin === location.origin && parent.cockpitSnapshot;
        if (cached?.page === station && cached.schema === schema && Date.now() - cached.at < 2500) {
            state = cached.data;
        } else {
            const url = cockpit.href + "state/" + encodeURIComponent(station) + "/" + encodeURIComponent(schema);
            const reply = await fetch(url, {cache: "no-store", signal});
            if (reply.ok) state = await reply.json();
        }
    } catch {
        if (signal.aborted) return;
    }
    const feedback = new Map();
    for (const group of state?.groups || []) {
        for (const reading of group.readings) feedback.set("reading:" + reading.path, reading);
    }
    for (const group of state?.actions || []) {
        for (const button of group.controls) feedback.set("control:" + button.id, button);
    }
    for (const {component, element} of components) {
        const item = feedback.get(component);
        element.dataset.lamp = item?.lamp || "";
        if (Number.isFinite(item?.fraction)) {
            const value = Math.round(item.fraction * 100);
            element.dataset.percent = value + "%";
            element.style.setProperty("--level", value + "%");
            const danger = item.meter === "loss" ? value >= 5 : item.meter === "resource" && value <= 15;
            const low = item.meter === "loss" ? value >= 1 : item.meter === "resource" && value <= 30;
            element.style.setProperty("--meter", danger ? "#fa695d" : low ? "#ffbf54" : "#69e1ce");
        } else {
            delete element.dataset.percent;
        }
    }
    if (!signal.aborted) setTimeout(refresh, 1000);
}

if (station && cockpit) refresh();
