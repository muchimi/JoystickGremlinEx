"""Build the importable GEX Train Cab example with Python's standard library."""

import json
import sys
from pathlib import Path
from textwrap import fill
from uuid import NAMESPACE_URL, uuid5
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from gremlin.rail_cab import AXIS_LABELS, BUTTON_LABELS, PROFILE_ID


WIDTH, HEIGHT = 1344, 668
BACKGROUND = "#172023"
FACE = "#202d30"
EDGE = "#43595a"
INK = "#f3eddf"
MUTED = "#a6bcba"
AMBER = "#f3be69"
BUTTON = "#344e5a"
ACTIVE = "#c77b2d"
PACKAGE = Path(__file__).with_name("GEX Train Cab.gexoverlay")


def build():
    widgets = []

    def widget(kind, name, x, y, w, h, *, label="", binding=None, **style):
        item = {
            "id": str(uuid5(NAMESPACE_URL, f"gex:train-cab/{name}")),
            "type": kind, "name": name, "label": label,
            "x": x, "y": y, "w": w, "h": h, "z": len(widgets),
            "style": style, "visible": True,
        }
        if binding:
            item["binding"] = binding
        widgets.append(item)

    def card(name, x, y, w, h, color=FACE):
        widget("shape", name, x, y, w, h, fill=color, border=EDGE, border_width=1, corner_radius=12)

    def label(name, text, x, y, w, h, *, size=13, color=INK):
        widget("label", name, x, y, w, h, label=text, font_size=size,
               font_color=color, fill="#00000000", border_enabled=False, border_width=0)

    def target(kind, index):
        return {"source": "vjoy", "maestro_profile_id": PROFILE_ID, "device_name": PROFILE_ID,
                "input_type": kind, "input_id": index}

    def button(index, x, y, w, h, caption=None, *, color=BUTTON, font=13):
        name = BUTTON_LABELS[index - 1]
        widget("button", name, x, y, w, h, label=caption or name,
               binding=target("button", index), fill=color, fill_on=ACTIVE, border=EDGE,
               border_on=AMBER, font_color=INK, font_size=font, corner_radius=6)

    def axis(index, kind, x, y, w, h, **style):
        widget(kind, AXIS_LABELS[index - 1], x, y, w, h, binding=target("axis", index),
               fill=BACKGROUND, border=EDGE, track="#101719", grid=EDGE, indicator=AMBER,
               fill_bar="#aa7134", show_label=False, **style)

    def lever(index, x, title, marks, detents=()):
        label(title + " heading", title, x, 106, 144, 31, size=15)
        axis(index, "axis_fader", x + 16, 155, 42, 222,
             orientation="vertical", radio_steps=9, axis_detents=detents)
        for y, text in marks:
            label(f"{title} at {y}", text, x + 60, y, 80, 25, size=11, color=MUTED)

    card("Enclosure", 10, 10, WIDTH - 20, HEIGHT - 20, BACKGROUND)
    label("Title", "GEX TRAIN CAB", 26, 26, 272, 42, size=28)
    label("Compatibility", "OPEN RAILS BUTTON LEGEND", 961, 31, 348, 32, size=14, color=MUTED)
    widget("shape", "Header divider", 28, 77, 1288, 2, fill=EDGE, border_enabled=False)

    card("Auxiliary controls", 28, 96, 331, 330)
    label("Display label", "CAB DISPLAY", 48, 109, 138, 22, size=12, color=MUTED)
    widget("segment_display", "Cab display", 48, 136, 138, 60,
           binding={"source": "telemetry", "telemetry_address": "/gex-rail/display/segments"},
           segment_layout="7", segment_count=3, segment_bitmask=True,
           fill="#101719", fill_on=AMBER, border=EDGE)
    widget("backlit_label", "Speaker status", 48, 203, 138, 30, label="SPEAKER",
           binding={"source": "telemetry", "telemetry_address": "/gex-rail/speaker-enabled"},
           fill=BACKGROUND, fill_on=AMBER, font_color=INK, font_size=12, backlight_default=False)
    button(35, 204, 136, 62, 40, "Gear +")
    button(36, 274, 136, 62, 40, "Gear −")
    button(37, 204, 184, 62, 50, "E-stop\nPush", color="#853c34")
    button(38, 274, 184, 62, 50, "E-stop\nPull", color="#853c34")
    for index, x in ((39, 48), (40, 123), (41, 198), (42, 273)):
        button(index, x, 247, 64, 52, {41: "Panto"}.get(index))
    label("Horn heading", "HORN", 48, 322, 82, 28, size=12, color=MUTED)
    button(43, 137, 319, 95, 55, "Forward")
    button(44, 240, 319, 95, 55, "Back")

    card("Drive controls", 371, 96, 610, 330)
    lever(1, 376, "Reverser", [(149, "Forward"), (252, "Neutral"), (353, "Reverse")], detents=(0,))
    lever(2, 527, "Throttle / Dynamic", [(149, "Full power"), (251, "Idle / Gate"), (274, "Setup"), (353, "Full dynamic")],
          detents=(0, -0.18))
    lever(3, 678, "Automatic Brake", [(149, "Release"), (245, "Service"), (315, "Full service"), (353, "Emergency")],
          detents=(-0.58, -1))
    lever(4, 829, "Independent Brake", [(149, "Release"), (353, "Full apply")])
    widget("shape", "Drive controls separator", 389, 389, 574, 1, fill=EDGE, border_enabled=False)

    card("Rotary controls", 993, 96, 323, 330)
    for index, y, positions in ((6, 120, ("Off", "Slow", "Fast")), (7, 214, ("Off", "Dim", "Bright"))):
        title = AXIS_LABELS[index - 1]
        label(title + " heading", title, 1010, y, 288, 25, size=15)
        axis(index, "axis_radio", 1013, y + 29, 282, 30, radio_steps=3)
        for column, text in enumerate(positions):
            label(f"{title} {text}", text, 1013 + column * 94, y + 62, 94, 19, size=12, color=MUTED)
    label("Bail-off heading", "Bail-Off", 1010, 312, 288, 25, size=15)
    axis(5, "axis_radio", 1013, 342, 282, 30, radio_steps=2, axis_rest=-1)
    label("Bail-off rest", "Rest", 1013, 376, 141, 21, size=12, color=MUTED)
    label("Bail-off held", "Hold to engage", 1154, 376, 141, 21, size=12, color=MUTED)

    card("Programmable keys", 28, 439, 1056, 198)
    label("Programmable heading", "PROGRAMMABLE KEYS", 47, 450, 206, 23, size=12, color=MUTED)
    for index, name in enumerate(BUTTON_LABELS[:28], 1):
        row, column = divmod(index - 1, 14)
        button(index, 45 + column * 74, 480 + row * 69, 69, 62,
               fill(name, width=10, break_long_words=False, break_on_hyphens=False), font=10)

    card("Camera controls", 1096, 439, 220, 198)
    label("Camera heading", "CAMERA", 1111, 450, 190, 23, size=12, color=MUTED)
    button(29, 1111, 481, 87, 35, "Zoom +")
    button(30, 1207, 481, 94, 35, "Zoom −")
    button(31, 1181, 522, 51, 32, "Up", font=11)
    button(34, 1125, 557, 51, 32, "Left", font=11)
    button(32, 1237, 557, 51, 32, "Right", font=11)
    button(33, 1181, 592, 51, 32, "Down", font=11)

    page_id = str(uuid5(NAMESPACE_URL, "gex:train-cab"))
    page = {
        "id": page_id, "name": "GEX Train Cab", "visible": True,
        "canvas": {
            "width": WIDTH, "height": HEIGHT, "background_mode": "websocket",
            "chroma_color": BACKGROUND, "interactive": True, "snap_to_grid": False,
        },
        "widgets": widgets,
    }
    return {
        "format": "gremlinex.overlay", "version": 2,
        "layout": {"version": 4, "active_page_id": page_id, "groups": {}, "pages": [page]},
    }


if __name__ == "__main__":
    manifest = json.dumps(build(), ensure_ascii=False, indent=2).encode("utf-8")
    with ZipFile(PACKAGE, "w") as archive:
        archive.writestr(ZipInfo("overlay.json"), manifest, compress_type=ZIP_DEFLATED)
