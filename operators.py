# SPDX-FileCopyrightText: 2023-2026 Fede Parodi
# SPDX-License-Identifier: GPL-3.0-or-later

"""Operators that edit the easing of the selected keyframes."""

import bpy
from bpy.props import EnumProperty, FloatProperty
from bpy.types import Operator

from . import easing, edits, preview, variations
from .graph import fits


# Interpolations of Blender that have a button.
#
# Blender names easing types after the segment that follows a keyframe, while other
# animation software names them after the keyframe that the motion reaches or leaves,
# which swaps "in" and "out". The buttons follow the latter, and their descriptions
# tell the name in Blender. The identifiers are neutral to avoid the ambiguity.
INTERPOLATIONS = (
    ('EXPO_A', "Expo In", "Arrive softly (Ease Out in Blender)"),
    ('EXPO_B', "Expo Out", "Start softly (Ease In in Blender)"),
    ('ELASTIC', "Elastic", "Oscillate like a spring"),
    ('BOUNCE', "Bounce", "Bounce like a falling ball"),
)


class KeyframeOperator:
    """Mix-in for operators that work on the selected keyframes."""

    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        if getattr(context, "editable_fcurves", None) is None:
            cls.poll_message_set("There are no F-curves to edit in this editor")
            return False
        return True

    def execute(self, context):
        return self.run(context, self.edit)

    def read(self, context):
        """Read the easing instead of editing it."""
        return self.run(
            context, lambda context, selection: read_selection(self, context, selection)
        )

    def run(self, context, action):
        """Call ``action`` with the selection, or explain why there is none."""
        selection = easing.selected_keyframes(context)
        if selection:
            return action(context, selection)
        if easing.selected_keyframes(context, "visible_fcurves"):
            message = "The selected keyframes are on locked or linked channels"
        else:
            message = "No keyframes selected"
        self.report({'WARNING'}, message)
        return {'CANCELLED'}


class ApplyOperator(KeyframeOperator):
    """Mix-in for the buttons that read the easing with Alt instead of applying it."""

    def invoke(self, context, event):
        if event.alt:
            return self.read(context)
        return self.execute(context)


def read_selection(operator, context, selection):
    """Show the easing of the selected keyframes in the panel.

    This is not left to the operator that reads, because Blender does not show the
    messages of the operators that are called by others.
    """
    handles = easing.read_handles(selection)
    # The influences of the graph are also the ones of the simple view.
    settings = context.scene.relative_ease
    with edits.live_update_disabled():
        for name, value in handles._asdict().items():
            setattr(settings, f"graph_{name}", value)
    show_graph = context.workspace.relative_ease_show_graph
    if show_graph and not fits(handles):
        operator.report(
            {'WARNING'},
            "The handles are too tall for the graph and were shortened. "
            "Copy and paste keeps their exact shape",
        )

    shapes = easing.distinct_shapes(selection, variations.MAX_CURVES, use_heights=show_graph)
    variations.show(context, shapes)
    count = easing.count_segments(selection)
    if len(shapes) > 1:
        operator.report({'INFO'}, f"Read the first of {count} eases, which are different")
    elif count > 1:
        operator.report({'INFO'}, f"Read {count} eases, which are the same")
    return {'FINISHED'}


class RELATIVE_EASE_OT_set_influence(ApplyOperator, Operator):
    bl_idname = "relative_ease.set_influence"
    bl_label = "Set"
    bl_description = "Apply both influences, with flat handles.\nAlt: read them instead"

    def edit(self, context, selection):
        return edits.apply_influences(context, selection)


class RELATIVE_EASE_OT_read_handles(KeyframeOperator, Operator):
    bl_idname = "relative_ease.read_handles"
    bl_label = "Read"
    bl_description = "Read the easing of the selected keyframes"

    def edit(self, context, selection):
        return read_selection(self, context, selection)


class RELATIVE_EASE_OT_set_graph(ApplyOperator, Operator):
    bl_idname = "relative_ease.set_graph"
    bl_label = "Set Bezier Graph"
    bl_description = "Apply this curve to the selected keyframes.\nAlt: read it instead"

    def edit(self, context, selection):
        return edits.apply_graph(context, selection)


