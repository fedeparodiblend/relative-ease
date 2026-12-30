# SPDX-FileCopyrightText: 2023-2026 Fede Parodi
# SPDX-License-Identifier: GPL-3.0-or-later

"""Read and write Bézier easing relative to the gap between keyframes.

The influence of a handle is its horizontal length divided by the distance to
the neighboring keyframe on that side: 0% leaves the handle on its keyframe and
100% makes it reach the neighbor. Its height is relative too, to the difference
between the values of both keyframes. The same numbers then give an equivalent
ease on segments of any duration, and on channels of any unit and range.

The first and last keyframes have no neighbor on one side. The motion is imagined to
continue there, with another keyframe at the opposite distance and value of the one on the
other side. An F-curve's only keyframe is imagined between two others with its same value.
"""

import itertools
import math
from typing import NamedTuple

# Gap, in frames, assumed on both sides of an F-curve's only keyframe.
LONE_KEYFRAME_GAP = 30.0

# A handle of zero length has no direction, so its slope would be lost. This is
# short enough to be shown and to behave as 0%.
MIN_INFLUENCE = 0.01

# Handles that are lower than this, relative to their segment, are considered
# horizontal.
FLAT_HEIGHT = 1e-5

# Handles that are this close to the line of the opposite one, relative to their segment,
# look aligned.
ALIGNED_HEIGHT = 1e-3

# F-curves store values in single precision. Differences smaller than this,
# relative to the values, are rounding errors.
VALUE_PRECISION = 2.0**-22


# Handles steeper than this have no usable slope: extending them would send them far
# away from the curve.
VERTICAL_ANGLE = math.radians(89.5)

# Influences and heights closer than this are the same, as the panel rounds them.
SAME_INFLUENCE = 0.5
SAME_HEIGHT = 0.005

# What an edit can change, with the number of values per keyframe. The types go before
# the handles because they can move them. The coordinates only identify the keyframe.
STORED_ATTRIBUTES = {
    "co": 2,
    "interpolation": 1,
    "handle_left_type": 1,
    "handle_right_type": 1,
    "handle_left": 2,
    "handle_right": 2,
}

# Handle types that keep both handles of a keyframe on the same line.
SMOOTH_TYPES = {'ALIGNED', 'AUTO', 'AUTO_CLAMPED'}


class KeyframeEase(NamedTuple):
    """Easing of one keyframe, independent of its position and scale.

    The influences are percentages. The heights are relative to the segment on
    their side, or None if its value does not change and gives nothing to compare
    with. The motion goes through a smooth keyframe without a sudden change of speed.
    """

    left: float
    right: float
    height_left: float | None = None
    height_right: float | None = None
    is_smooth: bool = False


class SegmentInterpolation(NamedTuple):
    """Interpolation of a segment, independent of its duration and change of value."""

    interpolation: str
    easing: str
    # Overshoot of Back, which has no units.
    back: float
    # Settings of Elastic, relative to the segment. 0 is automatic for both.
    amplitude: float
    period: float


class SegmentHandles(NamedTuple):
    """Handles between two keyframes, relative to the size of the segment.

    Influences are percentages. A height of 0 is horizontal, and 1 reaches the value of
    the other keyframe.
    """

    influence_right: float
    height_right: float
    influence_left: float
    height_left: float


def selected_keyframes(context, member="editable_fcurves"):
    """Return ``(fcurve, indices)`` for each F-curve with a selection.

    A keyframe counts as selected when its control point or either of its
    handles is selected.

    F-curves come from a context member, so they are the ones listed in the
    current editor. Keyframes can remain selected on objects and channels that
    are no longer shown, and those must never be edited.
    """
    selection = []
    # The context member is None or missing outside the animation editors.
    for fcurve in getattr(context, member, None) or ():
        points = fcurve.keyframe_points
        # Much faster than going through the keyframes of long F-curves.
        states = []
        for name in ("select_control_point", "select_left_handle", "select_right_handle"):
            values = [False] * len(points)
            points.foreach_get(name, values)
            states.append(values)
        indices = [index for index, state in enumerate(zip(*states)) if any(state)]
        if indices:
            selection.append((fcurve, indices))
    return selection


def has_selection(context):
    """Return whether there are keyframes to edit, without looking for all of them."""
    for fcurve in getattr(context, "editable_fcurves", None) or ():
        points = fcurve.keyframe_points
        for name in ("select_control_point", "select_left_handle", "select_right_handle"):
            values = [False] * len(points)
            points.foreach_get(name, values)
            if any(values):
                return True
    return False


