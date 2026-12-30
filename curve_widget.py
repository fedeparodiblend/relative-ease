# SPDX-FileCopyrightText: 2023-2026 Fede Parodi
# SPDX-License-Identifier: GPL-3.0-or-later

"""Interactive handles for the sidebar, with or without an easing curve.

Blender's layouts cannot contain custom drawing. The panel reserves an empty
space instead, with a small color marker in its center, and the curve is drawn
over it once the sidebar is ready. Reading the marker back from the screen gives
the position of the space whatever the panels above it are.

There are two views. The graph represents the segment between two keyframes, from
(0, 0) to (1, 1). The simple view represents a keyframe between its two handles, which
are horizontal and only have an influence. Dragging a handle edits that handle of the
selected keyframes, and clicking the curve or the keyframe applies both.
"""

import math
import sys
from typing import NamedTuple

import bpy
import bpy.utils.previews
import gpu
from bpy.types import Menu, Operator, SpaceDopeSheetEditor, SpaceGraphEditor, Window

from . import (
    drawing,
    easing,
    edits,
    operators,
    preferences,
    read_mode,
    theme,
    thumbnails,
    variations,
)
from .graph import (
    KEYFRAMES,
    OPPOSITE,
    curve_points,
    distance_to_line,
    handle_position,
    is_on_keyframe,
    is_visible,
    limit_height,
    mirror_handle,
    project_on_handle,
    set_handle_position,
    snap_to_keyframes,
    visible_position,
)

# Category of the panel that contains the widget.
PANEL_CATEGORY = "Relative Ease"

# Lengths are in the units of `drawing.ROW_HEIGHT`.
GRAPH_ROWS = 8
SIMPLE_ROWS = 1.7
# Part of the last row that is taken by the button that joins the values below.
JOINT_ROWS = 0.2
MARGIN_LEFT = 16
MARGIN_RIGHT = 36
# Nothing is drawn on narrower panels, where the buttons are too small to be used.
MIN_CONTENT_WIDTH = 96
# The layout rounds the margins, by less than this.
EDGE_TOLERANCE = 4
# Distance from the bottom of a value to a place without text.
VALUE_INSET = 1.5
MARKER_X = 25
MARKER_SIZE = 16
PADDING = 10
KEYFRAME_RADIUS = 3
BUTTON_RADIUS = 5
BUTTON_RADIUS_HOVER = 6.5
BUTTON_RADIUS_PRESSED = 4
HANDLE_RADIUS = 4.5
HANDLE_RADIUS_HOVER = 5.5
CURVE_WIDTH = 2
CURVE_WIDTH_HOVER = 3.5
CURVE_WIDTH_PRESSED = 1.5
HANDLE_WIDTH = 1.25
VARIATION_WIDTH = 1.25
VARIATION_OPACITY = 0.35
HANDLE_REACH = 14
CURVE_REACH = 9
# A handle leaves a line a bit further than where it is attracted to it, so that it
# does not jump between both places with small movements.
SNAP_REACH = 6
SNAP_RELEASE = 8

GRID_DIVISIONS = 4

MARKER_COLOR = (1.0, 0.0, 1.0, 1.0)

# How much darker than the panel the background is, and how much lighter than the
# background the grid is.
BACKGROUND_SHADE = 0.03
GRID_SHADE = 0.08
# How close to the color of the text the curves of the presets of the user are.
CUSTOM_PRESET_CONTRAST = 0.65

_marker_icons = None
_draw_handlers = []

# Areas whose panel is expanded, and areas showing the widget, by pointer.
_expanded_areas = set()
_visible_areas = set()
# Areas whose layout has changed since the last time the marker was located.
_outdated_areas = set()
# Height of the center of the widget in the scrollable view, by area pointer.
_centers = {}
# Distances from the edges of the widget to the edges of the region, by area pointer.
_margins = {}
# Distances from the approximate bottom of the widget, given its center, to the exact one.
# By area pointer, and then by type of view, scale and width of the lines.
_offsets = {}
# Horizontal limits of the values that have a background, by their index. They come with the
# measurements of their view, by area pointer.
_values_limits = {}
# Color of the panel, by area pointer.
_panel_colors = {}

# What is under the mouse: "right" or "left" for the handles, or "button" for the
# part that applies them. The pressed target is the one that the mouse button is
# held on.
_hovered = None
_pressed = None


