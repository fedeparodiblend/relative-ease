# SPDX-FileCopyrightText: 2023-2026 Fede Parodi
# SPDX-License-Identifier: GPL-3.0-or-later

"""Keep the easing of the keyframes when they are moved.

The handles of Blender have a fixed length, so their influence changes when the
distance between keyframes does. If the option is enabled, the shortcuts that move
keyframes run a macro with three steps: store the handles, let Blender move the
keyframes, and adapt the handles to the new distances. They are undone as one.

Nothing runs at any other time, not even while the keyframes are being moved.
"""

from typing import NamedTuple

import bpy
import numpy as np
from bpy.props import BoolProperty
from bpy.types import Macro, Operator

from . import easing, preferences

# Operators whose shortcuts are replaced in each keymap, with their modes.
KEYMAPS = (
    (
        "Graph Editor",
        'GRAPH_EDITOR',
        {"transform.translate": None, "transform.transform": {'TIME_EXTEND'}},
    ),
    (
        "Dopesheet",
        'DOPESHEET_EDITOR',
        {"transform.transform": {'TIME_TRANSLATE', 'TIME_EXTEND', 'TIME_SCALE', 'TIME_SLIDE'}},
    ),
)
MACROS = {
    "transform.translate": ("relative_ease.translate", "TRANSFORM_OT_translate"),
    "transform.transform": ("relative_ease.transform", "TRANSFORM_OT_transform"),
}
# Modes that stretch the time instead of moving keyframes.
STRETCH_MODES = {'TIME_SCALE', 'TIME_SLIDE'}

# Relative differences smaller than this are rounding errors.
PRECISION = 1e-5

_enums = bpy.types.Keyframe.bl_rna.properties
ELASTIC = _enums["interpolation"].enum_items['ELASTIC'].value
ALIGNED = _enums["handle_left_type"].enum_items['ALIGNED'].value
FREE = _enums["handle_left_type"].enum_items['FREE'].value


class StoredCurve(NamedTuple):
    """Copy of the keyframes of an F-curve, with a row for each one."""

    positions: np.ndarray
    is_selected: np.ndarray
    # Distances from the keyframes to their left and right handles.
    offsets: np.ndarray


# F-curves that are being moved, by pointer.
_stored = {}
_is_stretched = False


def _read(points, name, size=1, dtype=np.float32):
    """Return a value of all the keyframes, which is much faster than one by one."""
    values = np.empty(len(points) * size, dtype=dtype)
    points.foreach_get(name, values)
    return values.reshape(-1, size) if size > 1 else values


def _read_offsets(points, positions):
    handles = (_read(points, "handle_left", 2), _read(points, "handle_right", 2))
    return np.stack(handles) - positions


def neighbor_distances(positions):
    """Return the distances to the previous and next keyframes, as positive frames.

    Like in `easing.neighbor_gaps`, the ones at the ends have the same distance on both
    sides.
    """
    frames = np.diff(positions[:, 0])
    return np.stack((np.append(frames[:1], frames), np.append(frames, frames[-1:])))


def match_keyframes(old_positions, old_selected, positions, is_selected, keep_values=False):
    """Return the old index of each keyframe after moving them, or None if it is unknown.

    Keyframes are sorted by time, so their indices change when one goes past another. The
    selected ones keep their order, and so do the rest. Blender deletes the ones that are
    at the same frame as a moved one.
    """
    if np.array_equal(old_selected, is_selected):
        origins = np.arange(len(is_selected))
    else:
        moved, still = np.flatnonzero(old_selected), np.flatnonzero(~old_selected)
        if len(is_selected) != len(old_selected):
            still = still[np.isin(old_positions[still, 0], positions[~is_selected, 0])]
        if (
            np.count_nonzero(is_selected) != len(moved)
            or len(moved) + len(still) != len(is_selected)
        ):
            return None
        origins = np.empty(len(is_selected), dtype=int)
        origins[is_selected] = moved
        origins[~is_selected] = still
    # Scaling by a negative number changes the order too.
    if keep_values and not np.array_equal(old_positions[origins, 1], positions[:, 1]):
        return None
    return origins


