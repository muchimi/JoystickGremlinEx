# Copyright (C) 2026 EMCS (Gremlin Ex (GEX) contributions)
#
# Written for Gremlin Ex by Muchimi
# Some portions are derived from the original 2019 Joystick Gremlin by Lionel Ott and other contributors.
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program. If not, see <https://www.gnu.org/licenses/>.


def offer_windows_theme(config, version: str, confirm) -> bool:
    """Offer to replace a mismatched fixed theme once per patch."""
    preference = config.theme
    if config.has_startup_theme_override or preference not in ("light", "dark"):
        return False
    prompted = config.windows_theme_prompt_versions
    if version in prompted:
        return False
    windows = theme()
    if preference == windows.casefold():
        return False

    accepted = confirm(
        prompt="Use the Windows theme for GEX?",
        informative_text=(
            f"GEX is set to {preference.title()} and Windows apps use {windows}. "
            "Choose Yes to follow Windows now and each time GEX starts. "
            f"Choose No to keep {preference.title()}."
        ),
    )
    config.windows_theme_prompt_versions = [*prompted, version]
    if accepted:
        config.theme = "auto"
    return accepted


def is_dark(preference: str) -> bool:
    """Resolve the Windows app theme at launch without saving it as a preference."""
    if preference in ("light", "dark"):
        return preference == "dark"
    return theme() == "Dark"


def theme():
    ''' queries registry to determine the windows personalization mode:
    
    :returns "Dark" if dark mode
    :returns "Light" if not dark mode
    
    '''
    from winreg import HKEY_CURRENT_USER as hkey
    from winreg import OpenKey as getKey
    from winreg import QueryValueEx as getSubkeyValue
    try:
        key = getKey(hkey, "Software\\Microsoft\\Windows\\CurrentVersion\\Themes\\Personalize")
        subkey = getSubkeyValue(key, "AppsUseLightTheme")[0]
    except FileNotFoundError:
        subkey = 1
    if subkey == 0:
        return "Dark"
    return "Light"
