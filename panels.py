# SPDX-FileCopyrightText: 2023-2026 Fede Parodi
# SPDX-License-Identifier: GPL-3.0-or-later

"""Sidebar panels for the animation editors."""

import blf
import bpy
from bpy.props import EnumProperty
from bpy.types import Operator, Panel

from . import clipboard, curve_widget, drawing, preferences, read_mode, theme, thumbnails
from .properties import SECTIONS


HANDLE_BUTTONS = (
    ('FLAT', "Flat", 'HANDLE_ALIGNED'),
    ('VECTOR', "Vector", 'HANDLE_VECTOR'),
    ('AUTO', "Auto Smooth", 'HANDLE_AUTO'),
    ('AUTO_CLAMPED', "Auto Clamped", 'HANDLE_AUTOCLAMPED'),
)


# Width of the arrow of the titles, and position of their text.
ARROW_WIDTH = 0.6
TITLE_MARGIN = 0.75
# Space for the buttons at the end of a title.
TITLE_BUTTONS_WIDTH = 3.0


def text_width(context, text):
    """Return the width of a text in units of the layout, with some space around it.

    Without the space, some interface scales would shorten the text.
    """
    blf.size(0, theme.font_size(context) * context.preferences.system.ui_scale)
    return blf.dimensions(0, text)[0] / theme.unit_size(context) + 0.5


def draw_title(context, layout, title, is_open, operator, **properties):
    """Draw a title that opens or closes what is below. Returns the row that contains it.

    The sections of Blender have a wider margin. Buttons center their text and leave a
    margin around it, so these ones are as wide as their content, to align the titles
    with the buttons of the panel.
    """
    header = layout.row()
    row = header.row(align=True)
    row.alignment = 'LEFT'
    row.emboss = 'NONE'
    arrow = row.row(align=True)
    arrow.ui_units_x = ARROW_WIDTH
    text = row.row(align=True)
    text.ui_units_x = text_width(context, title)
    for button in (
        arrow.operator(operator, text="", icon='DOWNARROW_HLT' if is_open else 'RIGHTARROW'),
        text.operator(operator, text=title),
    ):
        for name, value in properties.items():
            setattr(button, name, value)
    return header


def draw_title_detail(context, header, title, detail):
    """Draw a text next to a title, without moving what is around it."""
    available = curve_widget.content_width(context) / drawing.ROW_HEIGHT
    available -= ARROW_WIDTH + text_width(context, title) + TITLE_BUTTONS_WIDTH
    if available < 1.0:
        return
    row = header.row()
    row.alignment = 'LEFT'
    row.ui_units_x = min(text_width(context, detail), available)
    row.label(text=detail, translate=False)


def draw_section(context, layout, name, title):
    """Draw the title of a section. Returns its header, and whether it is open."""
    is_open = getattr(context.workspace, f"relative_ease_show_{name}")
    header = draw_title(
        context, layout, title, is_open, "relative_ease.toggle_section", section=name
    )
    return header, is_open


def draw_presets(context, layout):
    """Draw the easings that are applied to whole segments."""
    col = layout.column()
    header, is_open = draw_section(context, col, "presets", "Presets")
    if not is_open:
        return
    # Tooltips take a while to appear, and add-ons cannot change it.
    name = "" if preferences.show_names(context) else thumbnails.hovered_name(context)
    if name:
        draw_title_detail(context, header, "Presets", name)
    row = header.row(align=True)
    row.alignment = 'RIGHT'
    row.emboss = 'NONE'
    row.operator("relative_ease.save_preset", text="", icon='ADD')
    row.popover("RELATIVE_EASE_PT_preset_options", text="", icon='DOWNARROW_HLT')
    thumbnails.draw_layout(
        context, col, curve_widget.content_width(context), curve_widget.fits(context)
    )


def draw_handles(context, layout):
    """Draw the types of handles that change the curve on their own."""
    col = layout.column()
    _header, is_open = draw_section(context, col, "handles", "Handles")
    if not is_open:
        return
    grid = col.grid_flow(row_major=True, columns=2, even_columns=True, align=True)
    for shape, text, icon in HANDLE_BUTTONS:
        grid.operator("relative_ease.set_handles", text=text, icon=icon).shape = shape


