# SPDX-FileCopyrightText: 2023-2026 Fede Parodi
# SPDX-License-Identifier: GPL-3.0-or-later

"""Curves that the graph shows for a moment behind its own one.

The graph has a single curve, but the selected keyframes can have different ones.
Changing one of its values, or reading the easing, shows them too.
"""

import time

import bpy

from . import read_mode
from .graph import segment_positions

# Seconds that they stay visible after the last edit.
DURATION = 1.0

# Curves that can be told apart, and segments to look for them in.
MAX_CURVES = 8
MAX_SEGMENTS = 200

# Positions of the handles of each curve, for a single area.
_curves = []
_area = None
_expiration = 0.0


def show(context, shapes):
    """Show some `SegmentHandles`, unless all of them are the same."""
    global _area, _expiration
    if len(shapes) < 2 or context.area is None:
        clear()
        return
    _curves[:] = [segment_positions(handles) for handles in shapes[:MAX_CURVES]]
    _area = context.area.as_pointer()
    _expiration = time.monotonic() + DURATION
    if not bpy.app.timers.is_registered(_expire):
        bpy.app.timers.register(_expire, first_interval=DURATION)


def shown(area):
    """Return the positions of the right and left handles of each curve of an area."""
    return _curves if area == _area else []


def clear():
    _curves.clear()


def _expire():
    remaining = _expiration - time.monotonic()
    if _curves and remaining > 0.0:
        return remaining
    if _curves:
        clear()
        read_mode.redraw_sidebars(bpy.context)
    return None


def register():
    """Nothing to do: the timer starts with the first curves."""


def unregister():
    if bpy.app.timers.is_registered(_expire):
        bpy.app.timers.unregister(_expire)
    clear()