def adapt_offsets(offsets, factors, is_smooth, is_stretched=False):
    """Return the offsets of the handles that keep the easing after moving keyframes.

    Their influence is the same. Moving keyframes keeps the speed of the motion through
    them, which is the slope of the handles. Stretching the time changes the speed, and
    keeps the height of the handles.
    """
    if not is_stretched:
        return offsets * factors[:, :, None]
    offsets = offsets.copy()
    offsets[:, :, 0] *= factors
    # The segments at both sides can be stretched differently, which would make a corner.
    # Like when pasting, the gentlest slope does not overshoot.
    is_corner = is_smooth & (np.abs(factors[0] - factors[1]) > PRECISION * factors[0])
    for index in np.flatnonzero(is_corner):
        lengths = offsets[:, index, 0]
        if lengths.all():
            slope = easing.common_slope(offsets[:, index, 1] / lengths)
            offsets[:, index, 1] = slope * lengths
    return offsets


def store(fcurves, is_stretched=False):
    """Remember the easing of the F-curves with selected keyframes."""
    global _is_stretched
    _is_stretched = is_stretched
    _stored.clear()
    for fcurve in fcurves:
        points = fcurve.keyframe_points
        if len(points) < 2:
            continue
        # Selecting only a handle is for editing it, and does not move its keyframe.
        is_selected = _read(points, "select_control_point", dtype=bool)
        if is_selected.any():
            positions = _read(points, "co", 2)
            offsets = _read_offsets(points, positions)
            _stored[fcurve.as_pointer()] = StoredCurve(positions, is_selected, offsets)


def restore(fcurves):
    """Give the stored easing to the F-curves. Returns how many keyframes had to change."""
    count = 0
    for fcurve in fcurves:
        old = _stored.get(fcurve.as_pointer())
        if old is not None and len(fcurve.keyframe_points) > 1:
            count += _restore_curve(fcurve, old)
    _stored.clear()
    return count


def _restore_curve(fcurve, old):
    points = fcurve.keyframe_points
    positions = _read(points, "co", 2)
    is_selected = _read(points, "select_control_point", dtype=bool)
    if len(positions) == len(old.positions):
        # Nothing changes if all the keyframes have moved the same distance.
        distances = positions - old.positions
        if np.abs(distances - distances[0]).max() <= PRECISION:
            return 0
    origins = match_keyframes(old.positions, old.is_selected, positions, is_selected, _is_stretched)
    if origins is None:
        return 0

    old_distances = neighbor_distances(old.positions)[:, origins]
    factors = neighbor_distances(positions) / np.maximum(old_distances, 1e-6)
    handle_types = np.stack(
        [_read(points, f"handle_{side}_type", dtype=np.uint8) for side in ("left", "right")]
    )
    is_smooth = (handle_types == ALIGNED).all(axis=0)
    offsets = adapt_offsets(old.offsets[:, origins], factors, is_smooth, _is_stretched)
    # Blender calculates the other types of handles.
    is_editable = (handle_types == FREE) | (handle_types == ALIGNED)
    # The handles that are selected without their keyframe are being edited.
    for side, name in enumerate(("select_left_handle", "select_right_handle")):
        is_editable[side] &= is_selected | ~_read(points, name, dtype=bool)
    offsets = np.where(is_editable[:, :, None], offsets, _read_offsets(points, positions))

    for name, values in zip(("handle_left", "handle_right"), offsets + positions):
        points.foreach_set(name, values.astype(np.float32).ravel())
    _restore_elastic(points, old.positions, origins)
    fcurve.update()
    is_adapted = is_editable & (np.abs(factors - 1.0) > PRECISION)
    return int(np.count_nonzero(is_adapted.any(axis=0)))


def _restore_elastic(points, old_positions, origins):
    """Adapt the oscillations of Elastic, which Blender stores in frames and values."""
    interpolations = _read(points, "interpolation", dtype=np.int32)
    for index in np.flatnonzero(interpolations == ELASTIC):
        origin = origins[index]
        if index + 1 == len(points) or origin + 1 == len(old_positions):
            continue
        key = points[int(index)]
        old_frames, old_change = (old_positions[origin + 1] - old_positions[origin]).tolist()
        change = points[int(index) + 1].co - key.co
        if old_frames:
            key.period *= change.x / old_frames
        if old_change:
            key.amplitude *= abs(change.y / old_change)


# Operators


class RELATIVE_EASE_OT_store_ease(Operator):
    bl_idname = "relative_ease.store_ease"
    bl_label = "Store Ease"
    bl_options = {'INTERNAL'}

    is_stretched: BoolProperty(options={'HIDDEN', 'SKIP_SAVE'})

    def execute(self, context):
        if not easing.has_selection(context):
            return {'CANCELLED'}
        store(context.editable_fcurves, self.is_stretched)
        return {'FINISHED'}