def draw_clipboard(context, layout):
    col = layout.column()
    _header, is_open = draw_section(context, col, "clipboard", "Copy & Paste")
    if not is_open:
        return
    row = col.row(align=True)
    row.operator("relative_ease.copy")
    row.operator("relative_ease.paste")
    count = clipboard.size()
    if count:
        col.label(text=f"Copied keyframes: {count}")


def draw_settings(context, layout):
    """Draw the preferences of the add-on, to have them at hand."""
    addon_preferences = preferences.get(context)
    if addon_preferences is None:
        return
    col = layout.column()
    _header, is_open = draw_section(context, col, "settings", "Settings")
    if not is_open:
        return
    row = col.row(align=True)
    # Align the checkboxes with the title.
    margin = row.row()
    margin.ui_units_x = TITLE_MARGIN
    margin.label(text="")
    col = row.column()
    for name in preferences.SETTINGS:
        col.prop(addon_preferences, name)


class RELATIVE_EASE_OT_toggle_section(Operator):
    bl_idname = "relative_ease.toggle_section"
    bl_label = "Toggle Section"
    bl_description = "Show or hide this section"
    bl_options = {'INTERNAL'}

    section: EnumProperty(items=[(name, name.title(), "") for name in SECTIONS])

    def execute(self, context):
        name = f"relative_ease_show_{self.section}"
        setattr(context.workspace, name, not getattr(context.workspace, name))
        read_mode.redraw_sidebars(context)
        return {'FINISHED'}


def value_names(show_graph, show_percentages):
    """Return the names of the properties below the widget."""
    if not show_graph:
        name = "percentage" if show_percentages else "factor"
        return (f"{name}_left", f"{name}_right")
    if not show_percentages:
        return ("graph_x1", "graph_y1", "graph_x2", "graph_y2")
    return (
        "graph_percentage_right",
        "shown_height_right",
        "graph_percentage_left",
        "shown_height_left",
    )


class RelativeEasePanel:
    """Layout shared by the panels of every editor."""

    bl_label = "Relative Ease"
    bl_region_type = 'UI'
    bl_category = curve_widget.PANEL_CATEGORY

    def draw_header(self, context):
        curve_widget.begin_panel(context)

    def draw(self, context):
        layout = self.layout
        settings = context.scene.relative_ease

        show_graph = context.workspace.relative_ease_show_graph
        toggle = curve_widget.RELATIVE_EASE_OT_toggle_graph
        draw_title(context, layout, toggle.bl_label, show_graph, toggle.bl_idname)
        show_widget = curve_widget.fits(context)
        col = curve_widget.draw_layout(context, layout) if show_widget else layout.column(align=True)
        # The values would not be readable side by side on a narrow panel.
        row = col.row(align=True) if show_widget else col.column(align=True)
        for name in value_names(show_graph, preferences.show_percentages(context)):
            cell = row.row(align=True)
            if show_widget and "percentage" in name:
                # The widget draws the background of the percentages.
                cell.emboss = 'NONE'
            cell.prop(settings, name, text="")
        col.operator(
            "relative_ease.set_graph" if show_graph else "relative_ease.set_influence",
            text="Read" if read_mode.is_active() else "Set",
        )

        draw_presets(context, layout)
        draw_handles(context, layout)
        draw_clipboard(context, layout)
        draw_settings(context, layout)


class GRAPH_PT_relative_ease(RelativeEasePanel, Panel):
    bl_space_type = 'GRAPH_EDITOR'


class DOPESHEET_PT_relative_ease(RelativeEasePanel, Panel):
    bl_space_type = 'DOPESHEET_EDITOR'

    @classmethod
    def poll(cls, context):
        # The other modes have no F-curves.
        return context.space_data.mode in {'DOPESHEET', 'TIMELINE', 'ACTION', 'SHAPEKEY'}


_classes = (
    RELATIVE_EASE_OT_toggle_section,
    GRAPH_PT_relative_ease,
    DOPESHEET_PT_relative_ease,
)


def register():
    for cls in _classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(_classes):
        bpy.utils.unregister_class(cls)
