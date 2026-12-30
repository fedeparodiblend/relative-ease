# SPDX-FileCopyrightText: 2023-2026 Fede Parodi
# SPDX-License-Identifier: GPL-3.0-or-later

"""Set keyframe easing with percentages relative to the neighboring keyframes."""

from . import (
    clipboard,
    curve_widget,
    drawing,
    edits,
    keep_ease,
    keymaps,
    modifiers,
    operators,
    panels,
    preferences,
    presets,
    preview,
    properties,
    read_mode,
    thumbnails,
    variations,
)

_modules = (
    preferences,
    drawing,
    preview,
    variations,
    modifiers,
    edits,
    properties,
    operators,
    clipboard,
    keep_ease,
    read_mode,
    presets,
    thumbnails,
    curve_widget,
    panels,
    keymaps,
)


def register():
    for module in _modules:
        module.register()


def unregister():
    for module in reversed(_modules):
        module.unregister()
