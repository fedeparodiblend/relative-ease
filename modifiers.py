# SPDX-FileCopyrightText: 2023-2026 Fede Parodi
# SPDX-License-Identifier: GPL-3.0-or-later

"""Keys held while a value of the panel is being dragged.

Blender only tells which keys are held to operators, and the callbacks of the
properties are not. Invoking an operator from them gives access to the last event.
"""

import sys
from typing import NamedTuple

import bpy
from bpy.types import Operator


class Modifiers(NamedTuple):
    mirror: bool = False
    keep_angle: bool = False
    is_cancelled: bool = False


_current = Modifiers()


class RELATIVE_EASE_OT_read_modifiers(Operator):
    bl_idname = "relative_ease.read_modifiers"
    bl_label = "Read Modifiers"
    bl_options = {'INTERNAL'}

    def invoke(self, _context, event):
        global _current
        # On macOS, Ctrl is left for the snapping of Blender's own values.
        _current = Modifiers(
            mirror=event.oskey if sys.platform == "darwin" else event.ctrl,
            keep_angle=event.alt,
            is_cancelled=event.type in {'ESC', 'RIGHTMOUSE'},
        )
        return {'CANCELLED'}


def read():
    """Return the `Modifiers` of the last event."""
    global _current
    _current = Modifiers()
    # There are no events in background mode.
    if not bpy.app.background:
        bpy.ops.relative_ease.read_modifiers('INVOKE_DEFAULT')
    return _current


def register():
    bpy.utils.register_class(RELATIVE_EASE_OT_read_modifiers)


def unregister():
    bpy.utils.unregister_class(RELATIVE_EASE_OT_read_modifiers)