class WidgetView:
    """Base for the views: a rectangle of the sidebar with its own coordinates."""

    rows = 0
    # Number of values attached below, and which of them can be percentages.
    values = 0
    percentages = ()
    # Range of the horizontal coordinates.
    left_edge, right_edge = 0.0, 1.0

    def __init__(self, context, region, center, margins=None, offsets=None):
        self.settings = context.scene.relative_ease
        self.scale = drawing.pixel_scale(context, region)
        self.pixel = context.preferences.system.pixel_size

        self.x_min = round(MARGIN_LEFT * self.scale)
        self.x_max = round(region.width - MARGIN_RIGHT * self.scale)
        if margins is not None:
            left, right = margins[0], region.width - margins[1]
            # Ignore margins that could not be measured, or that are from another scale.
            tolerance = EDGE_TOLERANCE * self.scale
            if abs(left - self.x_min) <= tolerance and abs(right - self.x_max) <= tolerance:
                self.x_min, self.x_max = left, right
        row_height = drawing.ROW_HEIGHT * self.scale
        # It can be between two pixels.
        center = math.floor(drawing.region_y(region, center) + 0.1)
        top = center + (self.rows - JOINT_ROWS) * row_height / 2.0
        offset = (offsets or {}).get((type(self), self.scale, self.pixel), 0)
        self.y_min = math.floor(top - self.rows * row_height) + offset
        self.y_max = round(top) + offset

        padding = PADDING * self.scale
        self._x = self.x_min + padding
        self._y = self.y_min + padding
        width = self.x_max - self.x_min - 2.0 * padding
        self.unit_x = width / (self.right_edge - self.left_edge)
        self.right, self.left = self.position("right"), self.position("left")
        self.bottom_edge, top_edge = self.vertical_range()
        height = self.y_max - self.y_min - 2.0 * padding
        self.unit_y = height / (top_edge - self.bottom_edge)

    def to_region(self, point):
        return (
            self._x + (point[0] - self.left_edge) * self.unit_x,
            self._y + (point[1] - self.bottom_edge) * self.unit_y,
        )

    def contains(self, x, y):
        return self.x_min <= x <= self.x_max and self.y_min <= y <= self.y_max

    def distance_to(self, point, x, y):
        """Return the distance in layout pixels from a point to the mouse."""
        return math.dist(self.to_region(point), (x, y)) / self.scale

    def draw_line(self, points, width, color):
        """Draw the parts of a line that are inside the widget."""
        points = [self.to_region(point) for point in points]
        limits = (self.y_min + self.pixel, self.y_max - self.pixel)
        drawing.draw_clipped_line(points, width, color, *limits)

    def draw_grid_line(self, start, end, colors):
        """Draw a sharp line, which has to be horizontal or vertical."""
        ends = [
            [drawing.snap_to_pixels(value, self.pixel) for value in self.to_region(point)]
            for point in (start, end)
        ]
        drawing.draw_line(ends, self.pixel, colors["grid"])

    def draw_handle_line(self, side, keyframe, state, colors):
        color = (*colors["handle"], 0.8 if state.hovered == side else 0.5)
        self.draw_line([keyframe, getattr(self, side)], HANDLE_WIDTH * self.scale, color)

    def draw_keyframe(self, position, radius, colors):
        center = self.to_region(position)
        drawing.draw_circle(center, radius * self.scale, colors["curve"], colors["curve"], 0.0)

    def draw_handle(self, side, state, colors, position=None):
        """Draw a handle, hollow like in the Graph Editor and filled when pressed."""
        color = (*colors["handle"], 1.0)
        radius = HANDLE_RADIUS_HOVER if state.hovered == side else HANDLE_RADIUS
        fill = color if state.pressed == side else colors["background"]
        center = self.to_region(position or getattr(self, side))
        drawing.draw_circle(center, radius * self.scale, fill, color, 1.5 * self.scale)

    # Every view defines these.

    def vertical_range(self):
        """Return the lowest and highest visible coordinates."""
        raise NotImplementedError

    def position(self, side):
        """Return the position of a handle."""
        raise NotImplementedError

    def grab_position(self, side):
        """Return where a handle can be used, which has to be visible."""
        return getattr(self, side)

    def target_at(self, x, y):
        """Return what is under the mouse, if anything can be used."""
        raise NotImplementedError

    def move_handle(self, side, position, initial_view, event):
        """Place a handle that is being dragged since the initial view."""
        raise NotImplementedError

    def mirror_handle(self, side):
        """Give the opposite handle the same shape as this one."""
        raise NotImplementedError

    @staticmethod
    def apply(context, selection, sides=("right", "left"), keep_angle=False):
        """Edit the given handles of the selected keyframes."""
        raise NotImplementedError

    def draw(self, state, colors):
        """Draw everything except the background."""
        raise NotImplementedError


