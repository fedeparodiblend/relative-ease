# SPDX-FileCopyrightText: 2023-2026 Fede Parodi
# SPDX-License-Identifier: GPL-3.0-or-later

"""Copy the easing of some keyframes and paste it on others.

Everything is relative to the neighboring keyframes, so it adapts to segments with other
durations and to channels with other units.
"""

from typing import NamedTuple

import bpy
from bpy.types import Operator

from . import easing, preview, read_mode
from .operators import KeyframeOperator


class CopiedKeyframe(NamedTuple):
    """Easing of a keyframe, with the interpolation of the segments next to it."""

    ease: easing.KeyframeEase
    # Interpolation of the segment that starts at the keyframe, or None if it is the last.
    segment: easing.SegmentInterpolation | None = None
    # Type of interpolation of the segment that ends at it, or None if it is the first.
    previous: str | None = None

    @property
    def sides(self):
        """Return the sides of the handles that shape the motion."""
        following = self.segment.interpolation if self.segment else None
        types = {"left": self.previous, "right": following}
        return [side for side, kind in types.items() if kind in {None, 'BEZIER'}]


# Copied keyframes, in time order. Kept for the whole session so that they can be pasted
# into another file.
_keyframes = []


def size():
    """Return the number of copied keyframes."""
    return len(_keyframes)


def copy_keyframe(points, index):
    """Return the `CopiedKeyframe` of a keyframe."""
    keyframe = CopiedKeyframe(
        ease=easing.read_ease(points, index),
        segment=easing.read_interpolation(points, index),
        previous=points[index - 1].interpolation if index > 0 else None,
    )
    if len(keyframe.sides) < 2:
        # Only one handle is used, so it does not have to be aligned with the other.
        keyframe = keyframe._replace(ease=keyframe.ease._replace(is_smooth=False))
    elif keyframe.ease.is_smooth and len(points) > 1:
        # The outer handle of the first and last keyframes follows the one that is used.
        if index == 0:
            keyframe = keyframe._replace(ease=keyframe.ease._replace(height_left=None))
        elif index == len(points) - 1:
            keyframe = keyframe._replace(ease=keyframe.ease._replace(height_right=None))
    return keyframe


def paste_keyframes(points, indices, keyframes):
    """Apply some `CopiedKeyframe` to as many keyframes as possible, in order."""
    pasted = dict(zip(indices, keyframes))
    for index, keyframe in pasted.items():
        easing.write_ease(points, index, keyframe.ease, keyframe.sides)
    for index, keyframe in pasted.items():
        if keyframe.segment is not None:
            easing.write_interpolation(points, index, keyframe.segment)
        # The segment before belongs to another keyframe. It has to be Bezier to follow
        # the handle, but other interpolations are not extended to it.
        if index - 1 not in pasted and keyframe.previous == 'BEZIER':
            easing.use_bezier(points, index, right=False)


def _count(number, noun):
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def paste_message(copied, counts):
    """Return the level and text that tell what was pasted.

    The counts are the number of selected keyframes of each channel.
    """
    channels = f" on {len(counts)} channels" if len(counts) > 1 else ""
    fewer = sum(count < copied for count in counts)
    more = sum(count > copied for count in counts)
    if not fewer and not more:
        return {'INFO'}, f"Pasted {_count(copied, 'keyframe')}{channels}"
    if len(set(counts)) > 1:
        details = []
        if fewer:
            details.append(f"{fewer} had fewer keyframes selected than copied")
        if more:
            details.append(f"{more} had more, and the last ones were not changed")
        return {'WARNING'}, f"Pasted{channels}: {'; '.join(details)}"
    if fewer:
        return (
            {'WARNING'},
            f"Pasted only the first {counts[0]} of {copied} copied keyframes{channels}",
        )
    extra = counts[0] - copied
    unchanged = "The last selected one was" if extra == 1 else f"The last {extra} selected were"
    return (
        {'WARNING'},
        f"Pasted {_count(copied, 'keyframe')}{channels}. {unchanged} not changed",
    )


class RELATIVE_EASE_OT_copy(KeyframeOperator, Operator):
    bl_idname = "relative_ease.copy"
    bl_label = "Copy"
    bl_description = "Copy the easing and interpolation of the selected keyframes"
    bl_options = {'REGISTER'}

    def run(self, context, action):
        # Copying nothing is the way to clear the clipboard. Keyframes that are selected on
        # locked channels are not nothing.
        if _keyframes and not easing.selected_keyframes(context, "visible_fcurves"):
            _keyframes.clear()
            read_mode.redraw_sidebars(context)
            self.report({'INFO'}, "No keyframes selected. The clipboard was cleared")
            return {'FINISHED'}
        return super().run(context, action)

    def edit(self, _context, selection):
        fcurve, indices = easing.reference_channel(selection)
        _keyframes[:] = [copy_keyframe(fcurve.keyframe_points, index) for index in indices]

        message = f"Copied {_count(len(indices), 'keyframe')}"
        if len(selection) > 1:
            message += f" from the first moving channel of {len(selection)}"
        self.report({'INFO'}, message)
        return {'FINISHED'}


class RELATIVE_EASE_OT_paste(KeyframeOperator, Operator):
    bl_idname = "relative_ease.paste"
    bl_label = "Paste"
    bl_description = "Paste on the selected keyframes of each channel, in order"

    @classmethod
    def poll(cls, context):
        if not super().poll(context):
            return False
        if not _keyframes:
            cls.poll_message_set("Copy at least one keyframe first")
            return False
        return True

    def edit(self, context, selection):
        for fcurve, indices in selection:
            paste_keyframes(fcurve.keyframe_points, indices, _keyframes)
            fcurve.update()
        self.report(*paste_message(size(), [len(indices) for _fcurve, indices in selection]))
        preview.show(context, selection)
        return {'FINISHED'}


_classes = (
    RELATIVE_EASE_OT_copy,
    RELATIVE_EASE_OT_paste,
)


def register():
    for cls in _classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(_classes):
        bpy.utils.unregister_class(cls)
    _keyframes.clear()
