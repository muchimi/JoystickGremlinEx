"""Optional page module for SVG Annunciators.gexoverlay."""

from gremlin.overlay_api import on_annunciator_color


@on_annunciator_color("Pitot Heat")
def pitot_heat(ctx, state, pressed):
    """Use a green lens when heat is on. Keep the configured off and transition colors."""
    if state == "on":
        return "#36de92"
    return None
