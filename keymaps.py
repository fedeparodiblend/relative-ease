# SPDX-FileCopyrightText: 2023-2026 Fede Parodi
# SPDX-License-Identifier: GPL-3.0-or-later

"""Events that the sidebar of the animation editors listens to.

The operators check that the mouse is in the right place, and let the events
through otherwise.
"""

import bpy

KEYMAPS = (
    ("Graph Editor Generic", 'GRAPH_EDITOR'),
    ("Dopesheet Generic", 'DOPESHEET_EDITOR'),
)

ITEMS = (
    ("relative_ease.hover_graph", 'MOUSEMOVE', 'ANY', {"any": True}),
    ("relative_ease.use_graph", 'LEFTMOUSE', 'PRESS', {"any": True}),
    ("relative_ease.use_graph", 'LEFTMOUSE', 'DOUBLE_CLICK', {"any": True}),
    ("relative_ease.graph_menu", 'RIGHTMOUSE', 'PRESS', {}),
    ("relative_ease.hold_to_read", 'LEFT_ALT', 'PRESS', {"any": True}),
    ("relative_ease.hold_to_read", 'RIGHT_ALT', 'PRESS', {"any": True}),
    # The key may already be held when the mouse enters the sidebar.
    ("relative_ease.hold_to_read", 'MOUSEMOVE', 'ANY', {"alt": True}),
)

_registered_items = []


def register():
    # There is no add-on key configuration in background mode.
    keyconfig = bpy.context.window_manager.keyconfigs.addon
    if keyconfig is None:
        return
    for name, space_type in KEYMAPS:
        keymap = keyconfig.keymaps.new(name=name, space_type=space_type)
        for operator, event_type, value, modifiers in ITEMS:
            item = keymap.keymap_items.new(operator, event_type, value, **modifiers)
            _registered_items.append((keymap, item))


def unregister():
    for keymap, item in _registered_items:
        keymap.keymap_items.remove(item)
    _registered_items.clear()
