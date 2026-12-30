# SPDX-FileCopyrightText: 2023-2026 Fede Parodi
# SPDX-License-Identifier: GPL-3.0-or-later

"""Edits of the keyframes shared by the values, the drawing and the buttons."""

from contextlib import contextmanager
from typing import NamedTuple

from . import easing, modifiers, preview, read_mode, variations
from .graph import (
    OPPOSITE,
    handle_position,
    mirror_handle,
)

_is_live = True


@contextmanager
def live_update_disabled():
    """Allow changing the values without editing the selected keyframes."""
    global _is_live
    previous = _is_live
    _is_live = False
    try:
        yield
    finally:
        _is_live = previous


# Edits of whole handles


def apply_influences(context, selection, sides=("left", "right"), keep_slope=False):
    """Set the influence of the handles, making them horizontal by default."""
    settings = context.scene.relative_ease
    influences = {side: getattr(settings, f"influence_{side}") for side in sides}
    for fcurve, indices in selection:
        for index in indices:
            easing.write_influence(
                fcurve.keyframe_points, index, **influences, flat=not keep_slope
            )
        fcurve.update()

    # The graph shows the same handles.
    segment = easing.reference_segment(selection) if keep_slope else None
    with live_update_disabled():
        for side in sides:
            shape = easing.known_handle(segment, side) if segment else None
            setattr(settings, f"graph_height_{side}", shape[1] if shape else 0.0)
    preview.show(context, selection)
    return {'FINISHED'}


def apply_graph(context, selection, sides=("right", "left")):
    """Give the selected segments the shape of the Bézier graph, or of one handle."""
    settings = context.scene.relative_ease
    handles = {side: handle_position(settings, side) for side in sides}
    for fcurve, indices in selection:
        easing.write_segments(fcurve.keyframe_points, indices, **handles)
        fcurve.update()
    variations.clear()
    preview.show(context, selection)
    return {'FINISHED'}


# Edits of a single value


def apply_value(context, selection, sides, value, keep_slope=False):
    """Give the handles a single value of the graph.

    - "influence" keeps the height of each one, or its slope.
    - "height" keeps the influence of each one.

    The graph then shows the first segment, and the others behind it if they differ.
    """
    settings = context.scene.relative_ease
    for fcurve, indices in selection:
        points = fcurve.keyframe_points
        for index, side in easing.segment_sides(indices):
            if side not in sides:
                continue
            influence = getattr(settings, f"influence_{side}")
            if value == "height":
                length, _height = easing.handle_offset(points, index, side)
                height = getattr(settings, f"graph_height_{side}")
                easing.write_handle(points, index, side, (length, height))
            elif keep_slope:
                easing.write_influence(points, index, **{side: influence})
            else:
                easing.move_handle(points, index, side, influence)
        fcurve.update()

    _show_segment(settings, selection, sides, value)
    shapes = easing.distinct_shapes(selection, variations.MAX_CURVES, variations.MAX_SEGMENTS)
    variations.show(context, shapes)
    preview.show(context, selection)
    return {'FINISHED'}


def _show_segment(settings, selection, sides, value):
    """Make the graph show both handles of the first segment.

    The value edited on some sides is already the same, and keeps its exact number.
    """
    segment = easing.reference_segment(selection)
    with live_update_disabled():
        for side in OPPOSITE:
            shape = easing.known_handle(segment, side) if segment else None
            if shape is None:
                continue
            is_edited = side in sides
            if not is_edited or value == "height":
                setattr(settings, f"graph_influence_{side}", shape[0])
            if not is_edited or value == "influence":
                setattr(settings, f"graph_height_{side}", shape[1])


# Dragging the values


class _Drag(NamedTuple):
    """State of the keyframes and the values before and after dragging one."""

    target: tuple
    values: dict
    before: list
    after: list


_drag = None


def finish_drag():
    """Make the next change of a value start from the current keyframes."""
    global _drag
    _drag = None


def edit_value(context, side, value):
    """Edit the selected keyframes after changing a value of the panel.

    The value is "flat" for the influences of the simple view, or any of the ones of
    `apply_value`. Every change starts over from the state before dragging, so that
    releasing a key undoes its effect.
    """
    global _drag
    if not _is_live:
        return
    settings = context.scene.relative_ease
    keys = modifiers.read()
    selection = easing.selected_keyframes(context)
    current = _snapshot(selection)

    # Anything else can have happened since the last change, such as undoing.
    if _drag is None or _drag.target != (side, value) or _drag.after != current:
        _drag = _Drag((side, value), _other_values(settings, side, value), current, [])
    else:
        _restore(settings, selection, _drag)
        if keys.is_cancelled:
            _drag = None
            variations.clear()
            preview.show(context, selection)
            return

    sides = (side,)
    if keys.keep_angle:
        # It is the same key that reads the easing when clicking.
        read_mode.set_paused(True)
    if keys.mirror:
        sides = (side, OPPOSITE[side])
        with live_update_disabled():
            mirror_handle(settings, side, (_setting_name(value),))
    if value == "flat":
        apply_influences(context, selection, sides, keep_slope=keys.keep_angle)
    else:
        apply_value(context, selection, sides, value, keep_slope=keys.keep_angle)
    _drag = _drag._replace(after=_snapshot(selection))


def _snapshot(selection):
    # References to F-curves are not valid after undoing, but pointers can be compared.
    return [
        (fcurve.as_pointer(), indices, keys)
        for (fcurve, indices), (_fcurve, keys) in zip(
            selection, easing.store_keyframes(selection)
        )
    ]


def _restore(settings, selection, drag):
    easing.restore_keyframes(
        [(fcurve, keys) for (fcurve, _), (_, _, keys) in zip(selection, drag.before)]
    )
    with live_update_disabled():
        for name, number in drag.values.items():
            setattr(settings, name, number)


def _other_values(settings, side, value):
    """Return the settings of the graph that are not the ones being changed."""
    names = {f"graph_{name}_{other}" for name in ("influence", "height") for other in OPPOSITE}
    names.discard(f"graph_{_setting_name(value)}_{side}")
    return {name: getattr(settings, name) for name in names}


def _setting_name(value):
    return "influence" if value == "flat" else value


def register():
    """Nothing to do: there is no state until a value changes."""


def unregister():
    finish_drag()
