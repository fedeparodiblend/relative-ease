# SPDX-FileCopyrightText: 2023-2026 Fede Parodi
# SPDX-License-Identifier: GPL-3.0-or-later

"""Geometry of the Bézier graph.

The graph is a segment between two keyframes, from (0, 0) to (1, 1). The right
handle belongs to the first keyframe and the left handle to the second one.
"""

import math

from .easing import MIN_INFLUENCE

# Heights that the graph shows, where 1 is the height of the segment. Handles can go
# further, but not by dragging them in the graph.
HEIGHT_MIN, HEIGHT_MAX = -1.0, 2.0

# Keyframes that the handles belong to.
KEYFRAMES = {"right": (0.0, 0.0), "left": (1.0, 1.0)}

# Length used for an influence of zero, which is too short to be seen but keeps the
# slope of the handles of the keyframes.
MIN_LENGTH = MIN_INFLUENCE / 100.0

CURVE_SAMPLES = 64

OPPOSITE = {"right": "left", "left": "right"}


def _offset(influence, height):
    return (min(max(influence / 100.0, MIN_LENGTH), 1.0), height)


def _position(side, offset):
    return offset if side == "right" else (1.0 - offset[0], 1.0 - offset[1])


def handle_offset(settings, side):
    """Return the distance from a handle to its keyframe, toward the other one."""
    influence = getattr(settings, f"graph_influence_{side}")
    return _offset(influence, getattr(settings, f"graph_height_{side}"))


def set_handle_offset(settings, side, x, y):
    """Change the influence and height of a handle to place it at a distance."""
    x = min(max(x, MIN_LENGTH), 1.0)
    setattr(settings, f"graph_height_{side}", y)
    # Allow for the precision of the lengths that are read from keyframes.
    setattr(settings, f"graph_influence_{side}", x * 100.0 if x > 1.5 * MIN_LENGTH else 0.0)


def handle_position(settings, side):
    """Return the position of a handle in the segment."""
    return _position(side, handle_offset(settings, side))


def set_handle_position(settings, side, x, y):
    """Change the influence and height of a handle to place it at a position."""
    set_handle_offset(settings, side, *_position(side, (x, y)))


def segment_positions(handles):
    """Return the positions of the right and left handles of some `SegmentHandles`."""
    return (
        _position("right", _offset(handles.influence_right, handles.height_right)),
        _position("left", _offset(handles.influence_left, handles.height_left)),
    )


def mirror_handle(settings, side, names=("influence", "height")):
    """Give the opposite handle the same influence and height as this one."""
    for name in names:
        value = getattr(settings, f"graph_{name}_{side}")
        setattr(settings, f"graph_{name}_{OPPOSITE[side]}", value)


def css_value(settings, side, axis):
    """Return a coordinate of a handle, as in the `cubic-bezier()` of CSS."""
    if axis == 0:
        # An influence of zero is exact, unlike the length that is used to draw it.
        length = getattr(settings, f"graph_influence_{side}") / 100.0
        return length if side == "right" else 1.0 - length
    return handle_position(settings, side)[1]


def set_css_value(settings, side, axis, value):
    """Change a coordinate of a handle without moving it along the other axis."""
    position = list(handle_position(settings, side))
    position[axis] = value
    set_handle_position(settings, side, *position)


def limit_height(height):
    """Return the closest height that the graph shows."""
    return min(max(height, HEIGHT_MIN), HEIGHT_MAX)


def is_visible(position):
    """Return whether a position is at a height that the graph shows."""
    # Allow for the precision of the values of the keyframes.
    return abs(position[1] - limit_height(position[1])) < 0.005


def visible_position(side, position):
    """Return the position of a handle, or the last one of its line that the graph shows."""
    height = limit_height(position[1])
    if height == position[1]:
        return position
    x, y = KEYFRAMES[side]
    factor = (height - y) / (position[1] - y)
    return (x + factor * (position[0] - x), height)


def snap_to_keyframes(position, reach):
    """Attract a position to the height of either keyframe, if within reach."""
    x, y = position
    for height in (0.0, 1.0):
        if abs(y - height) <= reach:
            return (x, height)
    return (x, y)


def is_on_keyframe(position):
    """Return whether a position is at the height of either keyframe."""
    return any(math.isclose(position[1], height, abs_tol=1e-4) for height in (0.0, 1.0))


def project_on_handle(position, side, handle):
    """Return the closest visible point to a position along the direction of a handle."""
    origin = KEYFRAMES[side]
    direction = (handle[0] - origin[0], handle[1] - origin[1])
    offset = (position[0] - origin[0], position[1] - origin[1])
    length = direction[0] ** 2 + direction[1] ** 2
    factor = (offset[0] * direction[0] + offset[1] * direction[1]) / length
    # Stay within the limits of the handle, so that the angle does not change.
    width = abs(direction[0])
    factor = min(max(factor, MIN_LENGTH / width), 1.0 / width)
    if direction[1]:
        limit = HEIGHT_MAX if direction[1] > 0.0 else HEIGHT_MIN
        factor = min(factor, (limit - origin[1]) / direction[1])
    return (origin[0] + factor * direction[0], origin[1] + factor * direction[1])


def distance_to_line(point, start, end):
    """Return the distance between a point and a line segment."""
    delta = (end[0] - start[0], end[1] - start[1])
    length = delta[0] ** 2 + delta[1] ** 2
    if length == 0.0:
        return math.dist(point, start)
    factor = ((point[0] - start[0]) * delta[0] + (point[1] - start[1]) * delta[1]) / length
    factor = min(max(factor, 0.0), 1.0)
    return math.dist(point, (start[0] + factor * delta[0], start[1] + factor * delta[1]))


def curve_points(right, left):
    """Return points along the Bézier curve that the handles define."""
    points = []
    for index in range(CURVE_SAMPLES + 1):
        t = index / CURVE_SAMPLES
        weights = (3.0 * (1.0 - t) ** 2 * t, 3.0 * (1.0 - t) * t**2, t**3)
        points.append(
            tuple(
                weights[0] * right[axis] + weights[1] * left[axis] + weights[2] for axis in (0, 1)
            )
        )
    return points