def _is_selected(key):
    return key.select_control_point or key.select_left_handle or key.select_right_handle


def is_vertical(angle):
    """Return whether an angle between a handle and its segment is a right angle."""
    return abs(angle) > VERTICAL_ANGLE


def _segments(selection):
    """Yield the segments that a selection covers, as ``(points, first, second)``.

    They are described by the right handle of the first keyframe and the left handle
    of the second one. Both are the same for a keyframe selected on its own.
    """
    for fcurve, indices in selection:
        points = fcurve.keyframe_points
        if len(indices) == 2:
            yield (points, *indices)
            continue
        selected = set(indices)
        for index in indices:
            if index + 1 in selected:
                yield points, index, index + 1
            elif index - 1 not in selected:
                yield points, index, index


def _is_moving(points, first, second):
    """Return whether the value changes, as otherwise handles have no height."""
    return bool(
        segment_height(points, first, "right") or segment_height(points, second, "left")
    )


def reference_segment(selection):
    """Return the segment that represents a selection, or None if it is empty.

    It is the first one with movement, so that channels that are keyed without being
    animated are ignored. Two keyframes are preferred over one.
    """
    best, best_score = None, None
    for segment in _segments(selection):
        score = (_is_moving(*segment), segment[1] != segment[2])
        if all(score):
            return segment
        if best is None or score > best_score:
            best, best_score = segment, score
    return best


def reference_channel(selection):
    """Return the item of a selection to copy from: the first one with movement."""
    return next(
        (item for item in selection if any(_is_moving(*part) for part in _segments([item]))),
        selection[0],
    )


def read_handles(selection):
    """Return the `SegmentHandles` of the segment that represents a selection."""
    return _segment_handles(*reference_segment(selection))


def count_segments(selection):
    """Return the number of segments with movement that a selection covers."""
    return sum(_is_moving(*segment) for segment in _segments(selection))


def distinct_shapes(selection, max_shapes, max_segments=None, use_heights=True):
    """Return the different `SegmentHandles` of the segments with movement.

    It stops after finding some shapes, or after checking some segments. Without
    heights, they are different if their influences are.
    """
    shapes = []
    moving = (segment for segment in _segments(selection) if _is_moving(*segment))
    for segment in itertools.islice(moving, max_segments):
        handles = _segment_handles(*segment)
        if not use_heights:
            handles = handles._replace(height_right=0.0, height_left=0.0)
        if not any(_is_same_shape(handles, other) for other in shapes):
            shapes.append(handles)
            if len(shapes) == max_shapes:
                break
    return shapes


def _is_same_shape(handles, other):
    """Return whether two shapes look the same with the precision of the panel."""
    return (
        abs(handles.influence_right - other.influence_right) < SAME_INFLUENCE
        and abs(handles.influence_left - other.influence_left) < SAME_INFLUENCE
        and abs(handles.height_right - other.height_right) < SAME_HEIGHT
        and abs(handles.height_left - other.height_left) < SAME_HEIGHT
    )


def known_handle(segment, side):
    """Return the influence and height of a handle, or None if the value is constant."""
    points, first, second = segment
    index = first if side == "right" else second
    if not segment_height(points, index, side):
        return None
    return _segment_handle(points, index, side)


def _segment_handles(points, first, second):
    """Return the right handle of a keyframe and the left handle of another."""
    return SegmentHandles(
        *_segment_handle(points, first, "right"),
        *_segment_handle(points, second, "left"),
    )


def _segment_handle(points, index, side):
    """Return the influence and height of a handle."""
    length, height = handle_offset(points, index, side)
    # Allow for the precision of the keyframes on distant frames.
    influence = length * 100.0 if length > 1.5 * MIN_INFLUENCE / 100.0 else 0.0
    return influence, height


def segment_starts(indices):
    """Return the keyframes that start the segments covered by a selection.

    Selecting consecutive keyframes covers the segments between them. A keyframe
    selected on its own covers the segment that follows it.
    """
    selected = set(indices)
    return [index for index in indices if index + 1 in selected or index - 1 not in selected]


def neighbor_gaps(points, index):
    """Return the distance in frames to the previous and next keyframes.

    The ones that do not exist are imagined, as explained at the top of this file.
    """
    frame = points[index].co.x
    left = frame - points[index - 1].co.x if index > 0 else 0.0
    right = points[index + 1].co.x - frame if index < len(points) - 1 else 0.0
    return (left or right or LONE_KEYFRAME_GAP, right or left or LONE_KEYFRAME_GAP)