class RELATIVE_EASE_OT_set_handles(KeyframeOperator, Operator):
    bl_idname = "relative_ease.set_handles"
    bl_label = "Set Handles"

    shape: EnumProperty(
        name="Shape",
        items=(
            ('FLAT', "Flat", "Horizontal handles"),
            ('VECTOR', "Vector", "Straight lines between keyframes"),
            ('AUTO', "Auto Smooth", "Automatic smooth handles"),
            ('AUTO_CLAMPED', "Auto Clamped", "Automatic handles without overshoot"),
        ),
        default='FLAT',
    )

    @classmethod
    def description(cls, _context, properties):
        return properties.bl_rna.properties["shape"].enum_items[properties.shape].description

    def edit(self, context, selection):
        for fcurve, indices in selection:
            for index in indices:
                if self.shape == 'FLAT':
                    easing.flatten_handles(fcurve.keyframe_points, index)
                else:
                    easing.use_bezier(fcurve.keyframe_points, index)
                    key = fcurve.keyframe_points[index]
                    key.handle_left_type = key.handle_right_type = self.shape
            fcurve.update()
        preview.show(context, selection)
        return {'FINISHED'}


class RELATIVE_EASE_OT_set_interpolation(KeyframeOperator, Operator):
    bl_idname = "relative_ease.set_interpolation"
    bl_label = "Set Interpolation"

    type: EnumProperty(
        name="Type",
        items=INTERPOLATIONS,
        default='EXPO_A',
        options={'HIDDEN'},
    )
    direction: EnumProperty(
        name="Direction",
        items=(
            ('END', "At the End", "Oscillate when arriving"),
            ('START', "At the Start", "Oscillate when leaving"),
        ),
        default='END',
        options={'SKIP_SAVE'},
    )
    # Blender stores both in frames and units of the channel, which would look different
    # in each segment.
    amplitude: FloatProperty(
        name="Amplitude",
        description="Strength, relative to the change of value",
        default=100.0,
        min=0.0,
        soft_max=200.0,
        max=1000.0,
        precision=0,
        subtype='PERCENTAGE',
    )
    period: FloatProperty(
        name="Period",
        description="Duration of each oscillation, relative to the segment",
        default=30.0,
        min=5.0,
        max=100.0,
        precision=0,
        subtype='PERCENTAGE',
    )

    @classmethod
    def description(cls, _context, properties):
        item = properties.bl_rna.properties["type"].enum_items[properties.type]
        return f"{item.name}\n{item.description}.\nRight-click for options"

    def draw(self, _context):
        layout = self.layout
        layout.use_property_split = True
        if self.type in {'ELASTIC', 'BOUNCE'}:
            layout.prop(self, "direction")
        if self.type == 'ELASTIC':
            layout.prop(self, "amplitude")
            layout.prop(self, "period")

    def edit(self, context, selection):
        interpolation = self.type.partition("_")[0]
        if interpolation == 'EXPO':
            is_start = self.type == 'EXPO_B'
        else:
            is_start = self.direction == 'START'
        for fcurve, indices in selection:
            points = fcurve.keyframe_points
            for index in easing.segment_starts(indices):
                key = points[index]
                key.interpolation = interpolation
                key.easing = 'EASE_IN' if is_start else 'EASE_OUT'
                if interpolation == 'ELASTIC' and index + 1 < len(points):
                    change = points[index + 1].co - key.co
                    key.amplitude = abs(change.y) * self.amplitude / 100.0
                    key.period = change.x * self.period / 100.0
            fcurve.update()
        preview.show(context, selection)
        return {'FINISHED'}


_classes = (
    RELATIVE_EASE_OT_set_influence,
    RELATIVE_EASE_OT_read_handles,
    RELATIVE_EASE_OT_set_graph,
    RELATIVE_EASE_OT_set_handles,
    RELATIVE_EASE_OT_set_interpolation,
)


def register():
    for cls in _classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(_classes):
        bpy.utils.unregister_class(cls)