class GraphView(WidgetView):
    """Easing curve between two keyframes.

    The handles that are too tall for the graph are hidden, and their lines are cut at its
    edge. They can still be dragged from there, which brings them back.
    """

    rows = GRAPH_ROWS
    values = 4
    percentages = (0, 2)

    def vertical_range(self):
        heights = (limit_height(self.right[1]), limit_height(self.left[1]))
        return min(0.0, *heights), max(1.0, *heights)

    def position(self, side):
        return handle_position(self.settings, side)

    def grab_position(self, side):
        return visible_position(side, getattr(self, side))

    def target_at(self, x, y):
        distances = {side: self.distance_to(self.grab_position(side), x, y) for side in KEYFRAMES}
        side = min(distances, key=distances.get)
        if distances[side] <= HANDLE_REACH:
            return side
        points = [self.to_region(point) for point in curve_points(self.right, self.left)]
        distance = min(
            distance_to_line((x, y), start, end) for start, end in zip(points, points[1:])
        )
        return "button" if distance <= CURVE_REACH * self.scale else None

    def move_handle(self, side, position, initial_view, event):
        if event.alt:
            initial_position = getattr(initial_view, side)
            position = project_on_handle(position, side, initial_position)
        elif not event.shift:
            reach = SNAP_RELEASE if is_on_keyframe(getattr(self, side)) else SNAP_REACH
            # The current view would not do, because its scale depends on the result.
            position = snap_to_keyframes(position, reach * self.scale / initial_view.unit_y)
        set_handle_position(self.settings, side, position[0], limit_height(position[1]))

    def mirror_handle(self, side):
        mirror_handle(self.settings, side)

    @staticmethod
    def apply(context, selection, sides=("right", "left"), keep_angle=False):
        if keep_angle:
            return edits.apply_value(context, selection, sides, "influence", keep_slope=True)
        return edits.apply_graph(context, selection, sides)

    def draw(self, state, colors):
        for step in range(GRID_DIVISIONS + 1):
            value = step / GRID_DIVISIONS
            self.draw_grid_line((value, 0.0), (value, 1.0), colors)
            self.draw_grid_line((0.0, value), (1.0, value), colors)

        for right, left in state.variations:
            color = (*colors["handle"], VARIATION_OPACITY)
            self.draw_line(curve_points(right, left), VARIATION_WIDTH * self.scale, color)
        for side, keyframe in KEYFRAMES.items():
            self.draw_handle_line(side, keyframe, state, colors)
        width = state.choose(CURVE_WIDTH, CURVE_WIDTH_HOVER, CURVE_WIDTH_PRESSED)
        self.draw_line(curve_points(self.right, self.left), width * self.scale, colors["curve"])
        for side, keyframe in KEYFRAMES.items():
            self.draw_keyframe(keyframe, KEYFRAME_RADIUS, colors)
            if is_visible(getattr(self, side)) or side in (state.hovered, state.pressed):
                self.draw_handle(side, state, colors, self.grab_position(side))