class RELATIVE_EASE_OT_restore_ease(Operator):
    bl_idname = "relative_ease.restore_ease"
    bl_label = "Restore Ease"
    bl_options = {'INTERNAL'}

    def execute(self, context):
        count = restore(context.editable_fcurves)
        # Users do not need to know, but it helps to develop.
        if count and bpy.app.debug:
            self.report({'INFO'}, f"Kept easing of {count} keyframe{'s' if count > 1 else ''}")
        return {'FINISHED'}


class KeepEaseMacro:
    """Mix-in for the operators of Blender that move keyframes.

    They have the same names as the original ones, which are shown in the undo history and
    in the *Adjust Last Operation* panel.
    """

    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        # Otherwise the shortcut runs the operator of Blender.
        return (
            preferences.keep_ease(context)
            and getattr(context, "editable_fcurves", None) is not None
        )


class RELATIVE_EASE_OT_translate(KeepEaseMacro, Macro):
    bl_idname = "relative_ease.translate"
    bl_label = "Move"


class RELATIVE_EASE_OT_transform(KeepEaseMacro, Macro):
    bl_idname = "relative_ease.transform"
    bl_label = "Transform"


# Shortcuts


_registered_items = []


def update_shortcuts():
    """Add the shortcuts if the option is enabled, and remove them otherwise."""
    _remove_shortcuts()
    if preferences.keep_ease(bpy.context):
        _add_shortcuts()


def _remove_shortcuts():
    for keymap, item in _registered_items:
        keymap.keymap_items.remove(item)
    _registered_items.clear()


def _add_shortcuts():
    """Copy the shortcuts that move keyframes, whatever the ones of the user are."""
    keyconfigs = bpy.context.window_manager.keyconfigs
    # There is no add-on key configuration in background mode.
    if keyconfigs.addon is None:
        return
    # The one of the user may still have shortcuts that have just been removed.
    keyconfigs.update()
    for name, space_type, operators in KEYMAPS:
        source = keyconfigs.user.keymaps.get(name)
        if source is None:
            continue
        items = [item for item in source.keymap_items if item.active]
        keymap = keyconfigs.addon.keymaps.new(name=name, space_type=space_type)
        # Blender places the last shortcut of an add-on before the other ones.
        for index in reversed(find_shortcuts(items, operators)):
            _registered_items.append((keymap, _copy_shortcut(keymap, items[index], operators)))


def find_shortcuts(items, operators):
    """Return the indices of the shortcuts to copy, in order.

    The ones of an add-on go before the ones of Blender. Dragging selects with a box, unless
    there is a keyframe under the mouse, and only then it moves keyframes. So the shortcuts
    that go before with the same event are copied too, to keep their order.
    """
    indices = set()
    for index, item in enumerate(items):
        if _moves_keyframes(item, operators):
            indices.add(index)
            indices.update(other for other in range(index) if items[other].compare(item))
    return sorted(indices)


def _moves_keyframes(item, operators):
    if item.idname not in operators:
        return False
    modes = operators[item.idname]
    return modes is None or item.properties.mode in modes


def _copy_shortcut(keymap, item, operators):
    if not _moves_keyframes(item, operators):
        return keymap.keymap_items.new_from_item(item)
    values = {name: getattr(item.properties, name) for name in item.properties.keys()}
    macro, step = MACROS[item.idname]
    copy = keymap.keymap_items.new_from_item(item)
    copy.idname = macro
    for name, value in values.items():
        setattr(getattr(copy.properties, step), name, value)
    is_stretched = values.get("mode") in STRETCH_MODES
    copy.properties.RELATIVE_EASE_OT_store_ease.is_stretched = is_stretched
    return copy


_classes = (
    RELATIVE_EASE_OT_store_ease,
    RELATIVE_EASE_OT_restore_ease,
    RELATIVE_EASE_OT_translate,
    RELATIVE_EASE_OT_transform,
)


def register():
    for cls in _classes:
        bpy.utils.register_class(cls)
    for macro, transform in (
        (RELATIVE_EASE_OT_translate, "TRANSFORM_OT_translate"),
        (RELATIVE_EASE_OT_transform, "TRANSFORM_OT_transform"),
    ):
        for step in ("RELATIVE_EASE_OT_store_ease", transform, "RELATIVE_EASE_OT_restore_ease"):
            macro.define(step)
    if not bpy.app.background:
        # The shortcuts of the user are loaded after the add-ons.
        bpy.app.timers.register(update_shortcuts, first_interval=0.1, persistent=True)


def unregister():
    if bpy.app.timers.is_registered(update_shortcuts):
        bpy.app.timers.unregister(update_shortcuts)
    _remove_shortcuts()
    _stored.clear()
    for cls in reversed(_classes):
        bpy.utils.unregister_class(cls)
