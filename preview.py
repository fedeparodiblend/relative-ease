# SPDX-FileCopyrightText: 2023-2026 Fede Parodi
# SPDX-License-Identifier: GPL-3.0-or-later

"""Temporary preview of curves that are hidden in the Graph Editor.

The Dope Sheet can edit channels that an open Graph Editor is not showing. Their
curves are drawn over it during the edit, so that its effect can be seen. This
only draws: the visibility of the channels is never changed.
"""

import math
import time
from typing import NamedTuple

import bpy
import gpu
from bpy.types import SpaceGraphEditor
from gpu_extras.batch import batch_for_shader

# Seconds that the preview stays visible after the last edit.
DURATION = 1.0

# Limits that keep the preview fast when editing many or very long curves.
MAX_CURVES = 32
MAX_SAMPLES = 1000

MIN_SAMPLES = 200
SAMPLES_PER_KEYFRAME = 24
CURVE_COLOR = (1.0, 0.55, 0.0, 1.0)
HANDLE_COLOR = (1.0, 0.75, 0.4, 1.0)
MARKER_SIZE = 3.0


class CurvePreview(NamedTuple):
    """Shape of an F-curve, in frames and displayed values.

    It holds a copy of the coordinates because references to F-curves are not
    valid after undoing.
    """

    points: list
    handles: list  # One (left handle, keyframe, right handle) per selected keyframe.


# Previews to draw on each Graph Editor, by the pointer of its area.
_previews = {}
_expiration = 0.0
_draw_handler = None


def show(context, selection):
    """Preview the edited F-curves on the Graph Editors that do not show them."""
    if context.area is None or context.area.type != 'DOPESHEET_EDITOR':
        return

    previews = {}
    cache = {}
    for window, area in _graph_editors(context):
        shown = _shown_fcurves(context, window, area)
        hidden = [item for item in selection if item[0].as_pointer() not in shown]
        curves = []
        for fcurve, indices in hidden[:MAX_CURVES]:
            pointer = fcurve.as_pointer()
            if pointer not in cache:
                cache[pointer] = _create_preview(context, fcurve, indices)
            curves.append(cache[pointer])
        if curves:
            previews[area.as_pointer()] = curves
    if previews:
        _start(previews)


def clear():
    """Remove the preview."""
    global _draw_handler
    if _draw_handler is not None:
        SpaceGraphEditor.draw_handler_remove(_draw_handler, 'WINDOW')
        _draw_handler = None
    if _previews:
        _previews.clear()
        _redraw()


def _start(previews):
    global _draw_handler, _expiration
    _previews.clear()
    _previews.update(previews)
    _expiration = time.monotonic() + DURATION
    if _draw_handler is None:
        _draw_handler = SpaceGraphEditor.draw_handler_add(_draw, (), 'WINDOW', 'POST_PIXEL')
    if not bpy.app.timers.is_registered(_expire):
        bpy.app.timers.register(_expire, first_interval=DURATION)
    _redraw()


def _expire():
    """Timer that removes the preview once there are no recent edits."""
    remaining = _expiration - time.monotonic()
    if remaining > 0.0:
        return remaining
    clear()
    return None


def _graph_editors(context):
    """Yield the window and area of each Graph Editor that is showing F-curves."""
    for window in context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == 'GRAPH_EDITOR' and area.spaces.active.mode == 'FCURVES':
                yield window, area


def _redraw():
    for _window, area in _graph_editors(bpy.context):
        area.tag_redraw()


def _shown_fcurves(context, window, area):
    """Return the pointers of the F-curves that a Graph Editor is showing."""
    region = next(region for region in area.regions if region.type == 'WINDOW')
    with context.temp_override(window=window, area=area, region=region):
        return {fcurve.as_pointer() for fcurve in context.visible_fcurves or ()}


def _create_preview(context, fcurve, indices):
    keys = fcurve.keyframe_points
    scale = _display_scale(context, fcurve)
    start, end = keys[0].co.x, keys[-1].co.x
    samples = min(MAX_SAMPLES, max(MIN_SAMPLES, SAMPLES_PER_KEYFRAME * len(keys)))
    frames = [start + (end - start) * step / samples for step in range(samples + 1)]
    return CurvePreview(
        points=[(frame, fcurve.evaluate(frame) * scale) for frame in frames],
        handles=[
            tuple(
                (point.x, point.y * scale)
                for point in (keys[index].handle_left, keys[index].co, keys[index].handle_right)
            )
            for index in indices
        ],
    )


def _display_scale(context, fcurve):
    """Return the factor between the values of an F-curve and the displayed ones.

    Rotations are stored in radians, but the Graph Editor can show degrees.
    """
    if context.scene.unit_settings.system_rotation != 'DEGREES':
        return 1.0
    action = fcurve.id_data
    path, _separator, name = fcurve.data_path.rpartition(".")
    for owner in bpy.data.user_map(subset=[action])[action]:
        try:
            struct = owner.path_resolve(path) if path else owner
            is_rotation = struct.bl_rna.properties[name].unit == 'ROTATION'
        except (AttributeError, KeyError, ValueError):
            continue
        return math.degrees(1.0) if is_rotation else 1.0
    return 1.0


def _normalize(points, curve):
    """Map values to the -1 to 1 range that the Graph Editor uses to normalize."""
    values = [value for _frame, value in curve.points]
    center = (max(values) + min(values)) / 2.0
    extent = (max(values) - min(values)) / 2.0 or 1.0
    return [(frame, (value - center) / extent) for frame, value in points]


def _draw():
    context = bpy.context
    curves = _previews.get(context.area.as_pointer())
    if not curves:
        return

    region = context.region
    ui_scale = context.preferences.system.ui_scale
    use_normalization = context.space_data.use_normalization

    def to_region(points, curve):
        if use_normalization:
            points = _normalize(points, curve)
        return [region.view2d.view_to_region(x, y, clip=False) for x, y in points]

    shader = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
    shader.bind()
    shader.uniform_float("viewportSize", (region.width, region.height))
    gpu.state.blend_set('ALPHA')
    for curve in curves:
        shader.uniform_float("color", CURVE_COLOR)
        shader.uniform_float("lineWidth", 2.0 * ui_scale)
        _draw_lines(shader, 'LINE_STRIP', to_region(curve.points, curve))

        shader.uniform_float("color", HANDLE_COLOR)
        shader.uniform_float("lineWidth", 1.0 * ui_scale)
        for handle in curve.handles:
            _draw_lines(shader, 'LINE_STRIP', to_region(handle, curve))

        # Draw square markers, as lines that are as thick as they are long.
        shader.uniform_float("lineWidth", 2.0 * MARKER_SIZE * ui_scale)
        size = MARKER_SIZE * ui_scale
        for handle in curve.handles:
            for x, y in to_region(handle, curve):
                _draw_lines(shader, 'LINES', [(x - size, y), (x + size, y)])
    gpu.state.blend_set('NONE')


def _draw_lines(shader, primitive, points):
    # The shader needs 3D coordinates.
    batch = batch_for_shader(shader, primitive, {"pos": [(x, y, 0.0) for x, y in points]})
    batch.draw(shader)


def register():
    """Nothing to do: drawing starts with the first preview."""


def unregister():
    if bpy.app.timers.is_registered(_expire):
        bpy.app.timers.unregister(_expire)
    clear()