class SimpleView(WidgetView):
    """Keyframe between its two handles, which are always horizontal."""

    rows = SIMPLE_ROWS
    values = 2
    percentages = (0, 1)
    left_edge = -1.0
    keyframe = (0.0, 0.0)
    directions = {"right": 1.0, "left": -1.0}

    def vertical_range(self):
        return -1.0, 1.0

    @property
    def gap(self):
        """Distance to a handle without influence, which touches the keyframe."""
        return (BUTTON_RADIUS + HANDLE_RADIUS) * self.scale / self.unit_x

    def position(self, side):
        return self.position_at(side, getattr(self.settings, f"influence_{side}") / 100.0)

    def position_at(self, side, factor):
        return (self.directions[side] * (self.gap + factor * (1.0 - self.gap)), 0.0)

    def target_at(self, x, y):
        targets = {"button": self.keyframe, "right": self.right, "left": self.left}
        target = min(targets, key=lambda name: self.distance_to(targets[name], x, y))
        return target if self.distance_to(targets[target], x, y) <= HANDLE_REACH else None

    def move_handle(self, side, position, initial_view, event):
        factor = (self.directions[side] * position[0] - self.gap) / (1.0 - self.gap)
        setattr(self.settings, f"influence_{side}", min(max(factor, 0.0), 1.0) * 100.0)

    def mirror_handle(self, side):
        influence = getattr(self.settings, f"influence_{side}")
        setattr(self.settings, f"influence_{OPPOSITE[side]}", influence)

    @staticmethod
    def apply(context, selection, sides=("right", "left"), keep_angle=False):
        return edits.apply_influences(context, selection, sides, keep_slope=keep_angle)

    def draw(self, state, colors):
        self.draw_grid_line((-1.0, 0.0), (1.0, 0.0), colors)
        for x in (self.left_edge, self.right_edge):
            self.draw_grid_line((x, -1.0), (x, 1.0), colors)

        for side in self.directions:
            self.draw_handle_line(side, self.keyframe, state, colors)
        radius = state.choose(BUTTON_RADIUS, BUTTON_RADIUS_HOVER, BUTTON_RADIUS_PRESSED)
        self.draw_keyframe(self.keyframe, radius, colors)
        for side in self.directions:
            self.draw_handle(side, state, colors)


class DrawState(NamedTuple):
    """What is highlighted in a widget."""

    hovered: str | None = None
    pressed: str | None = None
    variations: tuple = ()

    def choose(self, normal, hovered, pressed):
        """Return the size of the button for its current state."""
        if self.hovered != "button":
            return normal
        return pressed if self.pressed == "button" else hovered


def _get_view(context, region):
    """Return the view that the panel is showing."""
    view_type = GraphView if context.workspace.relative_ease_show_graph else SimpleView
    area = context.area.as_pointer()
    return view_type(context, region, _centers[area], _margins.get(area), _offsets.get(area))


# Panel


def begin_panel(context):
    """Forget the widget. Called for the panel header, even if the widget is hidden."""
    _expanded_areas.discard(context.area.as_pointer())
    thumbnails.begin_panel(context)


def content_width(context):
    """Return the width of the content of the panel, in layout pixels."""
    region = context.region
    return region.width / drawing.pixel_scale(context, region) - MARGIN_LEFT - MARGIN_RIGHT


def fits(context):
    """Return whether the panel is wide enough to draw curves on it."""
    return content_width(context) >= MIN_CONTENT_WIDTH


def draw_layout(context, layout):
    """Reserve the space of the widget. Returns a layout to attach buttons below."""
    area = context.area.as_pointer()
    _expanded_areas.add(area)
    _outdated_areas.add(area)
    layout = layout.column(align=True)
    space = layout.column()
    view_type = GraphView if context.workspace.relative_ease_show_graph else SimpleView
    space.scale_y = view_type.rows - JOINT_ROWS
    space.label(text="", icon_value=_marker_icons["marker"].icon_id)
    # Blender only joins buttons with other buttons. This one is hidden behind the
    # widget, and makes the values below have square corners where they touch it.
    joint = layout.column(align=True)
    joint.enabled = False
    joint.scale_y = JOINT_ROWS
    joint.operator("relative_ease.set_graph", text="")
    return layout


def _locate(context, region):
    """Find the marker and store the position of the widget.

    Returns whether the marker is on the screen. If it is scrolled out of the
    sidebar, the last position is still valid, because it is relative to the
    scrollable content.
    """
    scale = drawing.pixel_scale(context, region)
    column = drawing.read_pixels(int(MARKER_X * scale), 0, 1, region.height)
    rows = [
        row
        for row, (red, green, blue) in enumerate(column)
        if red > 0.9 and green < 0.1 and blue > 0.9
    ]
    area = context.area.as_pointer()
    if len(rows) < int(MARKER_SIZE * scale) - 2:
        # The button could be visible for the first time.
        if area in _centers and not _offsets.get(area):
            _locate_button(context, region)
        return False
    center = (rows[0] + rows[-1] + 1) / 2.0
    _centers[area] = region.view2d.region_to_view(0.0, center)[1]
    # There is some space around the marker, unless it is at the edge of the region.
    row = rows[0] - 3
    if row >= 0:
        _panel_colors[area] = column[row]
    _locate_button(context, region)
    return True