def segment_height(points, index, side):
    """Return the change of value from a keyframe to its neighbor on one side.

    It is exactly zero if both have the same value. The neighbors that do not exist are
    imagined, as explained at the top of this file.
    """
    step = 1 if side == "right" else -1
    value = points[index].co.y
    if 0 <= index + step < len(points):
        return _value_change(value, points[index + step].co.y)
    if 0 <= index - step < len(points):
        return -_value_change(value, points[index - step].co.y)
    return 0.0


def _value_change(start, end):
    """Return the difference between two values, without rounding errors."""
    change = end - start
    return change if abs(change) > VALUE_PRECISION * max(abs(start), abs(end)) else 0.0


def read_ease(points, index):
    """Return the `KeyframeEase` of a keyframe."""
    key = points[index]
    gap_left, gap_right = neighbor_gaps(points, index)
    heights = [_relative_height(points, index, side) for side in ("left", "right")]
    if key.handle_left.y == key.co.y == key.handle_right.y:
        # A rest point, even where the value does not change.
        heights = [0.0, 0.0]
    return KeyframeEase(
        left=max(0.0, (key.co.x - key.handle_left.x) / gap_left * 100.0),
        right=max(0.0, (key.handle_right.x - key.co.x) / gap_right * 100.0),
        height_left=heights[0],
        height_right=heights[1],
        is_smooth={key.handle_left_type, key.handle_right_type} <= SMOOTH_TYPES,
    )


def _relative_height(points, index, side):
    """Return the height of a handle relative to its segment, or None if it is unknown."""
    height = segment_height(points, index, side)
    key = points[index]
    offset = _value_change(key.co.y, getattr(key, f"handle_{side}").y)
    if abs(offset) <= FLAT_HEIGHT * abs(height):
        return 0.0
    return offset / height if height else None


def read_interpolation(points, index):
    """Return the `SegmentInterpolation` that starts at a keyframe, or None at the last one."""
    if index + 1 >= len(points):
        return None
    key = points[index]
    change = abs(segment_height(points, index, "right"))
    return SegmentInterpolation(
        interpolation=key.interpolation,
        easing=key.easing,
        back=key.back,
        amplitude=key.amplitude / change if change else 0.0,
        period=key.period / (points[index + 1].co.x - key.co.x),
    )


def write_interpolation(points, index, segment):
    """Apply a `SegmentInterpolation` to the segment that starts at a keyframe."""
    key = points[index]
    key.interpolation = segment.interpolation
    key.easing = segment.easing
    if segment.interpolation == 'BACK':
        key.back = segment.back
    elif segment.interpolation == 'ELASTIC' and index + 1 < len(points):
        change = points[index + 1].co - key.co
        key.amplitude = abs(change.y) * segment.amplitude
        key.period = change.x * segment.period


def write_influence(points, index, left=None, right=None, flat=False):
    """Set the influence of a keyframe's handles, and make their segments Bezier.

    Their slope is preserved, unless they have to be flat. Sides left as None keep
    their influence, but follow the slope of the other side if they are aligned.
    """
    use_bezier(points, index, left is not None, right is not None)
    _write_influence(points, index, left, right, flat)


def _write_influence(points, index, left=None, right=None, flat=False):
    key = points[index]
    gap_left, gap_right = neighbor_gaps(points, index)
    _make_handles_editable(key, left is not None, right is not None)

    if left is not None:
        _resize_handle(points, index, "left", -gap_left * max(left, MIN_INFLUENCE) / 100.0, flat)
    if right is not None:
        _resize_handle(points, index, "right", gap_right * max(right, MIN_INFLUENCE) / 100.0, flat)

    if key.handle_left.y == key.co.y == key.handle_right.y:
        key.handle_left_type = key.handle_right_type = 'ALIGNED'


