# SPDX-FileCopyrightText: 2023-2026 Fede Parodi
# SPDX-License-Identifier: GPL-3.0-or-later

"""Curves that are saved to be used again, in any file.

They are kept in the folder that Blender gives to each extension, so they are
available in all the projects of the user and kept when updating the add-on.
"""

import json
import math
from pathlib import Path
from typing import NamedTuple

import bpy
from bpy.props import EnumProperty, IntProperty, StringProperty
from bpy.types import Operator, Panel

from . import easing, edits, preferences, read_mode, variations
from .operators import INTERPOLATIONS, KeyframeOperator

FILE_NAME = "presets.json"
FILE_VERSION = 1


class Preset(NamedTuple):
    """Curve with a name. Its values are the ones of the Bezier graph."""

    name: str
    influence_right: float
    height_right: float
    influence_left: float
    height_left: float

    def is_same_curve(self, other):
        """Return whether both curves look the same, whatever their names are."""
        return (
            abs(self.influence_right - other.influence_right) < easing.SAME_INFLUENCE
            and abs(self.influence_left - other.influence_left) < easing.SAME_INFLUENCE
            and abs(self.height_right - other.height_right) < easing.SAME_HEIGHT
            and abs(self.height_left - other.height_left) < easing.SAME_HEIGHT
        )


# Their names are the automatic ones: the influence of the left and right handles.
DEFAULTS = (
    Preset("88-66", 66.0, 0.0, 88.0, 0.0),
    Preset("66-88", 88.0, 0.0, 66.0, 0.0),
)

_presets = list(DEFAULTS)


def shown():
    """Return the presets, in the order of the panel."""
    return tuple(_presets)


def current(context):
    """Return the curve that the panel is showing, with an automatic name.

    The name has the influences of the left and right handles, like the simple view.
    The heights are not visible there, so they are not included.
    """
    settings = context.scene.relative_ease
    use_heights = context.workspace.relative_ease_show_graph
    left, right = settings.influence_left, settings.influence_right
    return Preset(
        name=f"{left:.0f}-{right:.0f}",
        influence_right=right,
        height_right=settings.graph_height_right if use_heights else 0.0,
        influence_left=left,
        height_left=settings.graph_height_left if use_heights else 0.0,
    )


# File


def _file_path(create=False):
    """Return the path of the file, or None if this is not running as an extension."""
    try:
        return Path(bpy.utils.extension_path_user(__package__, create=create)) / FILE_NAME
    except ValueError:
        return None


def _parse(data):
    """Return the presets of a file, or raise an exception if it is not valid."""
    presets = []
    for item in data["presets"]:
        right, left = item["right"], item["left"]
        if not all(math.isfinite(value) for value in (*right, *left)):
            raise ValueError("a value is not a number")
        presets.append(
            Preset(
                name=str(item["name"]),
                influence_right=min(max(float(right[0]), 0.0), 100.0),
                height_right=float(right[1]),
                influence_left=min(max(float(left[0]), 0.0), 100.0),
                height_left=float(left[1]),
            )
        )
    return presets


def load():
    """Read the presets again, in case another Blender window has changed them."""
    path = _file_path()
    if path is None:
        return
    try:
        _presets[:] = _parse(json.loads(path.read_text(encoding="utf-8")))
    except FileNotFoundError:
        _presets[:] = DEFAULTS
    except (OSError, ValueError, KeyError, TypeError, IndexError) as error:
        print(f"Relative Ease: the presets could not be read from {path}: {error}")
        # Keep the file, as it would be replaced when saving.
        try:
            path.replace(path.with_suffix(".json.bak"))
        except OSError:
            pass


def _save(operator):
    """Write the presets. They still work until closing Blender if it is not possible."""
    path = _file_path(create=True)
    if path is None:
        return
    data = {
        "version": FILE_VERSION,
        "presets": [
            {
                "name": preset.name,
                "right": [round(preset.influence_right, 4), round(preset.height_right, 4)],
                "left": [round(preset.influence_left, 4), round(preset.height_left, 4)],
            }
            for preset in _presets
        ],
    }
    temporary = path.with_suffix(".json.tmp")
    try:
        # Replacing the file at the end keeps the old one if something fails.
        temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        temporary.replace(path)
    except OSError as error:
        operator.report({'WARNING'}, f"The presets could not be saved: {error}")


# Operators


