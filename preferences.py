# SPDX-FileCopyrightText: 2023-2026 Fede Parodi
# SPDX-License-Identifier: GPL-3.0-or-later

"""Preferences of the add-on, shown below it in the list of add-ons."""

import bpy
from bpy.props import BoolProperty, EnumProperty
from bpy.types import AddonPreferences

from . import read_mode

# Options that are shown here and in the *Settings* of the panel.
SETTINGS = ("keep_ease", "show_percentages")
DEFAULT_SIZE = 'LARGE'
# Sizes with enough space for the names of the presets.
SIZES_WITH_NAMES = {'LARGE'}
# Types of `relative_ease.set_interpolation` that are shown at first.
DEFAULT_INTERPOLATIONS = ('EXPO_A', 'EXPO_B')
# Options of the presets, which have their own menu.
PRESET_OPTIONS = (
    "thumbnail_size",
    "show_names",
    "show_expo_a",
    "show_expo_b",
    "show_elastic",
    "show_bounce",
)


def _update(_self, context):
    # It can be changed from the graph too, and has to be saved with the rest.
    context.preferences.is_dirty = True
    read_mode.redraw_sidebars(context)


def _update_keep_ease(self, context):
    # That module needs this one.
    from . import keep_ease

    keep_ease.update_shortcuts()
    _update(self, context)


def _interpolation_property(identifier, name):
    return BoolProperty(
        name=name,
        description="Show this interpolation of Blender in the presets",
        default=identifier in DEFAULT_INTERPOLATIONS,
        update=_update,
    )


class RelativeEasePreferences(AddonPreferences):
    bl_idname = __package__

    keep_ease: BoolProperty(
        name="Keep Ease on Move",
        description="Keep the influence of the handles when moving or stretching keyframes",
        default=True,
        update=_update_keep_ease,
    )

    show_percentages: BoolProperty(
        name="Show Values as Percentages",
        description="Show influences from 0 to 100%. Otherwise, they go from 0 to 1, and the "
        "Bezier Graph has the same values as cubic-bezier() in CSS",
        default=True,
        update=_update,
    )

    # The options of the presets are only in their section of the panel.

    thumbnail_size: EnumProperty(
        name="Thumbnail Size",
        description="Size of the presets",
        items=(
            ('SMALL', "Small", "Small thumbnails"),
            ('MEDIUM', "Medium", "Medium thumbnails"),
            ('LARGE', "Large", "Large thumbnails"),
        ),
        default=DEFAULT_SIZE,
        update=_update,
    )
    show_names: BoolProperty(
        name="Show Names",
        description="Show the name of each preset below its curve. Only for large thumbnails",
        default=True,
        update=_update,
    )
    # One for each type of `relative_ease.set_interpolation`.
    show_expo_a: _interpolation_property('EXPO_A', "Expo In")
    show_expo_b: _interpolation_property('EXPO_B', "Expo Out")
    show_elastic: _interpolation_property('ELASTIC', "Elastic")
    show_bounce: _interpolation_property('BOUNCE', "Bounce")

    def draw(self, _context):
        col = self.layout.column()
        for name in SETTINGS:
            col.prop(self, name)


def get(context):
    """Return the preferences, or None if the add-on is loaded without enabling it."""
    addon = context.preferences.addons.get(__package__)
    return addon and addon.preferences


def show_percentages(context):
    """Return whether the influences are percentages, instead of going from 0 to 1."""
    return getattr(get(context), "show_percentages", True)


def thumbnail_size(context):
    """Return the identifier of the size of the presets."""
    return getattr(get(context), "thumbnail_size", DEFAULT_SIZE)


def show_names(context):
    """Return whether the names of the presets are below their curves."""
    is_possible = thumbnail_size(context) in SIZES_WITH_NAMES
    return is_possible and getattr(get(context), "show_names", True)


def interpolation_option(identifier):
    """Return the name of the option that shows an interpolation of Blender."""
    return f"show_{identifier.lower()}"


def shows_interpolation(context, identifier):
    """Return whether an interpolation of Blender is among the presets."""
    is_default = identifier in DEFAULT_INTERPOLATIONS
    return getattr(get(context), interpolation_option(identifier), is_default)


def reset_presets(context):
    """Return the options of the presets to their defaults."""
    addon_preferences = get(context)
    if addon_preferences is None:
        return
    for name in PRESET_OPTIONS:
        addon_preferences.property_unset(name)
    context.preferences.is_dirty = True


def keep_ease(context):
    """Return whether moving keyframes keeps their easing.

    It does not without preferences, as there would be no way to disable it.
    """
    return getattr(get(context), "keep_ease", False)


def register():
    bpy.utils.register_class(RelativeEasePreferences)


def unregister():
    bpy.utils.unregister_class(RelativeEasePreferences)