def _locate_button(context, region):
    """Find the button below the values, to align the drawings with it.

    The layout rounds the positions depending on the scale of the interface and the width
    of the lines, so they cannot be calculated exactly.
    """
    area = context.area.as_pointer()
    view = _get_view(context, region)
    offsets = _offsets.setdefault(area, {})
    key = (type(view), view.scale, view.pixel)
    # Start from the approximate position, so that a mistake does not lead to others.
    approximate = view.y_min - offsets.get(key, 0)
    row_height = drawing.ROW_HEIGHT * view.scale
    row = int(approximate - 1.5 * row_height)
    # Away from the center, where the text is.
    inset = (view.x_max - view.x_min) // 8
    left, right = view.x_min + inset, view.x_max - inset
    if not 0 <= row < region.height or not 0 <= left < right < region.width:
        return
    bottom, top = drawing.color_limits(drawing.read_pixels(left, 0, 1, region.height), row)
    # Buttons that are attached share an outline.
    if bottom == 0 or abs(top - bottom + view.pixel - row_height) > 1:
        return
    # The values are as high as the button, and the outline above them is the bottom of the
    # widget.
    offsets[key] = round(top + row_height) - approximate

    pixels = drawing.read_pixels(0, (bottom + top) // 2, region.width, 1)
    left = round(drawing.color_limits(pixels, left)[0] - view.pixel)
    right = round(drawing.color_limits(pixels, right)[1] + view.pixel)
    _margins[area] = (left, region.width - right)
    _locate_values(context, region)


def _locate_values(context, region):
    """Find the values that have a background, which the percentages do not have."""
    view = _get_view(context, region)
    row = round(view.y_min - drawing.ROW_HEIGHT * view.scale + view.pixel)
    pixels = drawing.read_pixels(0, row + round(VALUE_INSET * view.scale), region.width, 1)
    area = context.area.as_pointer()
    key = _values_key(view)
    if area not in _values_limits or _values_limits[area][0] != key:
        _values_limits[area] = (key, {})
    edges = _values_edges(view)
    for index in range(view.values):
        if index in view.percentages:
            continue
        expected = edges[index : index + 2]
        limits = drawing.color_limits(pixels, sum(expected) // 2)
        # A value under the mouse is highlighted in parts.
        if all(
            abs(limit - other) <= EDGE_TOLERANCE * view.scale
            for limit, other in zip(limits, expected)
        ):
            _values_limits[area][1][index] = limits


def _values_key(view):
    return (type(view), view.scale, view.pixel, view.x_min, view.x_max)


def _values_edges(view):
    """Return the approximate horizontal limits of the values."""
    width = (view.x_max - view.x_min) / view.values
    return [round(view.x_min + width * index) for index in range(view.values + 1)]


# Drawing


def _theme_colors(context):
    # Shades of the panel are discreet with both light and dark themes.
    panel = _panel_colors.get(context.area.as_pointer(), theme.PANEL)
    background = drawing.shade(panel, -BACKGROUND_SHADE)
    # There is nothing lighter than a white background.
    is_white = max(background) + GRID_SHADE > 1.0
    grid = drawing.shade(background, -GRID_SHADE if is_white else GRID_SHADE)
    # Gray tells that clicking the curve does not apply it.
    curve = (0.5, 0.5, 0.5)
    if not read_mode.is_active():
        curve = theme.color(context, "user_interface.axis_z", theme.CURVE)
    text = theme.color(context, "user_interface.wcol_num.text", theme.TEXT)
    return {
        "custom_preset": (*drawing.mix(background, text, CUSTOM_PRESET_CONTRAST), 1.0),
        "preset": (*theme.color(context, "user_interface.axis_z", theme.CURVE), 1.0),
        "panel": panel,
        "background": (*background, 1.0),
        "grid": (*grid, 1.0),
        "outline": theme.color(context, "user_interface.wcol_num.outline", theme.OUTLINE),
        "button": theme.color(context, "user_interface.wcol_num.inner", theme.BUTTON),
        "handle": text,
        "curve": (*curve, 1.0),
    }


def _draw():
    context = bpy.context
    region = context.region
    area = context.area.as_pointer()
    _visible_areas.discard(area)
    if area not in _expanded_areas:
        return
    # In other categories the panel is only shown when it is pinned, and nothing
    # tells when it stops being so. The marker is the only evidence.
    is_active = region.active_panel_category == PANEL_CATEGORY
    is_outdated = area in _outdated_areas
    if is_outdated or not is_active:
        if not _locate(context, region) and not is_active:
            return
        _outdated_areas.discard(area)
    if area not in _centers:
        return
    _visible_areas.add(area)
    view = _get_view(context, region)
    if is_outdated:
        thumbnails.locate(context, region, view)

    colors = _theme_colors(context)

    gpu.state.blend_set('ALPHA')
    drawing.draw_rect(
        ((view.x_min + view.x_max) / 2.0, (view.y_min + view.y_max) / 2.0),
        ((view.x_max - view.x_min) / 2.0, (view.y_max - view.y_min) / 2.0),
        theme.roundness(context) * drawing.ROW_HEIGHT * view.scale,
        colors["background"],
        colors["outline"],
        view.pixel,
        # The values are attached to the bottom edge.
        drawing.TOP,
    )
    if preferences.show_percentages(context):
        _draw_percentages(area, view, colors)
    is_hovered = _hovered is not None and _hovered[0] == area
    state = DrawState(_hovered[1], _pressed) if is_hovered else DrawState()
    state = state._replace(variations=variations.shown(area))
    view.draw(state, colors)
    thumbnails.draw(context, region, view, colors)
    gpu.state.blend_set('NONE')


def _draw_percentages(area, view, colors):
    """Draw the background of the percentages that are attached below the widget.

    Blender fills them like sliders unless they have no background.
    """
    bottom = round(view.y_min - drawing.ROW_HEIGHT * view.scale)
    top = view.y_min + view.pixel
    veil = drawing.veil(colors["panel"], colors["button"], colors["handle"])
    edges = _values_edges(view)
    key, limits = _values_limits.get(area, (None, {}))
    if key != _values_key(view):
        limits = {}
    for index in view.percentages:
        # Neighbors share their outline.
        left, right = edges[index] - (view.pixel if index else 0), edges[index + 1]
        if index - 1 in limits:
            left = limits[index - 1][1]
        if index + 1 in limits:
            right = limits[index + 1][0]
        center = ((left + right) / 2.0, (bottom + top) / 2.0)
        half_size = ((right - left) / 2.0, (top - bottom) / 2.0)
        drawing.draw_rect(center, half_size, 0.0, veil, colors["outline"], view.pixel)


# Interaction


def _set_state(context, hovered, pressed=None):
    """Update what is highlighted, with the mouse cursor that suits it."""
    global _hovered, _pressed
    state = (context.area.as_pointer(), hovered) if hovered else None
    if (state, pressed) == (_hovered, _pressed):
        return
    _hovered, _pressed = state, pressed

    if hovered == "button":
        context.window.cursor_modal_set(_button_cursor())
    else:
        context.window.cursor_modal_restore()
    context.region.tag_redraw()


def _button_cursor():
    """Return the pointing hand, or the closest cursor in the versions without it."""
    cursors = Window.bl_rna.functions["cursor_modal_set"].parameters["cursor"].enum_items
    return 'HAND_POINT' if 'HAND_POINT' in cursors else 'HAND'


def _mouse_view(context):
    """Return the view of the widget if the mouse can be over it."""
    area, region = context.area, context.region
    if area is None or region is None or region.type != 'UI':
        return None
    if area.as_pointer() not in _visible_areas:
        return None
    return _get_view(context, region)


def _mirrors(event):
    return event.ctrl or event.oskey


class RELATIVE_EASE_MT_graph(Menu):
    bl_idname = "RELATIVE_EASE_MT_graph"
    bl_label = "Bezier Graph"

    def draw(self, context):
        self.layout.prop(preferences.get(context), "show_percentages")


class RELATIVE_EASE_OT_graph_menu(Operator):
    bl_idname = "relative_ease.graph_menu"
    bl_label = "Bezier Graph Menu"
    bl_options = {'INTERNAL'}

    @classmethod
    def poll(cls, context):
        return (
            context.workspace.relative_ease_show_graph
            and preferences.get(context) is not None
            and _mouse_view(context) is not None
        )

    def invoke(self, context, event):
        if not _mouse_view(context).contains(event.mouse_region_x, event.mouse_region_y):
            return {'PASS_THROUGH'}
        _set_state(context, None)
        bpy.ops.wm.call_menu(name=RELATIVE_EASE_MT_graph.bl_idname)
        return {'FINISHED'}


class RELATIVE_EASE_OT_toggle_graph(Operator):
    bl_idname = "relative_ease.toggle_graph"
    bl_label = "Bezier Graph"
    bl_description = "Show or hide the easing curve"
    bl_options = {'INTERNAL'}

    def execute(self, context):
        workspace = context.workspace
        workspace.relative_ease_show_graph = not workspace.relative_ease_show_graph
        read_mode.redraw_sidebars(context)
        return {'FINISHED'}


class RELATIVE_EASE_OT_hover_graph(Operator):
    """Highlight what is under the mouse, and open the menus of the thumbnails.

    It starts when the mouse enters the widget or a thumbnail and ends when it leaves, so
    it does not run at any other time. All the events are passed through, except the
    right-click on a thumbnail, which would open the menu that every button has.
    """

    bl_idname = "relative_ease.hover_graph"
    bl_label = "Highlight Bezier Graph"
    bl_options = {'INTERNAL'}

    is_running = False

    @classmethod
    def poll(cls, context):
        return not cls.is_running and _mouse_view(context) is not None

    def invoke(self, context, event):
        # No events are received while a value is being dragged.
        edits.finish_drag()
        if not self.update(context, event):
            return {'PASS_THROUGH'}
        type(self).is_running = True
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL', 'PASS_THROUGH'}

    def modal(self, context, event):
        if event.type == 'WINDOW_DEACTIVATE' or not self.update(context, event):
            self.cancel(context)
            return {'FINISHED', 'PASS_THROUGH'}
        if event.type == 'RIGHTMOUSE' and event.value == 'PRESS' and self.cell is not None:
            self.cell.open_menu(context)
            return {'RUNNING_MODAL'}
        return {'PASS_THROUGH'}

    def update(self, context, event):
        """Highlight the target. Returns whether the mouse is over the widget or a button."""
        view = _mouse_view(context)
        if view is None:
            return False
        x, y = event.mouse_x - context.region.x, event.mouse_y - context.region.y
        self.cell = thumbnails.cell_at(context, view, x, y)
        thumbnails.set_hovered(context, self.cell)
        is_over = view.contains(x, y)
        if is_over or _hovered is not None:
            _set_state(context, view.target_at(x, y) if is_over else None)
        return is_over or self.cell is not None

    def cancel(self, context):
        global _hovered
        type(self).is_running = False
        thumbnails.set_hovered(context, None)
        if context.region is not None:
            _set_state(context, None)
        elif _hovered is not None:
            # The editor was closed or replaced with the mouse over the widget.
            _hovered = None
            context.window.cursor_modal_restore()


class RELATIVE_EASE_OT_use_graph(operators.KeyframeOperator, Operator):
    bl_idname = "relative_ease.use_graph"
    bl_label = "Bezier Graph"
    bl_description = (
        "Drag a handle, or click the curve to apply it.\n"
        "Alt: keep the angle when dragging, read when clicking"
    )
    bl_options = {'INTERNAL', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return _mouse_view(context) is not None

    def invoke(self, context, event):
        view = _mouse_view(context)
        x, y = event.mouse_region_x, event.mouse_region_y
        self.target = view.target_at(x, y) if view.contains(x, y) else None
        if self.target is None:
            return {'PASS_THROUGH'}

        if self.target != "button":
            if event.value == 'DOUBLE_CLICK':
                return self.run(
                    context,
                    lambda context, selection: view.apply(context, selection, (self.target,)),
                )
            self.start_drag(context, event, view)

        _set_state(context, self.target, pressed=self.target)
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def modal(self, context, event):
        if event.type in {'ESC', 'RIGHTMOUSE'} and event.value == 'PRESS':
            self.cancel(context)
            return {'CANCELLED'}
        is_released = event.type == 'LEFTMOUSE' and event.value == 'RELEASE'
        if self.target == "button":
            return self.modal_click(context, event, is_released)
        return self.modal_drag(context, event, is_released)

    def cancel(self, context):
        if self.target != "button":
            self.restore(context)
        self.finish(context, None)

    def restore(self, context):
        """Return to the state before dragging."""
        settings = context.scene.relative_ease
        with edits.live_update_disabled():
            for name, value in self.initial_values.items():
                setattr(settings, name, value)
        easing.restore_keyframes(self.initial_keyframes)

    def finish(self, context, hovered):
        context.workspace.status_text_set(None)
        read_mode.set_paused(False)
        _set_state(context, hovered)
        read_mode.redraw_sidebars(context)

    # The curve works like a button: releasing the mouse away from it cancels.

    def modal_click(self, context, event, is_released):
        view = _mouse_view(context)
        x, y = event.mouse_x - context.region.x, event.mouse_y - context.region.y
        is_over = view is not None and view.target_at(x, y) == "button"
        if not is_released:
            _set_state(context, "button" if is_over else None, pressed="button")
            return {'RUNNING_MODAL'}
        self.finish(context, "button" if is_over else None)
        if not is_over:
            return {'CANCELLED'}
        if event.alt:
            return self.read(context)
        return self.run(context, view.apply)

    # Dragging handles.

    def start_drag(self, context, event, view):
        settings = context.scene.relative_ease
        read_mode.set_paused(True)
        # Its scale is used until the end, even if the view grows.
        self.initial_view = view
        self.initial_values = {
            name: getattr(settings, name) for side in OPPOSITE for name in _setting_names(side)
        }
        self.selection = easing.selected_keyframes(context)
        self.initial_keyframes = easing.store_keyframes(self.selection)
        self.position = view.grab_position(self.target)
        self.mouse = (event.mouse_x, event.mouse_y)
        self.moved = False

        is_mac = sys.platform == "darwin"
        message = "Release: Confirm    Esc: Cancel    Shift: Precision"
        message += f"    {'Option' if is_mac else 'Alt'}: Keep Angle"
        message += f"    {'Cmd' if is_mac else 'Ctrl'}: Mirror"
        context.workspace.status_text_set(message)

    def modal_drag(self, context, event, is_released):
        if event.type == 'MOUSEMOVE':
            self.drag(context, event)
        elif is_released:
            self.finish(context, self.target)
            return {'FINISHED'} if self.moved else {'CANCELLED'}
        return {'RUNNING_MODAL'}

    def drag(self, context, event):
        view = _mouse_view(context)
        mouse = (event.mouse_x, event.mouse_y)
        if view is None or mouse == self.mouse:
            return
        speed = 0.1 if event.shift else 1.0
        units = (self.initial_view.unit_x, self.initial_view.unit_y)
        self.position = tuple(
            position + (current - previous) / unit * speed
            for position, current, previous, unit in zip(self.position, mouse, self.mouse, units)
        )
        self.mouse = mouse
        self.moved = True
        # Start over every time, so that releasing a key undoes its effect.
        self.restore(context)
        sides = (self.target,)
        with edits.live_update_disabled():
            view.move_handle(self.target, self.position, self.initial_view, event)
            if _mirrors(event):
                view.mirror_handle(self.target)
                sides = tuple(OPPOSITE)
        view.apply(context, self.selection, sides, keep_angle=event.alt)
        read_mode.redraw_sidebars(context)


def _setting_names(side):
    return (f"graph_influence_{side}", f"graph_height_{side}")


_classes = (
    RELATIVE_EASE_MT_graph,
    RELATIVE_EASE_OT_graph_menu,
    RELATIVE_EASE_OT_toggle_graph,
    RELATIVE_EASE_OT_hover_graph,
    RELATIVE_EASE_OT_use_graph,
)


def register():
    global _marker_icons
    _marker_icons = bpy.utils.previews.new()
    marker = _marker_icons.new("marker")
    size = 2 * MARKER_SIZE
    marker.icon_size = (size, size)
    marker.icon_pixels_float = MARKER_COLOR * size**2

    for cls in _classes:
        bpy.utils.register_class(cls)
    for space in (SpaceGraphEditor, SpaceDopeSheetEditor):
        handler = space.draw_handler_add(_draw, (), 'UI', 'POST_PIXEL')
        _draw_handlers.append((space, handler))


def unregister():
    for space, handler in _draw_handlers:
        space.draw_handler_remove(handler, 'UI')
    _draw_handlers.clear()
    for cls in reversed(_classes):
        bpy.utils.unregister_class(cls)
    bpy.utils.previews.remove(_marker_icons)
    _expanded_areas.clear()
    _visible_areas.clear()
    _outdated_areas.clear()
    _centers.clear()
    _margins.clear()
    _offsets.clear()
    _values_limits.clear()
    _panel_colors.clear()
