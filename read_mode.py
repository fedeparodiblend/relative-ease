# SPDX-FileCopyrightText: 2023-2026 Fede Parodi
# SPDX-License-Identifier: GPL-3.0-or-later

"""Show in the panel that clicks read the easing while Alt is held.

Panels are not told which keys are held, so an operator follows the key from the
moment it is pressed until it is released.
"""

import bpy
from bpy.types import Operator

_is_active = False
_is_paused = False


def is_active():
    """Return whether the panel should show that clicks read the easing."""
    return _is_active and not _is_paused


def set_paused(value):
    """Ignore the key, for actions where it has another meaning."""
    global _is_paused
    _is_paused = value


def redraw_sidebars(context):
    """Redraw the sidebars that can contain the panel."""
    for window in context.window_manager.windows:
        for area in window.screen.areas:
            if area.type in {'GRAPH_EDITOR', 'DOPESHEET_EDITOR'}:
                for region in area.regions:
                    if region.type == 'UI':
                        region.tag_redraw()


class RELATIVE_EASE_OT_hold_to_read(Operator):
    """Follow the Alt key. All the events are passed through."""

    bl_idname = "relative_ease.hold_to_read"
    bl_label = "Hold to Read"
    bl_options = {'INTERNAL'}

    @classmethod
    def poll(cls, context):
        return not _is_active and context.region is not None and context.region.type == 'UI'

    def invoke(self, context, _event):
        self.set_active(context, True)
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL', 'PASS_THROUGH'}

    def modal(self, context, event):
        # Events are not received during the actions that pause it.
        if _is_paused and event.type != 'TIMER':
            set_paused(False)
            redraw_sidebars(context)
        # The release is not received if it happens in another application.
        if event.alt and event.type != 'WINDOW_DEACTIVATE':
            return {'PASS_THROUGH'}
        self.set_active(context, False)
        return {'FINISHED', 'PASS_THROUGH'}

    def cancel(self, context):
        self.set_active(context, False)

    @staticmethod
    def set_active(context, value):
        global _is_active
        _is_active = value
        set_paused(False)
        redraw_sidebars(context)


def register():
    bpy.utils.register_class(RELATIVE_EASE_OT_hold_to_read)


def unregister():
    global _is_active
    bpy.utils.unregister_class(RELATIVE_EASE_OT_hold_to_read)
    _is_active = False
    set_paused(False)