class RELATIVE_EASE_OT_apply_preset(KeyframeOperator, Operator):
    bl_idname = "relative_ease.apply_preset"
    bl_label = "Apply Preset"
    bl_description = "Right-click for options"

    index: IntProperty(options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def description(cls, _context, properties):
        if not 0 <= properties.index < len(_presets):
            return cls.bl_description
        return f"{_presets[properties.index].name}\n{cls.bl_description}"

    @classmethod
    def poll(cls, context):
        # Without F-curves, the preset is still shown in the graph.
        return context.area is not None and context.area.type in {
            'GRAPH_EDITOR',
            'DOPESHEET_EDITOR',
        }

    def execute(self, context):
        if not 0 <= self.index < len(_presets):
            return {'CANCELLED'}
        preset = _presets[self.index]
        settings = context.scene.relative_ease
        with edits.live_update_disabled():
            for side in ("right", "left"):
                for name in ("influence", "height"):
                    value = getattr(preset, f"{name}_{side}")
                    setattr(settings, f"graph_{name}_{side}", value)
        variations.clear()
        read_mode.redraw_sidebars(context)
        # Choosing a preset to edit it does not need a selection.
        if getattr(context, "editable_fcurves", None) is not None and easing.selected_keyframes(
            context, "visible_fcurves"
        ):
            self.run(context, edits.apply_graph)
        return {'FINISHED'}


class RELATIVE_EASE_OT_save_preset(Operator):
    bl_idname = "relative_ease.save_preset"
    bl_label = "Save Preset"
    bl_description = "Save the current curve as a preset"
    bl_options = {'INTERNAL'}

    def execute(self, context):
        load()
        preset = current(context)
        for other in _presets:
            if preset.is_same_curve(other):
                self.report({'INFO'}, f'This curve is already saved as "{other.name}"')
                return {'CANCELLED'}
        _presets.append(preset)
        _save(self)
        read_mode.redraw_sidebars(context)
        return {'FINISHED'}


class PresetOperator:
    """Mix-in for the operators that change a preset."""

    bl_options = {'INTERNAL'}

    index: IntProperty(options={'HIDDEN', 'SKIP_SAVE'})

    def execute(self, context):
        if not 0 <= self.index < len(_presets):
            return {'CANCELLED'}
        # Its position may have changed in another Blender window.
        preset = _presets[self.index]
        load()
        if preset not in _presets:
            self.report({'WARNING'}, "The preset was changed in another Blender window")
            read_mode.redraw_sidebars(context)
            return {'CANCELLED'}
        self.change(context, _presets.index(preset))
        _save(self)
        read_mode.redraw_sidebars(context)
        return {'FINISHED'}

    def change(self, context, index):
        raise NotImplementedError


class RELATIVE_EASE_OT_rename_preset(PresetOperator, Operator):
    bl_idname = "relative_ease.rename_preset"
    bl_label = "Rename Preset"
    bl_description = "Rename this preset"

    name: StringProperty(name="Name", options={'SKIP_SAVE'})

    def invoke(self, context, _event):
        if not 0 <= self.index < len(_presets):
            return {'CANCELLED'}
        self.name = _presets[self.index].name
        return context.window_manager.invoke_props_dialog(self)

    def draw(self, _context):
        row = self.layout.row()
        row.activate_init = True
        row.prop(self, "name", text="")

    def change(self, _context, index):
        name = self.name.strip()
        if name:
            _presets[index] = _presets[index]._replace(name=name)


class RELATIVE_EASE_OT_replace_preset(PresetOperator, Operator):
    bl_idname = "relative_ease.replace_preset"
    bl_label = "Replace with Current Curve"
    bl_description = "Save the current curve in this preset"

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def change(self, context, index):
        old, new = _presets[index], current(context)
        if old.name != f"{old.influence_left:.0f}-{old.influence_right:.0f}":
            new = new._replace(name=old.name)
        _presets[index] = new


class RELATIVE_EASE_OT_move_preset(PresetOperator, Operator):
    bl_idname = "relative_ease.move_preset"
    bl_label = "Move Preset"
    bl_description = "Move this preset"

    direction: EnumProperty(
        items=(('LEFT', "Left", ""), ('RIGHT', "Right", "")), options={'HIDDEN', 'SKIP_SAVE'}
    )

    def change(self, _context, index):
        target = index + (1 if self.direction == 'RIGHT' else -1)
        if 0 <= target < len(_presets):
            _presets.insert(target, _presets.pop(index))


class RELATIVE_EASE_OT_delete_preset(PresetOperator, Operator):
    bl_idname = "relative_ease.delete_preset"
    bl_label = "Delete Preset"
    bl_description = "Delete this preset"

    def invoke(self, context, event):
        if not 0 <= self.index < len(_presets):
            return {'CANCELLED'}
        return context.window_manager.invoke_confirm(
            self,
            event,
            title="Delete Preset",
            message=f'Delete "{_presets[self.index].name}"? This cannot be undone',
            confirm_text="Delete",
        )

    def change(self, _context, index):
        del _presets[index]


class RELATIVE_EASE_OT_restore_presets(Operator):
    bl_idname = "relative_ease.restore_presets"
    bl_label = "Restore Defaults"
    bl_description = "Return the presets and these options to how they were at first"
    bl_options = {'INTERNAL'}

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(
            self,
            event,
            title="Restore Defaults",
            message="Your own presets will be deleted. This cannot be undone",
            confirm_text="Restore",
            icon='WARNING',
        )

    def execute(self, context):
        _presets[:] = DEFAULTS
        _save(self)
        preferences.reset_presets(context)
        read_mode.redraw_sidebars(context)
        return {'FINISHED'}


class RELATIVE_EASE_OT_hide_interpolation(Operator):
    bl_idname = "relative_ease.hide_interpolation"
    bl_label = "Hide"
    bl_description = "Show it again from the menu next to the title"
    bl_options = {'INTERNAL'}

    type: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return preferences.get(context) is not None

    def execute(self, context):
        option = preferences.interpolation_option(self.type)
        if not hasattr(preferences.get(context), option):
            return {'CANCELLED'}
        setattr(preferences.get(context), option, False)
        return {'FINISHED'}


# Menus


class RELATIVE_EASE_PT_preset_options(Panel):
    """Options of the presets. Unlike a menu, it stays open after changing one."""

    bl_idname = "RELATIVE_EASE_PT_preset_options"
    bl_label = "Preset Options"
    bl_description = "Size, names and presets that are shown"
    # Panels that are only opened from a button do not belong to an editor.
    bl_space_type = 'TOPBAR'
    bl_region_type = 'HEADER'
    bl_ui_units_x = 11

    def draw(self, context):
        layout = self.layout
        addon_preferences = preferences.get(context)
        if addon_preferences is not None:
            col = layout.column()
            col.label(text="Thumbnails")
            col.row(align=True).prop(addon_preferences, "thumbnail_size", expand=True)
            row = col.row()
            row.enabled = addon_preferences.thumbnail_size in preferences.SIZES_WITH_NAMES
            row.prop(addon_preferences, "show_names")
            col = layout.column()
            col.label(text="Native Blender Interpolations")
            grid = col.grid_flow(row_major=True, columns=2, even_columns=True)
            for identifier, _name, _description in INTERPOLATIONS:
                grid.prop(addon_preferences, preferences.interpolation_option(identifier))
        layout.operator_context = 'INVOKE_DEFAULT'
        layout.operator("relative_ease.restore_presets", icon='LOOP_BACK')


def open_menu(context, index):
    """Open the menu with the actions for a preset."""
    context.window_manager.popup_menu(
        lambda menu, _context: _draw_actions(menu.layout, index), title=_presets[index].name
    )


def open_interpolation_menu(context, identifier):
    """Open the menu of an interpolation of Blender, which cannot be edited."""
    title = next(name for other, name, _description in INTERPOLATIONS if other == identifier)
    context.window_manager.popup_menu(
        lambda menu, _context: _draw_interpolation_actions(menu.layout, identifier), title=title
    )


def draw_context_menu(menu, context):
    """Add the actions for a button to the menu that Blender opens on all of them.

    The buttons have their own menu, but not when the panel is too narrow for the curves.
    """
    button = getattr(context, "button_operator", None)
    identifier = button.bl_rna.identifier if button is not None else ""
    if identifier == "RELATIVE_EASE_OT_apply_preset":
        menu.layout.separator()
        _draw_actions(menu.layout, button.index)
    elif identifier == "RELATIVE_EASE_OT_set_interpolation":
        menu.layout.separator()
        _draw_interpolation_actions(menu.layout, button.type)


def _draw_interpolation_actions(layout, identifier):
    layout.operator("relative_ease.hide_interpolation", icon='HIDE_OFF').type = identifier


def _draw_actions(layout, index):
    layout.operator_context = 'INVOKE_DEFAULT'
    layout.operator("relative_ease.rename_preset", text="Rename...").index = index
    layout.operator("relative_ease.replace_preset").index = index
    for direction, text, is_possible in (
        ('LEFT', "Move Left", index > 0),
        ('RIGHT', "Move Right", index < len(_presets) - 1),
    ):
        row = layout.row()
        row.enabled = is_possible
        properties = row.operator("relative_ease.move_preset", text=text)
        properties.index, properties.direction = index, direction
    layout.operator("relative_ease.delete_preset", text="Delete", icon='TRASH').index = index


_classes = (
    RELATIVE_EASE_OT_apply_preset,
    RELATIVE_EASE_OT_save_preset,
    RELATIVE_EASE_OT_rename_preset,
    RELATIVE_EASE_OT_replace_preset,
    RELATIVE_EASE_OT_move_preset,
    RELATIVE_EASE_OT_delete_preset,
    RELATIVE_EASE_OT_restore_presets,
    RELATIVE_EASE_OT_hide_interpolation,
    RELATIVE_EASE_PT_preset_options,
)


def register():
    for cls in _classes:
        bpy.utils.register_class(cls)
    bpy.types.UI_MT_button_context_menu.prepend(draw_context_menu)
    load()


def unregister():
    bpy.types.UI_MT_button_context_menu.remove(draw_context_menu)
    for cls in reversed(_classes):
        bpy.utils.unregister_class(cls)
    _presets[:] = DEFAULTS