def write_ease(points, index, ease, sides=("left", "right")):
    """Apply a `KeyframeEase` to the handles of a keyframe, without its interpolation.

    The handles keep their slope on the sides where the height is not known.
    """
    if not sides:
        return
    _write_influence(points, index, **{side: getattr(ease, side) for side in sides})

    gap_left, gap_right = neighbor_gaps(points, index)
    lengths = {
        "left": -gap_left * max(ease.left, MIN_INFLUENCE) / 100.0,
        "right": gap_right * max(ease.right, MIN_INFLUENCE) / 100.0,
    }
    slopes = {}
    for side in sides:
        length = lengths[side]
        height = getattr(ease, f"height_{side}")
        if height == 0.0:
            slopes[side] = 0.0
        elif height is not None:
            slopes[side] = height * segment_height(points, index, side) / length
    if not slopes:
        return

    if ease.is_smooth:
        slope = common_slope(slopes.values())
        slopes = {"left": slope, "right": slope}

    key = points[index]
    # Other types would make Blender move the opposite handle.
    key.handle_left_type = key.handle_right_type = 'FREE'
    for side, slope in slopes.items():
        _set_handle(key, side, lengths[side], slope * lengths[side])
    if len(slopes) == 2 and slopes["left"] == slopes["right"]:
        key.handle_left_type = key.handle_right_type = 'ALIGNED'


def common_slope(slopes):
    """Return a slope for both handles of a smooth keyframe.

    The segments next to it can have other proportions than the ones that the
    easing comes from, so each side can need a different slope. The gentlest one
    does not overshoot, and a keyframe where the motion turns back is flat.
    """
    slopes = list(slopes)
    if min(slopes) < 0.0 < max(slopes):
        return 0.0
    return min(slopes, key=abs)


def write_handles(points, indices, right=None, left=None):
    """Give both handles of some keyframes the shape of a curve.

    The handles are positions in a segment that goes from (0, 0) to (1, 1). The
    ones left as None are not edited.
    """
    offsets = {
        "right": right,
        "left": None if left is None else (1.0 - left[0], 1.0 - left[1]),
    }
    for index in indices:
        for side, offset in offsets.items():
            if offset is not None:
                write_handle(points, index, side, offset)


def handle_offset(points, index, side):
    """Return the offset of a handle, relative to the size of its segment."""
    ease = read_ease(points, index)
    length = getattr(ease, side) / 100.0
    height = getattr(ease, f"height_{side}") or 0.0
    # Blender shortens the handles that are longer than their segment.
    return (length, height) if length <= 1.0 else (1.0, height / length)


def move_handle(points, index, side, influence):
    """Set the influence of a handle by moving it horizontally, at the same height."""
    key = points[index]
    length = getattr(read_ease(points, index), side) / 100.0
    height = getattr(key, f"handle_{side}").y - key.co.y
    # Blender shortens the handles that are longer than their segment.
    height /= max(length, 1.0)
    gap_left, gap_right = neighbor_gaps(points, index)
    gap = -gap_left if side == "left" else gap_right

    use_bezier(points, index, left=side == "left", right=side == "right")
    # Other types would make Blender move the handles.
    key.handle_left_type = key.handle_right_type = 'FREE'
    _set_handle(key, side, gap * max(influence, MIN_INFLUENCE) / 100.0, height)
    _align_handles(points, index, side)


def write_handle(points, index, side, offset):
    """Place a handle, with an offset relative to the size of its segment."""
    gap_left, gap_right = neighbor_gaps(points, index)
    gap = -gap_left if side == "left" else gap_right
    use_bezier(points, index, left=side == "left", right=side == "right")
    key = points[index]
    # Other types would make Blender move the handles.
    key.handle_left_type = key.handle_right_type = 'FREE'
    _set_handle(
        key,
        side,
        offset[0] * gap,
        offset[1] * segment_height(points, index, side),
    )
    _align_handles(points, index, side)


def flatten_handles(points, index):
    """Make both handles horizontal, turning the keyframe into a rest point."""
    key = points[index]
    use_bezier(points, index)
    # Automatic and vector handles would be recalculated by Blender.
    key.handle_left_type = key.handle_right_type = 'FREE'
    key.handle_left.y = key.handle_right.y = key.co.y
    key.handle_left_type = key.handle_right_type = 'ALIGNED'


def use_bezier(points, index, left=True, right=True):
    """Make the segments next to a keyframe follow its handles.

    The interpolation of a segment belongs to the keyframe that starts it, so
    the left handle depends on the previous keyframe. Holds are usually deliberate,
    so they are kept there unless that keyframe is selected too.
    """
    if left and index > 0:
        previous = points[index - 1]
        if previous.interpolation != 'CONSTANT' or _is_selected(previous):
            previous.interpolation = 'BEZIER'
    if right:
        points[index].interpolation = 'BEZIER'


