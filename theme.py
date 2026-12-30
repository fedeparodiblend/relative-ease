# SPDX-FileCopyrightText: 2023-2026 Fede Parodi
# SPDX-License-Identifier: GPL-3.0-or-later

"""Colors and sizes that match the interface.

Themes are reorganized from time to time, so every value has a fallback from the
default theme. A missing setting changes the looks, but does not cause errors.
"""

import math

PANEL = (0.24, 0.24, 0.24)
BUTTON = (0.33, 0.33, 0.33)
TEXT = (0.9, 0.9, 0.9)
CURVE = (0.18, 0.52, 1.0)
OUTLINE = (0.24, 0.24, 0.24, 1.0)
ROUNDNESS = 0.2
FONT_SIZE = 11.0


def unit_size(context):
    """Return the height of a button in pixels, which most sizes derive from."""
    system = context.preferences.system
    # Like Blender, halves are rounded up. The function of Python rounds them to even
    # numbers, which gives another size with a scale of 1.25. Blender has less precision,
    # so what is a half for it can be slightly less here.
    return math.floor(round(18.0 * system.ui_scale, 4) + 0.5) + 2.0 * system.pixel_size


def color(context, path, fallback):
    """Return a color of the theme, with as many channels as the fallback."""
    try:
        value = tuple(context.preferences.themes[0].path_resolve(path))
        channels = [float(channel) for channel in value[: len(fallback)]]
    except (IndexError, TypeError, ValueError):
        return fallback
    return tuple(channels) if len(channels) == len(fallback) else fallback


def roundness(context):
    """Return the radius of the corners of the buttons, relative to their height."""
    try:
        value = context.preferences.themes[0].path_resolve("user_interface.wcol_num.roundness")
        # The setting is relative to half of the height.
        return min(max(float(value), 0.0), 1.0) / 2.0
    except (IndexError, TypeError, ValueError):
        return ROUNDNESS


def font_size(context):
    """Return the size of the text of the buttons, in points."""
    try:
        return float(context.preferences.ui_styles[0].widget.points)
    except (AttributeError, IndexError, TypeError):
        return FONT_SIZE
