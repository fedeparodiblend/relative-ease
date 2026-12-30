# SPDX-FileCopyrightText: 2023-2026 Fede Parodi
# SPDX-License-Identifier: GPL-3.0-or-later

"""Scene properties behind the handles and the Bézier graph."""

import bpy
from bpy.props import BoolProperty, FloatProperty, IntProperty, PointerProperty
from bpy.types import PropertyGroup

from . import edits, graph

# Heights that can be reached by dragging their value. Typing them has no limits.
HEIGHT_LIMITS = {"soft_min": -100.0, "soft_max": 100.0}

# Collapsible sections of the panel, and whether they are open at first.
SECTIONS = {"presets": True, "handles": True, "clipboard": False, "settings": False}


# Handles of the graph, from the first keyframe to the second one.
_ORDER = {"right": "first", "left": "second"}


def _update(side, value):
    """Return a callback that edits a value of a handle of the selected keyframes."""

    def update(_self, context):
        edits.edit_value(context, side, value)

    return update


def _graph_influence(side):
    """Return the callbacks for a value that is shared with the simple view."""

    def getter(self):
        return getattr(self, f"influence_{side}")

    def setter(self, value):
        with edits.live_update_disabled():
            setattr(self, f"influence_{side}", value)

    return {"get": getter, "set": setter, "update": _update(side, "influence")}


# Values of the panel
#
# They are rounded to the decimals that are shown. Otherwise, dragging a value close to
# zero would show more of them, such as 0.00178.


def _percentage_property(name, side, value):
    """Return a property for an influence, without decimals."""

    def setter(self, number):
        with edits.live_update_disabled():
            setattr(self, f"influence_{side}", number)

    return IntProperty(
        name=name,
        description=f"Length of the {_ORDER[side] if value == 'influence' else side} handle",
        min=0,
        max=100,
        subtype='PERCENTAGE',
        options=set(),
        get=lambda self: round(getattr(self, f"influence_{side}")),
        set=setter,
        update=_update(side, value),
    )


def _number_property(name, description, side, value, getter, setter, limits):
    """Return a property for a value with two decimals."""

    def set_number(self, number):
        with edits.live_update_disabled():
            setter(self, number)

    return FloatProperty(
        name=name,
        description=description,
        step=1,
        precision=2,
        options=set(),
        **limits,
        # Adding zero turns -0.0 into 0.0.
        get=lambda self: round(getter(self), 2) + 0.0,
        set=set_number,
        update=_update(side, value),
    )


def _factor_property(name, side):
    """Return a property for an influence of the simple view, from 0 to 1."""
    return _number_property(
        name,
        f"Length of the {side} handle",
        side,
        "flat",
        lambda self: getattr(self, f"influence_{side}") / 100.0,
        lambda self, number: setattr(self, f"influence_{side}", number * 100.0),
        {"min": 0.0, "max": 1.0},
    )


def _height_property(name, side):
    """Return a property for the height of a handle of the graph."""
    effect = "anticipate" if side == "right" else "overshoot"
    return _number_property(
        name,
        f"Height of the {_ORDER[side]} handle. 0 is flat, and negative heights {effect}",
        side,
        "height",
        lambda self: getattr(self, f"graph_height_{side}"),
        lambda self, number: setattr(self, f"graph_height_{side}", number),
        HEIGHT_LIMITS,
    )


def _css_property(name, side, axis):
    """Return a property for a coordinate of a handle of the graph."""
    if axis == 0:
        description = f"Time of the {_ORDER[side]} handle, from 0 to 1"
        limits = {"min": 0.0, "max": 1.0}
    else:
        description = f"Value of the {_ORDER[side]} handle. Below 0 or above 1 it overshoots"
        limits = HEIGHT_LIMITS
    return _number_property(
        name,
        description,
        side,
        "height" if axis else "influence",
        lambda self: graph.css_value(self, side, axis),
        lambda self, number: graph.set_css_value(self, side, axis, number),
        limits,
    )


class RelativeEaseSettings(PropertyGroup):
    influence_left: FloatProperty(
        name="Left Handle Influence",
        description="Length of the left handle",
        default=33.0,
        min=0.0,
        max=100.0,
        precision=0,
        subtype='PERCENTAGE',
        options=set(),
        update=_update("left", "flat"),
    )
    influence_right: FloatProperty(
        name="Right Handle Influence",
        description="Length of the right handle",
        default=33.0,
        min=0.0,
        max=100.0,
        precision=0,
        subtype='PERCENTAGE',
        options=set(),
        update=_update("right", "flat"),
    )

    # Shape of the Bézier graph. The influences are the same as above, but here they
    # keep the height of the handles.
    # The heights are factors because Blender spreads the range of a percentage over the
    # width of its slider, which is too sensitive with heights that can overshoot.
    graph_influence_right: FloatProperty(
        name="Right Influence",
        description="Length of the first handle",
        min=0.0,
        max=100.0,
        precision=0,
        subtype='PERCENTAGE',
        options=set(),
        **_graph_influence("right"),
    )
    graph_height_right: FloatProperty(
        name="Right Height",
        description="Height of the first handle. 0 is flat, and negative heights anticipate",
        default=0.0,
        step=1,
        precision=2,
        options=set(),
        update=_update("right", "height"),
        **HEIGHT_LIMITS,
    )
    graph_influence_left: FloatProperty(
        name="Left Influence",
        description="Length of the second handle",
        min=0.0,
        max=100.0,
        precision=0,
        subtype='PERCENTAGE',
        options=set(),
        **_graph_influence("left"),
    )
    graph_height_left: FloatProperty(
        name="Left Height",
        description="Height of the second handle. 0 is flat, and negative heights overshoot",
        default=0.0,
        step=1,
        precision=2,
        options=set(),
        update=_update("left", "height"),
        **HEIGHT_LIMITS,
    )

    # The values that the panel shows.
    percentage_left: _percentage_property("Left Handle Influence", "left", "flat")
    percentage_right: _percentage_property("Right Handle Influence", "right", "flat")
    factor_left: _factor_property("Left Handle Influence", "left")
    factor_right: _factor_property("Right Handle Influence", "right")
    graph_percentage_right: _percentage_property("Right Influence", "right", "influence")
    graph_percentage_left: _percentage_property("Left Influence", "left", "influence")
    shown_height_right: _height_property("Right Height", "right")
    shown_height_left: _height_property("Left Height", "left")

    # The same shape as the four values of `cubic-bezier()` in CSS.
    graph_x1: _css_property("X1", "right", 0)
    graph_y1: _css_property("Y1", "right", 1)
    graph_x2: _css_property("X2", "left", 0)
    graph_y2: _css_property("Y2", "left", 1)


def register():
    bpy.utils.register_class(RelativeEaseSettings)
    bpy.types.Scene.relative_ease = PointerProperty(type=RelativeEaseSettings)
    # Workspaces keep the state of the interface out of the undo history.
    bpy.types.WorkSpace.relative_ease_show_graph = BoolProperty(
        name="Show Bezier Graph", default=True, options=set()
    )
    for name, default in SECTIONS.items():
        setattr(
            bpy.types.WorkSpace,
            f"relative_ease_show_{name}",
            BoolProperty(name=f"Show {name.title()}", default=default, options=set()),
        )


def unregister():
    for name in SECTIONS:
        delattr(bpy.types.WorkSpace, f"relative_ease_show_{name}")
    del bpy.types.WorkSpace.relative_ease_show_graph
    del bpy.types.Scene.relative_ease
    bpy.utils.unregister_class(RelativeEaseSettings)