def store_keyframes(selection):
    """Return the state of the selected F-curves, to use with `restore_keyframes`.

    States can be compared. All the keyframes are included, because reading them in
    bulk is faster than going through the ones that an edit can change.
    """
    state = []
    for fcurve, _indices in selection:
        points = fcurve.keyframe_points
        attributes = {}
        for name, size in STORED_ATTRIBUTES.items():
            values = [0.0 if size == 2 else 0] * (len(points) * size)
            points.foreach_get(name, values)
            attributes[name] = values
        state.append((fcurve, attributes))
    return state


def restore_keyframes(state):
    """Undo the changes made to the handles since `store_keyframes`."""
    for fcurve, attributes in state:
        for name, values in attributes.items():
            if name != "co":
                fcurve.keyframe_points.foreach_set(name, values)
        fcurve.update()


def _make_handles_editable(key, edit_left, edit_right):
    """Replace the handle types that Blender recalculates on its own.

    This follows what Blender does when a handle is moved by hand: automatic
    handles become aligned and vector handles become free.
    """
    automatic = {'AUTO', 'AUTO_CLAMPED'}
    if key.handle_left_type in automatic:
        key.handle_left_type = 'ALIGNED'
    elif edit_left and key.handle_left_type == 'VECTOR':
        key.handle_left_type = 'FREE'
    if key.handle_right_type in automatic:
        key.handle_right_type = 'ALIGNED'
    elif edit_right and key.handle_right_type == 'VECTOR':
        key.handle_right_type = 'FREE'


def _resize_handle(points, index, side, offset_x, flat):
    """Give a handle a new horizontal offset from its keyframe.

    Unless it has to be flat, its slope is preserved. Handles that are vertical or point
    the wrong way have no usable slope, so they are made horizontal.
    """
    key = points[index]
    handle = getattr(key, f"handle_{side}")
    delta_x = handle.x - key.co.x
    delta_y = handle.y - key.co.y

    if flat or delta_x * offset_x <= 0.0 or _is_vertical_handle(points, index, side):
        _set_handle(key, side, offset_x, 0.0)
        _follow_slope(key, side, 0.0)
        return

    _set_handle(key, side, offset_x, delta_y / delta_x * offset_x)


def _is_vertical_handle(points, index, side):
    key = points[index]
    handle = getattr(key, f"handle_{side}")
    gap = neighbor_gaps(points, index)[0 if side == "left" else 1]
    # Without a change of value, the slope is compared with the rest of the curve.
    height = segment_height(points, index, side) or _value_range(points, index)
    return is_vertical(
        math.atan2(abs((handle.y - key.co.y) / height), abs(handle.x - key.co.x) / gap)
    )


def _align_handles(points, index, side):
    """Make the handles of a keyframe aligned if they look so, after editing one side."""
    key = points[index]
    if not key.handle_left.y == key.co.y == key.handle_right.y:
        opposite = "right" if side == "left" else "left"
        edited, other = (getattr(key, f"handle_{name}") - key.co for name in (side, opposite))
        if edited.x * other.x >= 0.0:
            return
        for name, offset, line in ((side, edited, other), (opposite, other, edited)):
            distance = abs(offset.y - line.y / line.x * offset.x)
            if distance > ALIGNED_HEIGHT * abs(segment_height(points, index, name)):
                return
        # Blender aligns handles by preserving their length, which would change their
        # influence unless they are already on the same line.
        _set_handle(key, opposite, other.x, edited.y / edited.x * other.x)
    key.handle_left_type = key.handle_right_type = 'ALIGNED'


def _set_handle(key, side, offset_x, offset_y):
    setattr(key, f"handle_{side}", (key.co.x + offset_x, key.co.y + offset_y))


def _follow_slope(key, side, slope):
    """Keep the handles aligned after changing the slope of one of them.

    Blender aligns handles by preserving their length, which would change the
    influence of the opposite handle. Here its horizontal length is preserved.
    """
    opposite = "right" if side == "left" else "left"
    if getattr(key, f"handle_{opposite}_type") == 'ALIGNED':
        offset_x = getattr(key, f"handle_{opposite}").x - key.co.x
        _set_handle(key, opposite, offset_x, slope * offset_x)
    else:
        setattr(key, f"handle_{side}_type", 'FREE')


def _value_range(points, index):
    """Return the difference between the extreme values around a keyframe.

    The whole F-curve is used when the surrounding values are equal. The range
    is infinite when there are no differences to compare with.
    """
    values = [key.co.y for key in points[max(index - 1, 0) : index + 2]]
    value_range = max(values) - min(values)
    if value_range == 0.0:
        values = [key.co.y for key in points]
        value_range = max(values) - min(values)
    return value_range or math.inf
