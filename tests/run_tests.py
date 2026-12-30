# SPDX-FileCopyrightText: 2023-2026 Fede Parodi
# SPDX-License-Identifier: GPL-3.0-or-later

"""Tests for the add-on, run inside Blender.

Usage, from the root of the repository:

    blender --background --factory-startup --python-exit-code 1 --python tests/run_tests.py
"""

import importlib.util
import math
import sys
import tempfile
import types
import unittest
from pathlib import Path
from typing import NamedTuple

import bpy

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = "relative_ease"

SAMPLE_KEYS = ((1, 0.0), (21, 5.0), (51, 20.0))


def load_addon():
    spec = importlib.util.spec_from_file_location(
        PACKAGE, ROOT / "__init__.py", submodule_search_locations=[str(ROOT)]
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[PACKAGE] = module
    spec.loader.exec_module(module)
    return module


addon = load_addon()


class AddonTestCase(unittest.TestCase):
    """Provides an animated object and a Graph Editor to run operators in."""

    editor = 'GRAPH_EDITOR'

    def setUp(self):
        addon.register()
        self.addCleanup(addon.unregister)

        bpy.data.batch_remove(bpy.data.objects)
        self.obj = self.add_object("Animated")
        bpy.context.view_layer.objects.active = self.obj

        window = bpy.context.window_manager.windows[0]
        area = max(window.screen.areas, key=lambda item: item.width * item.height)
        area.type = self.editor
        self.dopesheet = area.spaces.active.dopesheet
        self.dopesheet.show_only_selected = True
        self.dopesheet.show_hidden = False
        self.dopesheet.filter_text = ""
        region = next(item for item in area.regions if item.type == 'WINDOW')
        override = bpy.context.temp_override(window=window, area=area, region=region)
        override.__enter__()
        self.addCleanup(override.__exit__, None, None, None)

        self.settings = bpy.context.scene.relative_ease
        self.reset_graph()

    def reset_graph(self):
        for side in ("left", "right"):
            self.settings.property_unset(f"influence_{side}")
            self.settings.property_unset(f"graph_height_{side}")

    def place_handle(self, side, x, y):
        """Move a handle of the graph without editing the keyframes."""
        with addon.edits.live_update_disabled():
            addon.graph.set_handle_position(self.settings, side, x, y)

    @staticmethod
    def add_object(name):
        obj = bpy.data.objects.new(name, None)
        bpy.context.scene.collection.objects.link(obj)
        obj.select_set(True)
        return obj

    @staticmethod
    def fcurves(obj):
        """Return every F-curve of an object, including those not shown in the editor."""
        action = obj.animation_data.action
        if hasattr(action, "layers"):
            return list(action.layers[0].strips[0].channelbags[0].fcurves)
        return list(action.fcurves)  # Blender 4.3 and older.

    def animate(self, keys=SAMPLE_KEYS, axis=0, obj=None):
        obj = obj or self.obj
        for frame, value in keys:
            obj.location[axis] = value
            obj.keyframe_insert("location", index=axis, frame=frame)
        fcurve = next(item for item in self.fcurves(obj) if item.array_index == axis)
        self.select(fcurve)
        return fcurve

    @staticmethod
    def snapshot(fcurve):
        return [
            (
                key.interpolation,
                key.easing,
                key.handle_left_type,
                key.handle_right_type,
                *key.handle_left,
                *key.handle_right,
                key.select_control_point,
            )
            for key in fcurve.keyframe_points
        ]

    # Keyframes must be fetched again after running an operator, since updating an
    # F-curve can move its keyframes in memory.
    @staticmethod
    def select(fcurve, *indices):
        for index, key in enumerate(fcurve.keyframe_points):
            state = index in indices
            key.select_control_point = state
            key.select_left_handle = state
            key.select_right_handle = state

    def assertInfluence(self, fcurve, index, left, right):
        ease = addon.operators.easing.read_ease(fcurve.keyframe_points, index)
        self.assertAlmostEqual(ease.left, left, places=2)
        self.assertAlmostEqual(ease.right, right, places=2)


class InfluenceTests(AddonTestCase):
    def test_set_is_relative_to_each_neighbor(self):
        fcurve = self.animate()
        self.select(fcurve, 1)
        with addon.edits.live_update_disabled():
            self.settings.influence_left = 50
            self.settings.influence_right = 80
        bpy.ops.relative_ease.set_influence()

        key = fcurve.keyframe_points[1]
        self.assertAlmostEqual(key.handle_left.x, 11.0, places=3)
        self.assertAlmostEqual(key.handle_right.x, 45.0, places=3)

    def make_free(self, fcurve, index, left, right):
        """Give a keyframe free handles at the given positions."""
        key = fcurve.keyframe_points[index]
        key.handle_left_type = key.handle_right_type = 'FREE'
        key.handle_left, key.handle_right = left, right

    def apply_keeping_slope(self, **influences):
        with addon.edits.live_update_disabled():
            for side, value in influences.items():
                setattr(self.settings, f"influence_{side}", value)
        selection = addon.easing.selected_keyframes(bpy.context)
        sides = tuple(influences)
        addon.edits.apply_influences(bpy.context, selection, sides, keep_slope=True)

    def test_value_only_edits_its_own_side(self):
        fcurve = self.animate()
        self.select(fcurve, 1)
        self.make_free(fcurve, 1, (11, 3), (31, 9))
        self.settings.influence_left = 75

        key = fcurve.keyframe_points[1]
        self.assertEqual(key.handle_left[:], (6.0, 5.0))
        self.assertEqual(key.handle_right[:], (31.0, 9.0))

    def test_handles_are_flat(self):
        fcurve = self.animate()
        for handle_type in ('AUTO', 'AUTO_CLAMPED', 'ALIGNED', 'VECTOR', 'FREE'):
            with self.subTest(handle_type=handle_type):
                self.make_free(fcurve, 1, (11, 3), (31, 7))
                key = fcurve.keyframe_points[1]
                key.handle_left_type = key.handle_right_type = handle_type
                fcurve.update()
                self.select(fcurve, 1)
                bpy.ops.relative_ease.set_influence()
                key = fcurve.keyframe_points[1]
                self.assertEqual((key.handle_left.y, key.handle_right.y), (5.0, 5.0))
                self.assertInfluence(fcurve, 1, 33, 33)

    def test_smooth_keyframes_stay_smooth(self):
        fcurve = self.animate()
        self.select(fcurve, 1)
        key = fcurve.keyframe_points[1]
        key.handle_left_type = key.handle_right_type = 'AUTO'
        fcurve.update()
        before = fcurve.keyframe_points[1].handle_right.x
        self.settings.influence_left = 75
        key = fcurve.keyframe_points[1]
        self.assertEqual(key.handle_right.y, 5.0)
        self.assertAlmostEqual(key.handle_right.x, before, places=3)

    def test_slope_can_be_kept(self):
        fcurve = self.animate()
        self.select(fcurve, 1)
        self.make_free(fcurve, 1, (11, 3), (31, 5))
        self.apply_keeping_slope(left=100)

        key = fcurve.keyframe_points[1]
        self.assertAlmostEqual(key.handle_left.x, 1.0, places=3)
        self.assertAlmostEqual(key.handle_left.y, 1.0, places=3)

    def test_slope_survives_zero_influence(self):
        fcurve = self.animate()
        self.select(fcurve, 1)
        self.make_free(fcurve, 1, (11, 3), (31, 5))
        self.apply_keeping_slope(left=0)
        self.apply_keeping_slope(left=50)
        key = fcurve.keyframe_points[1]
        self.assertAlmostEqual(key.handle_left.y, 3.0, places=1)

    def test_vertical_handles_become_flat(self):
        for scale in (1.0, 1e-4, 1e4):
            for length in (0.0, 0.001):
                with self.subTest(scale=scale, length=length):
                    fcurve = self.animate(keys=[(frame, v * scale) for frame, v in SAMPLE_KEYS])
                    self.select(fcurve, 1)
                    left, right = (21 - length, 2 * scale), (21 + length, 12 * scale)
                    self.make_free(fcurve, 1, left, right)
                    self.apply_keeping_slope(left=50, right=50)
                    key = fcurve.keyframe_points[1]
                    self.assertEqual((key.handle_left.y, key.handle_right.y), (key.co.y,) * 2)

    def test_vector_handle_keeps_the_new_influence(self):
        fcurve = self.animate()
        self.select(fcurve, 1)
        key = fcurve.keyframe_points[1]
        key.handle_left_type = 'VECTOR'
        fcurve.update()
        self.settings.influence_left = 80
        key = fcurve.keyframe_points[1]
        self.assertAlmostEqual(key.handle_left.x, 5.0, places=3)

    def test_end_and_lone_keyframes(self):
        fcurve = self.animate()
        self.select(fcurve, 0, 2)
        with addon.edits.live_update_disabled():
            self.settings.influence_left = 40
            self.settings.influence_right = 60
        bpy.ops.relative_ease.set_influence()
        self.assertInfluence(fcurve, 0, 40, 60)
        self.assertInfluence(fcurve, 2, 40, 60)

        lone = self.animate(keys=((1, 0.0),), axis=1)
        self.select(lone, 0)
        bpy.ops.relative_ease.set_influence()
        self.assertInfluence(lone, 0, 40, 60)

    def test_steep_handles_keep_the_slope(self):
        fcurve = self.animate()
        self.select(fcurve, 1)
        self.make_free(fcurve, 1, (20.5, 2), (21.5, 8))
        key = fcurve.keyframe_points[1]
        key.handle_left_type = key.handle_right_type = 'ALIGNED'
        for left, right in ((33, 33), (100, 100), (10, 80)):
            with self.subTest(left=left, right=right):
                self.apply_keeping_slope(left=left, right=right)
                key = fcurve.keyframe_points[1]
                for handle in (key.handle_left, key.handle_right):
                    slope = (handle.y - key.co.y) / (handle.x - key.co.x)
                    self.assertAlmostEqual(slope, 6.0, places=3)
                self.assertInfluence(fcurve, 1, left, right)

    def test_left_influence_reshapes_the_previous_segment(self):
        for interpolation in ('LINEAR', 'EXPO'):
            with self.subTest(interpolation=interpolation):
                fcurve = self.animate()
                for key in fcurve.keyframe_points:
                    key.interpolation = interpolation
                self.select(fcurve, 1)
                before = fcurve.evaluate(15)
                self.settings.influence_left = 90
                self.assertNotAlmostEqual(fcurve.evaluate(15), before, places=1)
                # The next segment does not depend on the left handle.
                self.assertEqual(fcurve.keyframe_points[1].interpolation, interpolation)

    def test_previous_hold_is_kept(self):
        fcurve = self.animate()
        fcurve.keyframe_points[0].interpolation = 'CONSTANT'
        self.select(fcurve, 1)
        bpy.ops.relative_ease.set_influence()
        self.assertEqual(fcurve.keyframe_points[0].interpolation, 'CONSTANT')
        for selected in ((0,), (0, 1)):
            fcurve.keyframe_points[0].interpolation = 'CONSTANT'
            self.select(fcurve, *selected)
            self.settings.influence_left = 50
            bpy.ops.relative_ease.set_influence()
            self.assertEqual(fcurve.keyframe_points[0].interpolation, 'BEZIER')


class ReadTests(AddonTestCase):
    def read(self):
        """Read the easing. Returns the result and the reported messages."""
        messages = []

        class Operator(addon.operators.KeyframeOperator):
            edit = addon.operators.RELATIVE_EASE_OT_read_handles.edit

            def report(self, _level, message):
                messages.append(message)

        return Operator().execute(bpy.context), messages

    def set_influences(self, fcurve, *influences):
        for index, (left, right) in enumerate(influences):
            addon.operators.easing.write_influence(fcurve.keyframe_points, index, left, right)
        fcurve.update()

    def assertSliders(self, left, right):
        self.assertAlmostEqual(self.settings.influence_left, left, places=2)
        self.assertAlmostEqual(self.settings.influence_right, right, places=2)

    def test_reading_leaves_the_keyframe_untouched(self):
        fcurve = self.animate()
        self.select(fcurve, 1)
        key = fcurve.keyframe_points[1]
        key.handle_left_type = key.handle_right_type = 'FREE'
        key.handle_left = (10.8, 3)
        key.interpolation = 'LINEAR'
        before = self.snapshot(fcurve)

        self.assertEqual(self.read()[0], {'FINISHED'})
        self.assertAlmostEqual(self.settings.influence_left, 51, places=3)
        self.assertEqual(self.snapshot(fcurve), before)

    def test_aligned_keyframes_read_the_first_channel(self):
        first, second = self.animate(axis=0), self.animate(axis=1)
        self.set_influences(first, (10, 10), (20, 70), (10, 10))
        self.set_influences(second, (10, 10), (45, 55), (10, 10))
        self.select(first, 1)
        self.select(second, 1)
        self.assertEqual(self.read()[0], {'FINISHED'})
        self.assertSliders(20, 70)

    def test_two_keyframes_read_the_handles_between_them(self):
        fcurve = self.animate()
        self.set_influences(fcurve, (11, 22), (33, 44), (55, 66))
        self.select(fcurve, 0, 1)
        self.assertEqual(self.read()[0], {'FINISHED'})
        self.assertSliders(33, 22)
        self.select(fcurve, 1, 2)
        self.assertEqual(self.read()[0], {'FINISHED'})
        self.assertSliders(55, 44)

    def test_two_aligned_pairs_read_the_first_channel(self):
        first, second = self.animate(axis=0), self.animate(axis=1)
        self.set_influences(first, (11, 22), (33, 44), (55, 66))
        self.set_influences(second, (15, 25), (35, 45), (60, 70))
        self.select(first, 0, 1)
        self.select(second, 0, 1)
        self.assertEqual(self.read()[0], {'FINISHED'})
        self.assertSliders(33, 22)

    def test_incomplete_channels_are_skipped(self):
        first, second = self.animate(axis=0), self.animate(axis=1)
        self.set_influences(second, (15, 25), (35, 45), (60, 70))
        self.select(first, 0)
        self.select(second, 0, 1)
        self.assertEqual(self.read()[0], {'FINISHED'})
        self.assertSliders(35, 25)

    def test_empty_selections_are_explained(self):
        self.animate()
        self.assertEqual(self.read(), ({'CANCELLED'}, ["No keyframes selected"]))

    def test_long_selections_read_the_first_segment(self):
        fcurve = self.animate(keys=[(1 + 10 * index, index) for index in range(5)])
        self.set_influences(fcurve, *[(30, 60)] * 5)
        self.select(fcurve, *range(5))
        # Automatic handles are flat at both ends only, and angles are only in the graph.
        workspace = bpy.context.workspace
        self.addCleanup(setattr, workspace, "relative_ease_show_graph", True)
        for show_graph, message in (
            (True, "Read the first of 4 eases, which are different"),
            (False, "Read 4 eases, which are the same"),
        ):
            workspace.relative_ease_show_graph = show_graph
            self.assertEqual(self.read(), ({'FINISHED'}, [message]))
            self.assertSliders(30, 60)

        self.set_influences(fcurve, *[(10 + 10 * index, 20 + 10 * index) for index in range(5)])
        result, messages = self.read()
        self.assertEqual(messages, ["Read the first of 4 eases, which are different"])
        self.assertSliders(20, 20)

    def test_keyframes_on_different_frames_read_the_first_one(self):
        first, second = self.animate(axis=0), self.animate(axis=1)
        self.set_influences(first, (11, 22), (33, 44), (55, 66))
        self.select(first, 0)
        self.select(second, 1)
        self.assertEqual(self.read()[0], {'FINISHED'})
        self.assertSliders(11, 22)

    def test_channels_without_movement_are_ignored(self):
        still = [self.animate(keys=((1, 7.0), (21, 7.0), (51, 7.0)), axis=axis) for axis in (0, 1)]
        moving = self.animate(axis=2)
        for fcurve in (*still, moving):
            self.select(fcurve, 0, 1)
        with addon.edits.live_update_disabled():
            addon.graph.set_handle_position(self.settings, "right", 0.2, 0.7)
            addon.graph.set_handle_position(self.settings, "left", 0.6, 1.2)
        bpy.ops.relative_ease.set_graph()
        self.reset_graph()
        for selected in ((0, 1), (0, 1, 2)):
            for fcurve in (*still, moving):
                self.select(fcurve, *selected)
            self.assertEqual(self.read()[0], {'FINISHED'})
            for side, expected in (("right", (0.2, 0.7)), ("left", (0.6, 1.2))):
                position = addon.graph.handle_position(self.settings, side)
                self.assertAlmostEqual(position[0], expected[0], places=3)
                self.assertAlmostEqual(position[1], expected[1], places=3)

    def test_segments_without_movement_are_ignored(self):
        fcurve = self.animate(keys=((1, 0.0), (11, 0.0), (21, 0.0), (31, 8.0), (41, 8.0)))
        self.set_influences(fcurve, (1, 2), (3, 4), (5, 60), (70, 8), (9, 10))
        self.select(fcurve, *range(5))
        self.assertEqual(self.read(), ({'FINISHED'}, []))
        self.assertSliders(70, 60)

    def test_only_still_channels(self):
        fcurve = self.animate(keys=((1, 7.0), (21, 7.0)))
        self.set_influences(fcurve, (10, 20), (30, 40))
        self.select(fcurve, 0, 1)
        self.assertEqual(self.read(), ({'FINISHED'}, []))
        self.assertSliders(30, 20)

    def test_buttons_show_the_messages_of_reading(self):
        fcurve = self.animate(keys=[(1 + 10 * index, index) for index in range(5)])
        self.select(fcurve, *range(5))
        bpy.ops.relative_ease.set_handles(shape='FLAT')
        messages = []

        class Button(addon.operators.ApplyOperator):
            def report(self, _level, message):
                messages.append(message)

        Button().invoke(bpy.context, types.SimpleNamespace(alt=True))
        self.assertEqual(messages, ["Read 4 eases, which are the same"])

    def test_locked_channels_are_explained(self):
        fcurve = self.animate()
        self.select(fcurve, 1)
        fcurve.lock = True
        result, messages = self.read()
        self.assertEqual(result, {'CANCELLED'})
        self.assertIn("locked", messages[0])


class ShapeTests(AddonTestCase):
    def test_flat(self):
        fcurve = self.animate()
        self.select(fcurve, 1)
        bpy.ops.relative_ease.set_handles(shape='FLAT')
        key = fcurve.keyframe_points[1]
        self.assertEqual(key.handle_left.y, key.co.y)
        self.assertEqual(key.handle_right.y, key.co.y)

    def test_automatic_types(self):
        fcurve = self.animate()
        self.select(fcurve, 1)
        for shape in ('AUTO', 'AUTO_CLAMPED'):
            bpy.ops.relative_ease.set_handles(shape=shape)
            key = fcurve.keyframe_points[1]
            self.assertEqual((key.handle_left_type, key.handle_right_type), (shape, shape))

    def test_vector_makes_straight_segments(self):
        fcurve = self.animate()
        self.select(fcurve, 0, 1)
        bpy.ops.relative_ease.set_handles(shape='VECTOR')
        for index in (0, 1):
            key = fcurve.keyframe_points[index]
            self.assertEqual((key.handle_left_type, key.handle_right_type), ('VECTOR', 'VECTOR'))
        for frame, value in ((6, 1.25), (11, 2.5), (16, 3.75)):
            self.assertAlmostEqual(fcurve.evaluate(frame), value, places=4)

    def test_expo_variants(self):
        fcurve = self.animate(keys=((1, 0.0), (101, 1.0)))
        self.select(fcurve, 0)
        bpy.ops.relative_ease.set_interpolation(type='EXPO_A')
        self.assertGreater(fcurve.evaluate(26), 0.8)
        bpy.ops.relative_ease.set_interpolation(type='EXPO_B')
        self.assertLess(fcurve.evaluate(76), 0.2)


    def test_expo_only_affects_the_selected_segments(self):
        keys = [(1 + 10 * index, index % 2) for index in range(6)]
        for selected, expected in (
            ((2,), {2}),
            ((2, 3), {2}),
            ((1, 2, 3), {1, 2}),
            ((0, 1, 4), {0, 4}),
            ((0, 2), {0, 2}),
        ):
            with self.subTest(selected=selected):
                fcurve = self.animate(keys=keys)
                for key in fcurve.keyframe_points:
                    key.interpolation = 'BEZIER'
                self.select(fcurve, *selected)
                bpy.ops.relative_ease.set_interpolation(type='EXPO_A')
                points = enumerate(fcurve.keyframe_points)
                self.assertEqual({i for i, key in points if key.interpolation == 'EXPO'}, expected)


class ClipboardTests(AddonTestCase):
    def test_paste_adapts_to_the_new_duration(self):
        source = self.animate()
        target = self.animate(keys=((1, 0.0), (101, 300.0), (111, 100.0)), axis=1)
        self.select(source, 1)
        self.settings.influence_left = 20
        self.settings.influence_right = 90
        bpy.ops.relative_ease.copy()
        self.select(source)
        self.select(target, 1)
        bpy.ops.relative_ease.paste()
        self.assertInfluence(target, 1, 20, 90)

    def test_flat_handles_are_pasted_flat(self):
        source = self.animate()
        target = self.animate(axis=1)
        self.select(source, 1)
        bpy.ops.relative_ease.set_handles(shape='FLAT')
        bpy.ops.relative_ease.copy()
        self.select(source)
        self.select(target, 1)
        bpy.ops.relative_ease.paste()
        key = target.keyframe_points[1]
        self.assertEqual((key.handle_left.y, key.handle_right.y), (key.co.y, key.co.y))

    def test_many_keyframes(self):
        fcurve = self.animate(keys=[(1 + 10 * i, i % 3) for i in range(50)])
        self.select(fcurve, *range(50))
        self.assertEqual(bpy.ops.relative_ease.copy(), {'FINISHED'})
        self.assertEqual(addon.clipboard.size(), 50)
        self.assertEqual(bpy.ops.relative_ease.paste(), {'FINISHED'})

    def paste_on(self, fcurve, *indices):
        """Paste on some keyframes, and return which ones have changed."""
        self.select(fcurve, *indices)
        before = self.snapshot(fcurve)
        self.assertEqual(bpy.ops.relative_ease.paste(), {'FINISHED'})
        after = self.snapshot(fcurve)
        return [index for index, state in enumerate(before) if state != after[index]]

    def animate_many(self, count, axis):
        fcurve = self.animate(
            keys=[(1 + 10 * index, (index % 3) * 2.0) for index in range(count)], axis=axis
        )
        self.select(fcurve)
        return fcurve

    def test_different_number_of_keyframes(self):
        source = self.animate_many(8, 0)
        self.select(source, 1, 2, 3, 4)
        for index, key in enumerate(source.keyframe_points):
            key.interpolation = ('BEZIER', 'LINEAR', 'BOUNCE', 'SINE')[index % 4]
        bpy.ops.relative_ease.copy()
        self.select(source)
        target = self.animate_many(8, 1)
        self.assertEqual(self.paste_on(target, 1, 2, 3), [1, 2, 3])
        target = self.animate_many(8, 2)
        self.assertEqual(self.paste_on(target, 1, 2, 3, 4, 5, 6), [1, 2, 3, 4])

    def test_messages(self):
        for copied, counts, level, text in (
            (1, [1], 'INFO', "Pasted 1 keyframe"),
            (6, [6, 6], 'INFO', "Pasted 6 keyframes on 2 channels"),
            (6, [5], 'WARNING', "Pasted only the first 5 of 6 copied keyframes"),
            (4, [6], 'WARNING', "Pasted 4 keyframes. The last 2 selected were not changed"),
            (4, [5], 'WARNING', "Pasted 4 keyframes. The last selected one was not changed"),
            (
                4,
                [3, 4, 6],
                'WARNING',
                "Pasted on 3 channels: 1 had fewer keyframes selected than copied; "
                "1 had more, and the last ones were not changed",
            ),
        ):
            with self.subTest(copied=copied, counts=counts):
                self.assertEqual(addon.clipboard.paste_message(copied, counts), ({level}, text))

    def motion(self, fcurve, first, second):
        """Return the values between two keyframes, relative to them."""
        start, end = (fcurve.keyframe_points[index].co.copy() for index in (first, second))
        return [
            (fcurve.evaluate(start.x + (end.x - start.x) * step / 20) - start.y) / (end.y - start.y)
            for step in range(20)
        ]

    def check_interpolation(self, interpolation, direction, amplitude, target_keys):
        source = self.animate()
        key = source.keyframe_points[0]
        key.interpolation, key.easing = interpolation, direction
        key.back, key.amplitude, key.period = 3.0, amplitude, 5.0
        source.keyframe_points[1].interpolation = 'LINEAR'
        source.update()
        expected = self.motion(source, 0, 1) + self.motion(source, 1, 2)
        self.select(source, 0, 1, 2)
        bpy.ops.relative_ease.copy()
        self.select(source)

        target = self.animate(keys=target_keys, axis=1)
        self.select(target, 0, 1, 2)
        bpy.ops.relative_ease.paste()
        key = target.keyframe_points[0]
        self.assertEqual((key.interpolation, key.easing), (interpolation, direction))
        for value, other in zip(expected, self.motion(target, 0, 1) + self.motion(target, 1, 2)):
            self.assertAlmostEqual(value, other, places=2)
        self.select(target)

    def test_interpolation_is_copied(self):
        up = ((1, -100.0), (101, 300.0), (111, 350.0))
        down = ((1, 100.0), (101, -300.0), (111, -350.0))
        items = bpy.types.Keyframe.bl_rna.properties["interpolation"].enum_items
        for interpolation in items.keys():
            for direction in ('AUTO', 'EASE_IN', 'EASE_OUT', 'EASE_IN_OUT'):
                # The first segment changes by 5. Blender gives another shape to the
                # elastic curves that go down when their amplitude is greater than that.
                for amplitude, target in ((0.0, down), (3.0, down), (5.0, down), (8.0, up)):
                    with self.subTest(
                        interpolation=interpolation, direction=direction, amplitude=amplitude
                    ):
                        self.check_interpolation(interpolation, direction, amplitude, target)

    def test_unknown_segments_are_not_changed(self):
        # There is nothing before the first keyframe, nor after the last one.
        source = self.animate()
        self.select(source, 0, 1, 2)
        bpy.ops.relative_ease.copy()
        self.select(source)
        target = self.animate(keys=[(1 + 10 * i, i % 3) for i in range(5)], axis=1)
        for key in target.keyframe_points:
            key.interpolation = 'LINEAR'
        self.paste_on(target, 1, 2, 3)
        self.assertEqual(
            [key.interpolation for key in target.keyframe_points],
            ['LINEAR', 'BEZIER', 'BEZIER', 'LINEAR', 'LINEAR'],
        )

    def test_the_segment_before_only_becomes_bezier(self):
        for interpolation, expected in (
            ('BEZIER', 'BEZIER'),
            ('BOUNCE', 'SINE'),
            ('CONSTANT', 'SINE'),
        ):
            with self.subTest(interpolation=interpolation):
                source = self.animate()
                source.keyframe_points[0].interpolation = interpolation
                self.select(source, 1)
                bpy.ops.relative_ease.copy()
                self.select(source)
                target = self.animate(axis=1)
                target.keyframe_points[0].interpolation = 'SINE'
                left = target.keyframe_points[1].handle_left[:]
                self.paste_on(target, 1)
                self.assertEqual(target.keyframe_points[0].interpolation, expected)
                if interpolation != 'BEZIER':
                    self.assertEqual(target.keyframe_points[1].handle_left[:], left)
                self.select(target)

    def test_copying_nothing_clears_the_clipboard(self):
        fcurve = self.animate()
        self.select(fcurve, 0, 1)
        bpy.ops.relative_ease.copy()
        fcurve.lock = True
        self.assertEqual(bpy.ops.relative_ease.copy(), {'CANCELLED'})
        self.assertEqual(addon.clipboard.size(), 2)
        fcurve.lock = False
        self.select(fcurve)
        self.assertEqual(bpy.ops.relative_ease.copy(), {'FINISHED'})
        self.assertEqual(addon.clipboard.size(), 0)
        self.assertFalse(bpy.ops.relative_ease.paste.poll())
        self.assertEqual(bpy.ops.relative_ease.copy(), {'CANCELLED'})

    def test_copy_ignores_channels_without_movement(self):
        still = self.animate(keys=((1, 2.0), (21, 2.0), (51, 2.0)))
        moving = self.animate(axis=1)
        moving.keyframe_points[1].interpolation = 'BOUNCE'
        self.select(still, 0, 1, 2)
        self.select(moving, 0, 1, 2)
        bpy.ops.relative_ease.copy()
        copied = addon.clipboard._keyframes[1]
        self.assertEqual(copied.segment.interpolation, 'BOUNCE')


class SelectionTests(AddonTestCase):
    """Only what the current editor shows as editable may be changed.

    Keyframes keep their selection when their object or channel is deselected,
    hidden, locked or filtered out, so every case starts with all the keyframes
    selected. Blender's own operators are the reference for each one.
    """

    # Whether each case can be edited in the Graph Editor and in the Dope Sheet.
    cases = {
        "object deselected": (False, False),
        "object deselected but shown": (True, True),
        "object hidden": (False, False),
        "object hidden, all objects shown": (False, False),
        "channel deselected": (True, True),
        "channel hidden in the Graph Editor": (False, True),
        "channel locked": (False, False),
        "channel muted": (True, True),
        "channel filtered out by name": (False, False),
    }

    def prepare(self, case):
        """Create two animated objects and put the second one in the given state."""
        bpy.data.batch_remove(bpy.data.objects)
        self.dopesheet.show_only_selected = True
        self.dopesheet.filter_text = ""
        first, second = self.add_object("First"), self.add_object("Second")
        bpy.context.view_layer.objects.active = first
        for obj in (first, second):
            for axis in (0, 1):
                fcurve = self.animate(axis=axis, obj=obj)
                fcurve.select = True
                self.select(fcurve, 0, 1, 2)

        channel = self.fcurves(second)[0]
        if case.startswith("object deselected"):
            second.select_set(False)
        elif case.startswith("object hidden"):
            second.hide_set(True)
        if case.endswith("shown"):
            self.dopesheet.show_only_selected = False
        if case == "channel deselected":
            channel.select = False
        elif case.startswith("channel hidden"):
            channel.hide = True
        elif case == "channel locked":
            channel.lock = True
        elif case == "channel muted":
            channel.mute = True
        elif case.startswith("channel filtered"):
            self.dopesheet.filter_text = "Y Location"
        bpy.context.view_layer.update()
        return second

    def native_edit(self):
        operators = bpy.ops.graph if self.editor == 'GRAPH_EDITOR' else bpy.ops.action
        operators.handle_type(type='FREE')

    def move_sliders(self):
        self.settings.influence_left = 71
        self.settings.influence_right = 72

    def paste(self):
        ease = addon.operators.easing.KeyframeEase(left=80.0, right=20.0)
        addon.clipboard._keyframes[:] = [addon.clipboard.CopiedKeyframe(ease)] * 3
        bpy.ops.relative_ease.paste()

    def test_edits_match_blender(self):
        edits = {
            "Blender": self.native_edit,
            "sliders": self.move_sliders,
            "set": bpy.ops.relative_ease.set_influence,
            "flat": lambda: bpy.ops.relative_ease.set_handles(shape='FLAT'),
            "auto": lambda: bpy.ops.relative_ease.set_handles(shape='AUTO'),
            "expo": lambda: bpy.ops.relative_ease.set_interpolation(type='EXPO_A'),
            "paste": self.paste,
        }
        for case, expected in self.cases.items():
            for name, edit in edits.items():
                with self.subTest(case=case, edit=name):
                    obj = self.prepare(case)
                    before = self.snapshot(self.fcurves(obj)[0])
                    edit()
                    changed = self.snapshot(self.fcurves(obj)[0]) != before
                    self.assertEqual(changed, expected[self.editor != 'GRAPH_EDITOR'])

    def test_nothing_editable_is_reported_without_errors(self):
        for attribute in ("lock", "hide"):
            if attribute == "hide" and self.editor != 'GRAPH_EDITOR':
                continue  # Hiding channels has no effect in the Dope Sheet.
            fcurve = self.animate()
            self.select(fcurve, 0, 1, 2)
            setattr(fcurve, attribute, True)
            before = self.snapshot(fcurve)
            for operator, arguments in (
                (bpy.ops.relative_ease.set_influence, {}),
                (bpy.ops.relative_ease.set_handles, {"shape": 'AUTO'}),
                (bpy.ops.relative_ease.set_interpolation, {"type": 'EXPO_B'}),
                (bpy.ops.relative_ease.copy, {}),
            ):
                with self.subTest(attribute=attribute, operator=operator.idname_py()):
                    self.assertEqual(operator(**arguments), {'CANCELLED'})
                    self.assertEqual(self.snapshot(self.fcurves(self.obj)[0]), before)
            setattr(self.fcurves(self.obj)[0], attribute, False)

    def test_actions_not_in_use_are_untouched(self):
        fcurve = self.animate()
        self.select(fcurve, 0, 1, 2)
        action = self.obj.animation_data.action
        action.use_fake_user = True
        self.addCleanup(bpy.data.actions.remove, action)
        before = self.snapshot(fcurve)

        self.obj.animation_data.action = None
        self.select(self.animate(), 0, 1, 2)
        self.move_sliders()
        self.obj.animation_data.action = action
        self.assertEqual(self.snapshot(self.fcurves(self.obj)[0]), before)

    def test_shared_action_is_edited_once(self):
        self.select(self.animate(), 1)
        other = self.add_object("Other")
        other.animation_data_create().action = self.obj.animation_data.action
        if hasattr(other.animation_data, "action_slot"):
            other.animation_data.action_slot = self.obj.animation_data.action_slot
        self.assertEqual(len(addon.operators.easing.selected_keyframes(bpy.context)), 1)

    def test_linked_animation_is_untouched(self):
        self.select(self.animate(), 0, 1, 2)
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / "library.blend")
            bpy.data.libraries.write(path, {self.obj})
            bpy.data.batch_remove(bpy.data.objects)
            with bpy.data.libraries.load(path, link=True) as (source, target):
                target.objects = source.objects
            linked = target.objects[0]
            self.addCleanup(bpy.data.libraries.remove, linked.library)
            bpy.context.scene.collection.objects.link(linked)
            linked.select_set(True)
            before = self.snapshot(self.fcurves(linked)[0])
            self.move_sliders()
            self.assertEqual(self.snapshot(self.fcurves(linked)[0]), before)

    def test_channels_without_keyframes(self):
        fcurve = self.animate()
        while fcurve.keyframe_points:
            fcurve.keyframe_points.remove(fcurve.keyframe_points[0])
        fcurve.modifiers.new('NOISE')
        self.assertEqual(bpy.ops.relative_ease.set_influence(), {'CANCELLED'})

    def test_no_objects(self):
        bpy.data.batch_remove(bpy.data.objects)
        self.move_sliders()
        self.assertEqual(bpy.ops.relative_ease.set_influence(), {'CANCELLED'})

    def test_subframes_and_negative_frames(self):
        fcurve = self.animate(keys=((-20.5, 0.0), (-10.25, 4.0), (0.0, 1.0)))
        self.select(fcurve, 1)
        self.move_sliders()
        self.assertInfluence(fcurve, 1, 71, 72)


class DopeSheetTests(InfluenceTests, ReadTests, ShapeTests, ClipboardTests, SelectionTests):
    """Repeats every test in the Dope Sheet."""

    editor = 'DOPESHEET_EDITOR'

    def test_shape_key_mode(self):
        bpy.data.batch_remove(bpy.data.objects)
        obj = bpy.data.objects.new("Shape", bpy.data.meshes.new("Shape"))
        bpy.context.scene.collection.objects.link(obj)
        bpy.context.view_layer.objects.active = obj
        obj.select_set(True)
        obj.shape_key_add(name="Basis")
        shape = obj.shape_key_add(name="Key")
        for frame, value in ((1, 0.0), (21, 0.2), (51, 1.0)):
            shape.value = value
            shape.keyframe_insert("value", frame=frame)

        space = bpy.context.space_data
        self.addCleanup(setattr, space, "mode", 'DOPESHEET')
        space.mode = 'SHAPEKEY'
        fcurve = self.fcurves(obj.data.shape_keys)[0]
        self.select(fcurve, 1)
        self.move_sliders()
        self.assertInfluence(self.fcurves(obj.data.shape_keys)[0], 1, 71, 72)

    def test_panel_is_hidden_without_fcurves(self):
        space = bpy.context.space_data
        self.addCleanup(setattr, space, "mode", 'DOPESHEET')
        panel = bpy.types.DOPESHEET_PT_relative_ease
        for mode, shown in (('DOPESHEET', True), ('TIMELINE', True), ('MASK', False)):
            with self.subTest(mode=mode):
                space.mode = mode
                self.assertEqual(panel.poll(bpy.context), shown)

    def test_every_mode(self):
        self.select(self.animate(), 1)
        space = bpy.context.space_data
        self.addCleanup(setattr, space, "mode", 'DOPESHEET')
        for mode in ('TIMELINE', 'ACTION', 'SHAPEKEY', 'GPENCIL', 'MASK', 'CACHEFILE'):
            with self.subTest(mode=mode):
                space.mode = mode
                self.move_sliders()
                if bpy.ops.relative_ease.set_influence.poll():
                    result = bpy.ops.relative_ease.set_influence()
                    edited = {'FINISHED'} if mode in {'TIMELINE', 'ACTION'} else {'CANCELLED'}
                    self.assertEqual(result, edited)


class PreviewTests(AddonTestCase):
    """Edits from the Dope Sheet are drawn on Graph Editors not showing the channel."""

    editor = 'DOPESHEET_EDITOR'

    def setUp(self):
        super().setUp()
        areas = bpy.context.window.screen.areas
        self.graph = next(area for area in areas if area.type == 'PROPERTIES')
        self.graph.type = 'GRAPH_EDITOR'
        self.addCleanup(setattr, self.graph, "type", 'PROPERTIES')
        self.addCleanup(addon.preview.clear)

    def previews(self):
        return addon.preview._previews.get(self.graph.as_pointer(), [])

    def test_hidden_channel(self):
        fcurve = self.animate()
        self.select(fcurve, 1)
        fcurve.hide = True
        for edit in (
            lambda: setattr(self.settings, "influence_left", 60),
            bpy.ops.relative_ease.set_influence,
            lambda: bpy.ops.relative_ease.set_handles(shape='FLAT'),
            lambda: bpy.ops.relative_ease.set_interpolation(type='EXPO_A'),
        ):
            addon.preview.clear()
            edit()
            self.assertEqual(len(self.previews()), 1)
            self.assertTrue(self.fcurves(self.obj)[0].hide)

        curve = self.previews()[0]
        self.assertEqual((curve.points[0], curve.points[-1]), ((1.0, 0.0), (51.0, 20.0)))
        self.assertEqual(len(curve.handles), 1)

    def test_visible_channels_are_not_previewed(self):
        self.select(self.animate(), 1)
        self.settings.influence_left = 60
        self.assertFalse(self.previews())

    def test_channel_filtered_out_of_the_graph_editor(self):
        self.graph.spaces.active.dopesheet.filter_text = "Scale"
        self.addCleanup(setattr, self.graph.spaces.active.dopesheet, "filter_text", "")
        self.select(self.animate(), 1)
        self.settings.influence_left = 60
        self.assertEqual(len(self.previews()), 1)

    def test_copying_is_not_an_edit(self):
        fcurve = self.animate()
        self.select(fcurve, 1)
        fcurve.hide = True
        bpy.ops.relative_ease.copy()
        self.assertFalse(self.previews())

    def test_rotations_use_the_displayed_unit(self):
        for frame, value in ((1, 0.0), (21, 1.0), (51, 3.141592653589793)):
            self.obj.rotation_euler[0] = value
            self.obj.keyframe_insert("rotation_euler", index=0, frame=frame)
        fcurve = self.fcurves(self.obj)[0]
        self.select(fcurve, 1)
        fcurve.hide = True
        self.settings.influence_left = 60
        self.assertAlmostEqual(self.previews()[0].points[-1][1], 180.0, places=3)

    def test_disabling_the_addon_removes_the_preview(self):
        fcurve = self.animate()
        self.select(fcurve, 1)
        fcurve.hide = True
        self.settings.influence_left = 60
        addon.unregister()
        self.assertFalse(self.previews())
        self.assertIsNone(addon.preview._draw_handler)
        addon.register()


class GraphTests(AddonTestCase):
    def test_default_curve_is_flat_at_both_ends(self):
        widget = sys.modules[f"{PACKAGE}.graph"]
        right = widget.handle_position(self.settings, "right")
        left = widget.handle_position(self.settings, "left")
        for value, expected in zip((*right, *left), (0.33, 0.0, 0.67, 1.0)):
            self.assertAlmostEqual(value, expected, places=5)
        points = widget.curve_points(right, left)
        self.assertEqual((points[0], points[-1]), ((0.0, 0.0), (1.0, 1.0)))

    def test_positions_round_trip(self):
        widget = sys.modules[f"{PACKAGE}.graph"]
        for side in ("right", "left"):
            for position in ((0.2, 0.7), (0.5, -0.4), (0.9, 1.6), (0.33, 0.0)):
                with self.subTest(side=side, position=position):
                    self.place_handle(side, *position)
                    result = widget.handle_position(self.settings, side)
                    self.assertAlmostEqual(result[0], position[0], places=4)
                    self.assertAlmostEqual(result[1], position[1], places=4)

    def test_only_the_influence_is_limited(self):
        self.place_handle("right", -3.0, 9.0)
        x, y = addon.graph.handle_position(self.settings, "right")
        self.assertAlmostEqual(x, 0.0, places=3)
        self.assertAlmostEqual(y, 9.0, places=4)

    def drag(self, side, position, alt=False):
        """Drag a handle in the graph from where it is visible to a position."""
        view = addon.curve_widget.GraphView.__new__(addon.curve_widget.GraphView)
        view.settings, view.scale, view.unit_y = self.settings, 1.0, 100.0
        view.right, view.left = view.position("right"), view.position("left")
        event = types.SimpleNamespace(alt=alt, shift=False)
        with addon.edits.live_update_disabled():
            view.move_handle(side, position, view, event)
        return addon.graph.handle_position(self.settings, side)

    def test_tall_handles_are_grabbed_at_the_edge_of_the_graph(self):
        for side, position, expected in (
            ("right", (0.5, 0.4), (0.5, 0.4)),
            ("right", (0.5, 4.0), (0.25, 2.0)),
            ("right", (0.8, -4.0), (0.2, -1.0)),
            ("left", (0.5, 5.0), (0.875, 2.0)),
            ("left", (0.2, -3.0), (0.6, -1.0)),
        ):
            with self.subTest(side=side, position=position):
                visible = addon.graph.visible_position(side, position)
                self.assertHandle(visible, expected)
                self.assertEqual(addon.graph.is_visible(position), visible == position)

    def test_dragging_in_the_graph_stays_inside(self):
        self.place_handle("right", 0.5, 4.0)
        self.assertHandle(self.drag("right", (0.3, 7.0)), (0.3, 2.0))
        self.assertHandle(self.drag("right", (0.3, -7.0)), (0.3, -1.0))
        self.assertHandle(self.drag("right", (0.3, 1.4)), (0.3, 1.4))

    def test_the_angle_is_kept_at_the_edge_of_the_graph(self):
        for side, start, far, expected in (
            ("right", (0.2, 1.0), (1.0, 5.0), (0.4, 2.0)),
            ("right", (0.5, 4.0), (1.0, 8.0), (0.25, 2.0)),
            ("left", (0.8, 0.0), (0.0, -4.0), (0.6, -1.0)),
        ):
            with self.subTest(side=side, start=start):
                self.place_handle(side, *start)
                self.assertHandle(self.drag(side, far, alt=True), expected)

    def test_values_can_leave_the_graph_and_be_read(self):
        fcurve = self.animate(keys=((1, 0.0), (41, 10.0)))
        self.select(fcurve, 0, 1)
        bpy.ops.relative_ease.set_graph()
        self.settings.shown_height_right = 7.5
        self.settings.graph_y2 = -4.0
        self.assertAlmostEqual(fcurve.keyframe_points[0].handle_right.y, 75.0, places=3)
        self.assertAlmostEqual(fcurve.keyframe_points[1].handle_left.y, -40.0, places=3)
        self.assertRead((0.33, 7.5), (0.67, -4.0))

    def test_extending_from_the_simple_view_keeps_the_angle(self):
        fcurve = self.animate(keys=((1, 0.0), (41, 10.0)))
        self.select(fcurve, 0)
        self.set_graph((0.1, 0.9), (0.9, 0.1))
        with addon.edits.live_update_disabled():
            self.settings.influence_right = 100
        selection = addon.easing.selected_keyframes(bpy.context)
        addon.curve_widget.SimpleView.apply(bpy.context, selection, ("right",), keep_angle=True)
        self.assertHandle(fcurve.keyframe_points[0].handle_right, (41, 90))
        self.assertAlmostEqual(self.settings.graph_height_right, 9.0, places=3)

    def test_reading_reproduces_the_curve(self):
        fcurve = self.animate(keys=((1, 10.0), (41, 50.0)))
        for key in fcurve.keyframe_points:
            key.handle_left_type = key.handle_right_type = 'FREE'
        fcurve.keyframe_points[0].handle_right = (11, 30)
        fcurve.keyframe_points[1].handle_left = (21, 54)
        self.select(fcurve, 0, 1)
        bpy.ops.relative_ease.read_handles()

        widget = sys.modules[f"{PACKAGE}.graph"]
        right = widget.handle_position(self.settings, "right")
        left = widget.handle_position(self.settings, "left")
        for value, expected in zip((*right, *left), (0.25, 0.5, 0.5, 1.1)):
            self.assertAlmostEqual(value, expected, places=4)

    def test_reading_between_equal_values(self):
        fcurve = self.animate(keys=((1, 5.0), (41, 5.0)))
        self.select(fcurve, 0, 1)
        self.assertEqual(bpy.ops.relative_ease.read_handles(), {'FINISHED'})
        self.assertEqual(self.settings.graph_height_right, 0.0)
        self.assertEqual(self.settings.graph_height_left, 0.0)

    def set_graph(self, right, left):
        graph = sys.modules[f"{PACKAGE}.graph"]
        self.place_handle("right", *right)
        self.place_handle("left", *left)
        return bpy.ops.relative_ease.set_graph()

    def assertHandle(self, handle, expected):
        for value, other in zip(handle, expected):
            self.assertAlmostEqual(value, other, places=2)

    def assertRead(self, right, left):
        """Check the positions of the handles in the graph after reading the easing."""
        self.reset_graph()
        self.assertEqual(bpy.ops.relative_ease.read_handles(), {'FINISHED'})
        self.assertHandle(addon.graph.handle_position(self.settings, "right"), right)
        self.assertHandle(addon.graph.handle_position(self.settings, "left"), left)

    def test_applying_between_keyframes(self):
        fcurve = self.animate(keys=((1, 0.0), (21, 10.0), (61, -10.0)))
        self.select(fcurve, 0, 1, 2)
        self.assertEqual(self.set_graph((0.25, 0.5), (0.5, 1.2)), {'FINISHED'})
        points = fcurve.keyframe_points
        self.assertHandle(points[0].handle_left, (-9, 2))
        self.assertHandle(points[0].handle_right, (6, 5))
        self.assertHandle(points[1].handle_left, (11, 12))
        self.assertHandle(points[1].handle_right, (31, 0))
        self.assertHandle(points[2].handle_left, (41, -14))
        self.assertHandle(points[2].handle_right, (71, -20))

    def test_both_sides_of_every_keyframe_are_edited(self):
        keys = ((1, 0.0), (21, 10.0), (61, 30.0), (81, 40.0))
        fcurve = self.animate(keys=keys)
        self.select(fcurve, 1, 2)
        before = self.snapshot(fcurve)
        self.set_graph((0.25, 0.5), (0.5, 0.9))
        points = fcurve.keyframe_points
        self.assertHandle(points[1].handle_left, (11, 9))
        self.assertHandle(points[1].handle_right, (31, 20))
        self.assertHandle(points[2].handle_left, (41, 28))
        self.assertHandle(points[2].handle_right, (66, 35))
        after = self.snapshot(fcurve)
        self.assertEqual((after[0], after[3]), (before[0], before[3]))

        # The values do the same as the whole curve.
        self.settings.graph_influence_right = 50
        self.assertHandle(fcurve.keyframe_points[1].handle_right, (41, 20))
        self.assertHandle(fcurve.keyframe_points[2].handle_right, (71, 35))

    def test_applying_to_a_single_keyframe(self):
        fcurve = self.animate(keys=((1, 0.0), (21, 10.0), (61, 30.0)))
        self.select(fcurve, 1)
        self.set_graph((0.25, 0.5), (0.5, 0.9))
        points = fcurve.keyframe_points
        self.assertHandle(points[1].handle_left, (11, 9))
        self.assertHandle(points[1].handle_right, (31, 20))

    def test_end_keyframes_continue_the_motion(self):
        fcurve = self.animate(keys=((1, 0.0), (21, 10.0), (61, 30.0)))
        for index, left, right in ((0, (-9, -9), (6, 5)), (2, (41, 12), (71, 40))):
            with self.subTest(index=index):
                self.select(fcurve, index)
                self.set_graph((0.25, 0.5), (0.5, 0.1))
                key = fcurve.keyframe_points[index]
                self.assertHandle(key.handle_left, left)
                self.assertHandle(key.handle_right, right)
                self.assertRead((0.25, 0.5), (0.5, 0.1))

    def test_end_keyframes_are_imagined_like_in_blender(self):
        # The vector handles of Blender point to the neighbors, at a third of the distance.
        fcurve = self.animate(keys=((1, 0.0), (21, 10.0), (61, 30.0)))
        for key in fcurve.keyframe_points:
            key.handle_left_type = key.handle_right_type = 'VECTOR'
        fcurve.update()
        for index in range(3):
            with self.subTest(index=index):
                self.select(fcurve, index)
                self.assertRead((1 / 3, 1 / 3), (2 / 3, 2 / 3))

    def test_the_only_keyframe_is_flat(self):
        # Its neighbors are imagined at 30 frames, with the same value.
        fcurve = self.animate(keys=((1, 5.0),))
        self.select(fcurve, 0)
        self.set_graph((0.5, 0.8), (0.8, 0.4))
        key = fcurve.keyframe_points[0]
        self.assertHandle(key.handle_left, (-5, 5))
        self.assertHandle(key.handle_right, (16, 5))
        self.assertRead((0.5, 0.0), (0.8, 1.0))

        bpy.ops.relative_ease.copy()
        target = self.animate(keys=((1, 0.0), (21, 10.0), (61, 30.0)), axis=1)
        self.select(fcurve)
        self.select(target, 1)
        bpy.ops.relative_ease.paste()
        self.assertHandle(target.keyframe_points[1].handle_left, (17, 10))
        self.assertHandle(target.keyframe_points[1].handle_right, (41, 10))

    def test_values_edit_end_and_lone_keyframes(self):
        for keys, index, height in ((((1, 0.0), (21, 10.0)), 1, 5.0), (((1, 5.0),), 0, 0.0)):
            with self.subTest(keys=keys):
                fcurve = self.animate(keys=keys)
                self.select(fcurve, index)
                self.settings.graph_influence_right = 60
                self.settings.graph_height_right = 0.5
                key = fcurve.keyframe_points[index]
                gap = 20 if len(keys) > 1 else 30
                self.assertHandle(key.handle_right, (key.co.x + 0.6 * gap, key.co.y + height))
                self.obj.animation_data_clear()

    def test_applied_curve_is_read_back(self):
        fcurve = self.animate()
        self.select(fcurve, 0, 1)
        self.set_graph((0.2, 0.8), (0.4, 1.3))
        before = self.snapshot(fcurve)
        names = ("influence_right", "height_right", "influence_left", "height_left")
        values = [getattr(self.settings, f"graph_{name}") for name in names]
        self.reset_graph()
        bpy.ops.relative_ease.read_handles()
        for name, value in zip(names, values):
            self.assertAlmostEqual(getattr(self.settings, f"graph_{name}"), value, places=3)
        self.assertEqual(self.snapshot(fcurve), before)

    def test_values_edit_their_handle(self):
        for interpolation in ('BEZIER', 'LINEAR', 'CONSTANT', 'EXPO'):
            for selected in ((0, 1), (0,), (1,)):
                with self.subTest(interpolation=interpolation, selected=selected):
                    self.reset_graph()
                    fcurve = self.animate(keys=((1, 0.0), (21, 10.0), (61, 30.0)))
                    for key in fcurve.keyframe_points:
                        key.handle_left_type = key.handle_right_type = 'FREE'
                        key.interpolation = interpolation
                    fcurve.update()
                    self.select(fcurve, *selected)
                    first = selected[0]
                    before = self.snapshot(fcurve)

                    self.settings.graph_influence_right = 50
                    self.settings.graph_height_right = 0.5
                    points = fcurve.keyframe_points
                    expected = (11, 5) if first == 0 else (41, 20)
                    self.assertHandle(points[first].handle_right, expected)
                    self.assertEqual(points[first].interpolation, 'BEZIER')
                    self.assertHandle(points[first].handle_left, before[first][4:6])
                    self.assertEqual(self.snapshot(fcurve)[2], before[2])

                    if 1 in selected:
                        self.settings.graph_influence_left = 50
                        self.settings.graph_height_left = -0.5
                        self.assertHandle(fcurve.keyframe_points[1].handle_left, (11, 15))
                        if interpolation != 'CONSTANT' or 0 in selected:
                            self.assertEqual(fcurve.keyframe_points[0].interpolation, 'BEZIER')
                            self.assertNotAlmostEqual(fcurve.evaluate(16), 0.0, places=2)
                        else:
                            self.assertEqual(
                                fcurve.keyframe_points[0].interpolation, 'CONSTANT'
                            )

    def test_reading_does_not_edit_other_keyframes(self):
        first, second = self.animate(axis=0), self.animate(axis=1)
        self.select(first, 0, 1)
        self.set_graph((0.2, 0.8), (0.4, 1.3))
        self.select(second, 0, 1)
        before = self.snapshot(second)
        bpy.ops.relative_ease.read_handles()
        self.assertEqual(self.snapshot(second), before)

    def test_influence_moves_the_handles_horizontally(self):
        fcurve = self.animate(keys=((1, 0.0), (41, 10.0)))
        self.select(fcurve, 0, 1)
        for x in (0.0, 0.3):
            with self.subTest(x=x):
                self.set_graph((x, 0.5), (1.0 - x, 0.7))
                self.settings.graph_influence_right = 50
                self.settings.graph_influence_left = 25
                self.assertAlmostEqual(self.settings.graph_height_right, 0.5, places=4)
                self.assertAlmostEqual(self.settings.graph_height_left, 0.3, places=4)
                self.assertHandle(fcurve.keyframe_points[0].handle_right, (21, 5))
                self.assertHandle(fcurve.keyframe_points[1].handle_left, (31, 7))

    def test_moving_other_handles_horizontally(self):
        # Without a change of value, there is no relative height.
        still = self.animate(keys=((1, 5.0), (41, 5.0)))
        self.select(still, 0)
        still.keyframe_points[0].handle_right_type = 'FREE'
        still.keyframe_points[0].handle_right = (11, 8.0)
        self.settings.graph_influence_right = 50
        self.assertHandle(still.keyframe_points[0].handle_right, (21, 8))

        # Handles longer than the segment work as if they were shorter.
        fcurve = self.animate(keys=((1, 0.0), (41, 10.0)))
        self.select(fcurve, 0)
        fcurve.keyframe_points[0].handle_right_type = 'FREE'
        fcurve.keyframe_points[0].handle_right = (81, 12.0)
        self.settings.graph_influence_right = 60
        self.assertHandle(fcurve.keyframe_points[0].handle_right, (25, 6))

        # Flat handles are still aligned.
        self.select(fcurve, 0)
        bpy.ops.relative_ease.set_handles(shape='FLAT')
        self.settings.graph_influence_right = 40
        self.assertEqual(fcurve.keyframe_points[0].handle_right_type, 'ALIGNED')

    def test_graph_without_a_selection(self):
        self.settings.graph_height_right = 0.6
        self.settings.graph_x1 = 0.7
        self.settings.graph_influence_right = 20
        self.assertAlmostEqual(self.settings.graph_height_right, 0.6, places=4)

    def test_simple_view_flattens_the_graph(self):
        fcurve = self.animate(keys=((1, 0.0), (21, 10.0), (61, 30.0)))
        self.select(fcurve, 1)
        self.set_graph((0.3, 0.6), (0.5, 0.7))
        self.settings.influence_left = 40
        self.assertEqual(self.settings.graph_height_left, 0.0)
        self.assertNotEqual(self.settings.graph_height_right, 0.0)
        bpy.ops.relative_ease.set_influence()
        self.assertEqual(self.settings.graph_height_right, 0.0)

    def test_influences_mirror_the_sliders(self):
        fcurve = self.animate()
        self.select(fcurve, 1)
        self.settings.influence_left = 70
        self.assertAlmostEqual(self.settings.graph_influence_left, 70, places=4)

        self.settings.graph_influence_left = 20
        self.assertAlmostEqual(self.settings.influence_left, 20, places=4)
        self.assertInfluence(fcurve, 1, 20, addon.easing.read_ease(fcurve.keyframe_points, 1).right)
        before = self.snapshot(fcurve)
        self.reset_graph()
        self.assertEqual(self.snapshot(fcurve), before)

    def test_applying_a_single_handle(self):
        fcurve = self.animate(keys=((1, 0.0), (21, 10.0), (61, 30.0)))
        self.select(fcurve, 0, 1)
        self.reset_graph()
        self.settings.graph_influence_right = 80
        for key in fcurve.keyframe_points:
            key.handle_left_type = key.handle_right_type = 'FREE'
        fcurve.update()
        before = self.snapshot(fcurve)
        selection = addon.easing.selected_keyframes(bpy.context)

        addon.curve_widget.SimpleView.apply(bpy.context, selection, ("right",))
        points = fcurve.keyframe_points
        self.assertAlmostEqual(points[0].handle_right.x, 17, places=3)
        self.assertAlmostEqual(points[1].handle_right.x, 53, places=3)
        self.assertAlmostEqual(points[1].handle_left.x, before[1][4], places=3)

    def test_applying_a_single_handle_of_the_graph(self):
        for side in ("right", "left"):
            with self.subTest(side=side):
                fcurve = self.animate(keys=((1, 0.0), (21, 10.0), (61, 30.0)))
                self.select(fcurve, 0, 1)
                for key in fcurve.keyframe_points:
                    key.handle_left_type = key.handle_right_type = 'FREE'
                fcurve.update()
                before = self.snapshot(fcurve)
                graph = addon.curve_widget.GraphView
                self.place_handle("right", 0.25, 0.5)
                self.place_handle("left", 0.5, 1.2)

                selection = addon.easing.selected_keyframes(bpy.context)
                graph.apply(bpy.context, selection, (side,))
                points = fcurve.keyframe_points
                after = self.snapshot(fcurve)
                if side == "right":
                    self.assertHandle(points[0].handle_right, (6, 5))
                    self.assertHandle(points[1].handle_right, (31, 20))
                    unchanged = slice(4, 6)
                else:
                    self.assertHandle(points[0].handle_left, (-9, 2))
                    self.assertHandle(points[1].handle_left, (11, 12))
                    unchanged = slice(6, 8)
                for index in (0, 1):
                    self.assertEqual(after[index][unchanged], before[index][unchanged])
                self.assertEqual(after[2], before[2])

    def assertTypes(self, fcurve, index, handle_type):
        key = fcurve.keyframe_points[index]
        self.assertEqual((key.handle_left_type, key.handle_right_type), (handle_type,) * 2)

    def test_handles_that_look_aligned_are_aligned(self):
        for scale in (1.0, 1e-4, 1e6):
            # The second segment has the same slope as the first one, unlike the third one.
            keys = ((1, 0.0), (21, 10.0), (61, 30.0), (71, 0.0))
            for index, right, left, handle_type in (
                (1, (0.8, 0.0), (0.3, 1.0), 'ALIGNED'),
                (1, (0.4, 0.4), (0.8, 0.8), 'ALIGNED'),
                (1, (0.4, 0.4), (0.8, 0.7), 'FREE'),
                (1, (0.4, 0.0), (0.8, 0.8), 'FREE'),
                (2, (0.4, 0.4), (0.8, 0.8), 'FREE'),
                (2, (0.4, 0.0), (0.8, 1.0), 'ALIGNED'),
                (3, (0.4, 0.2), (0.6, 0.8), 'ALIGNED'),
            ):
                with self.subTest(scale=scale, index=index, right=right, left=left):
                    fcurve = self.animate(keys=[(frame, value * scale) for frame, value in keys])
                    self.select(fcurve, index)
                    self.set_graph(right, left)
                    self.assertTypes(fcurve, index, handle_type)
                    # Blender does not move them.
                    fcurve.update()
                    self.assertRead(right, left)
                    self.obj.animation_data_clear()

    def test_dragging_one_side_keeps_flat_handles_aligned(self):
        fcurve = self.animate(keys=((1, 0.0), (21, 10.0), (61, 30.0)))
        self.select(fcurve, 1)
        bpy.ops.relative_ease.set_handles(shape='FLAT')
        graph = addon.curve_widget.GraphView
        selection = addon.easing.selected_keyframes(bpy.context)
        # The type only depends on where the handle is now.
        for position, handle_type in (
            ((0.5, 0.0), 'ALIGNED'),
            ((0.5, 0.3), 'FREE'),
            ((0.9, 0.0), 'ALIGNED'),
        ):
            with self.subTest(position=position):
                left = fcurve.keyframe_points[1].handle_left.copy()
                self.place_handle("right", *position)
                graph.apply(bpy.context, selection, ("right",))
                self.assertTypes(fcurve, 1, handle_type)
                self.assertHandle(fcurve.keyframe_points[1].handle_left, left)

    def test_cancelling_restores_the_keyframes(self):
        fcurve = self.animate()
        fcurve.keyframe_points[0].interpolation = 'LINEAR'
        fcurve.keyframe_points[1].handle_left_type = 'VECTOR'
        fcurve.update()
        self.select(fcurve, 1, 2)
        before = self.snapshot(fcurve)
        state = addon.easing.store_keyframes(addon.easing.selected_keyframes(bpy.context))
        self.settings.influence_left = 90
        self.settings.influence_right = 0
        self.assertNotEqual(self.snapshot(fcurve), before)
        addon.easing.restore_keyframes(state)
        self.assertEqual(self.snapshot(fcurve), before)

    def test_vertical_handles(self):
        graph = sys.modules[f"{PACKAGE}.graph"]
        fcurve = self.animate(keys=((1, 0.0), (41, 10.0)))
        self.select(fcurve, 0, 1)
        self.set_graph((0.0, 0.5), (1.0, 0.7))
        points = fcurve.keyframe_points
        self.assertHandle(points[0].handle_right, (1, 5))
        self.assertHandle(points[1].handle_left, (41, 7))
        self.reset_graph()
        bpy.ops.relative_ease.read_handles()
        self.assertEqual(self.settings.influence_right, 0.0)
        self.assertEqual(self.settings.influence_left, 0.0)
        self.assertHandle(graph.handle_position(self.settings, "right"), (0.0, 0.5))
        self.assertHandle(graph.handle_position(self.settings, "left"), (1.0, 0.7))

    def test_height_is_exact_without_influence(self):
        fcurve = self.animate(keys=((1, 0.0), (41, 40.0)))
        self.select(fcurve, 0, 1)
        self.settings.graph_x1 = 0
        for height in (-1.0, -0.37, 0.12, 0.5, 1.0, 2.0):
            with self.subTest(height=height):
                self.settings.graph_height_right = height
                self.assertHandle(fcurve.keyframe_points[0].handle_right, (1, 40 * height))
                self.reset_graph()
                bpy.ops.relative_ease.read_handles()
                self.assertAlmostEqual(self.settings.graph_height_right, height, places=4)
                self.assertEqual(self.settings.graph_influence_right, 0.0)

    def test_snapping(self):
        snap = sys.modules[f"{PACKAGE}.graph"].snap_to_keyframes
        self.assertEqual(snap((0.4, 0.02), 0.03), (0.4, 0.0))
        self.assertEqual(snap((0.4, 0.98), 0.03), (0.4, 1.0))
        self.assertEqual(snap((0.26, 0.51), 0.03), (0.26, 0.51))

    def test_snapped_handles_are_recognized(self):
        graph = sys.modules[f"{PACKAGE}.graph"]
        settings = bpy.context.scene.relative_ease
        for side in ("right", "left"):
            for x in (0.0, 0.3, 0.9, 1.0):
                for height in (0.0, 1.0):
                    with self.subTest(side=side, x=x, height=height):
                        self.place_handle(side, x, height)
                        position = graph.handle_position(settings, side)
                        self.assertTrue(graph.is_on_keyframe(position))
                self.place_handle(side, x, 1.05)
                self.assertFalse(graph.is_on_keyframe(graph.handle_position(settings, side)))

    def slope(self, side):
        length, height = addon.graph.handle_offset(self.settings, side)
        return height / length

    def test_projection_keeps_the_angle(self):
        graph = sys.modules[f"{PACKAGE}.graph"]
        for side, start in (("right", (0.3, 0.6)), ("left", (0.6, 1.1))):
            self.place_handle(side, *start)
            slope = self.slope(side)
            for position in ((0.5, 0.2), (0.1, 0.9), (-2.0, 3.0), (3.0, 3.0)):
                with self.subTest(side=side, position=position):
                    projected = graph.project_on_handle(position, side, start)
                    self.place_handle(side, *projected)
                    self.assertAlmostEqual(self.slope(side), slope, places=3)


class Channel(NamedTuple):
    """A property to animate, with the values of three keyframes."""

    path: str
    index: int
    values: tuple


class YAxisTests(AddonTestCase):
    """The same easing must give the same curve on channels of any unit and range.

    F-curves are compared by their progress from the value of one keyframe to the
    value of the next one, which does not depend on the unit.
    """

    frames = (1, 21, 61)

    # Channels whose second segment is twice as tall as the first one.
    channels = {
        "meters": Channel("location", 0, (0.0, 5.0, 15.0)),
        "meters, going down": Channel("location", 0, (3.0, -2.0, -12.0)),
        "far from the origin": Channel("location", 0, (5000.0, 5010.0, 5030.0)),
        "microscopic": Channel("location", 0, (0.0, 1e-6, 3e-6)),
        "astronomic": Channel("location", 0, (0.0, 1e8, 3e8)),
        "scale factor": Channel("scale", 1, (1.0, 1.1, 1.3)),
        "rotation in radians": Channel("rotation_euler", 2, (0.0, math.pi / 6, math.pi / 2)),
        "many turns": Channel("rotation_euler", 2, (0.0, 20 * math.pi, 60 * math.pi)),
        "quaternion": Channel("rotation_quaternion", 0, (1.0, 0.9, 0.7)),
        "color from 0 to 1": Channel("color", 3, (0.0, 0.25, 0.75)),
        "custom float": Channel('["factor"]', -1, (0.0, 0.2, 0.6)),
        "custom integer": Channel('["count"]', -1, (0, 10, 30)),
    }

    # Positions of both handles in the segment.
    shapes = {
        "flat": ((0.33, 0.0), (0.67, 1.0)),
        "linear": ((0.25, 0.25), (0.75, 0.75)),
        "overshoot": ((0.3, 0.6), (0.4, 1.5)),
        "anticipation": ((0.4, -0.5), (0.7, 1.0)),
        "both limits": ((0.5, -1.0), (0.5, 2.0)),
        "full influence": ((1.0, 0.0), (0.0, 1.0)),
        "no influence": ((0.0, 0.0), (1.0, 1.0)),
    }

    def setUp(self):
        super().setUp()
        self.obj["factor"] = 0.0
        self.obj["count"] = 0

    def animate_channel(self, name, values=None):
        """Animate a channel, removing the previous animation of the object."""
        self.obj.animation_data_clear()
        path, index, channel_values = self.channels[name]
        for frame, value in zip(self.frames, values or channel_values):
            if path.startswith("["):
                self.obj[path[2:-2]] = value
            else:
                getattr(self.obj, path)[index] = value
            self.obj.keyframe_insert(path, index=index, frame=frame)
        fcurve = self.fcurves(self.obj)[0]
        self.select(fcurve, 0, 1, 2)
        return fcurve

    def set_shape(self, shape):
        for side, position in zip(("right", "left"), shape):
            self.place_handle(side, *position)

    @staticmethod
    def progress(fcurve, first=0):
        """Return the handles of a segment, relative to its size."""
        start, end = fcurve.keyframe_points[first], fcurve.keyframe_points[first + 1]
        size = end.co - start.co
        return [
            (point[axis] - start.co[axis]) / size[axis]
            for point in (start.handle_right, end.handle_left)
            for axis in (0, 1)
        ]

    def tolerance(self, fcurve):
        """Return the error to expect from storing the values in single precision."""
        values = [key.co.y for key in fcurve.keyframe_points]
        return 1e-4 + 2.0**-22 * max(map(abs, values)) / abs(values[1] - values[0])

    def assertShape(self, fcurve, shape, first=0):
        expected = (*shape[0], *shape[1])
        for value, other in zip(self.progress(fcurve, first), expected):
            # A handle without influence keeps an imperceptible length.
            self.assertAlmostEqual(value, other, delta=self.tolerance(fcurve) + 1e-4)

    def test_set_and_read(self):
        for channel in self.channels:
            for name, shape in self.shapes.items():
                with self.subTest(channel=channel, shape=name):
                    fcurve = self.animate_channel(channel)
                    self.set_shape(shape)
                    bpy.ops.relative_ease.set_graph()
                    self.assertShape(fcurve, shape, 0)
                    self.assertShape(fcurve, shape, 1)

                    before = self.snapshot(fcurve)
                    self.reset_graph()
                    self.select(fcurve, 0, 1)
                    bpy.ops.relative_ease.read_handles()
                    # Steep handles magnify the errors of the angle.
                    delta = 10 * self.tolerance(fcurve)
                    for side, position in zip(("right", "left"), shape):
                        result = addon.graph.handle_position(self.settings, side)
                        self.assertAlmostEqual(result[0], position[0], delta=delta)
                        self.assertAlmostEqual(result[1], position[1], delta=delta)
                    self.select(fcurve, 0, 1, 2)
                    self.assertEqual(self.snapshot(fcurve), before)

    def test_copy_and_paste_between_units(self):
        for target in self.channels:
            for name, shape in self.shapes.items():
                with self.subTest(target=target, shape=name):
                    self.animate_channel("meters")
                    self.set_shape(shape)
                    bpy.ops.relative_ease.set_graph()
                    bpy.ops.relative_ease.copy()
                    fcurve = self.animate_channel(target)
                    self.assertEqual(bpy.ops.relative_ease.paste(), {'FINISHED'})
                    self.assertShape(fcurve, shape, 0)
                    self.assertShape(fcurve, shape, 1)

    def test_evaluated_motion_is_the_same(self):
        shape = self.shapes["overshoot"]
        reference = None
        for channel in ("meters", "meters, going down", "rotation in radians", "microscopic"):
            with self.subTest(channel=channel):
                fcurve = self.animate_channel(channel)
                self.set_shape(shape)
                bpy.ops.relative_ease.set_graph()
                start, end = (fcurve.keyframe_points[index].co.y for index in (0, 1))
                motion = [
                    (fcurve.evaluate(frame) - start) / (end - start) for frame in range(1, 22)
                ]
                reference = reference or motion
                self.assertGreater(max(motion), 1.01)
                for value, other in zip(motion, reference):
                    self.assertAlmostEqual(value, other, places=4)

    def test_display_options_do_not_matter(self):
        space = bpy.context.space_data
        units = bpy.context.scene.unit_settings
        for owner, name in (
            (space, "use_normalization"),
            (space, "use_auto_normalization"),
            (units, "system"),
            (units, "system_rotation"),
            (units, "scale_length"),
        ):
            if hasattr(owner, name):
                self.addCleanup(setattr, owner, name, getattr(owner, name))

        def edit(channel):
            self.animate_channel(channel)
            self.set_shape(self.shapes["overshoot"])
            bpy.ops.relative_ease.set_graph()
            bpy.ops.relative_ease.copy()
            fcurve = self.animate_channel(channel)
            bpy.ops.relative_ease.paste()
            bpy.ops.graph.view_all() if self.editor == 'GRAPH_EDITOR' else None
            self.select(fcurve, 0, 1)
            bpy.ops.relative_ease.read_handles()
            return self.snapshot(fcurve), self.settings.graph_height_left

        for channel in ("meters", "rotation in radians"):
            expected = edit(channel)
            for normalize, system, rotation, scale in (
                (True, 'METRIC', 'DEGREES', 1.0),
                (True, 'IMPERIAL', 'RADIANS', 0.01),
                (False, 'NONE', 'RADIANS', 1000.0),
            ):
                with self.subTest(channel=channel, normalize=normalize, system=system):
                    if hasattr(space, "use_normalization"):
                        space.use_normalization = normalize
                        space.use_auto_normalization = normalize
                    units.system, units.system_rotation = system, rotation
                    units.scale_length = scale
                    self.assertEqual(edit(channel), expected)

    def test_equal_values_are_flat(self):
        # The last pair only differs in the rounding of the last digit.
        for value, other in ((5.0, 5.0), (0.0, 0.0), (5.0, 5.0000005)):
            with self.subTest(value=value, other=other):
                fcurve = self.animate_channel("meters", (value, other, value))
                self.set_shape(self.shapes["overshoot"])
                bpy.ops.relative_ease.set_graph()
                for key in fcurve.keyframe_points:
                    self.assertAlmostEqual(key.handle_left.y, value, places=5)
                    self.assertAlmostEqual(key.handle_right.y, value, places=5)

                fcurve.keyframe_points[0].handle_right.y = value + 3.0
                self.select(fcurve, 0, 1)
                bpy.ops.relative_ease.read_handles()
                self.assertEqual(self.settings.graph_height_right, 0.0)

    def test_pasting_onto_equal_values_is_flat(self):
        self.animate_channel("meters")
        self.set_shape(self.shapes["overshoot"])
        bpy.ops.relative_ease.set_graph()
        bpy.ops.relative_ease.copy()
        fcurve = self.animate_channel("scale factor", (2.0, 2.0, 2.0))
        bpy.ops.relative_ease.paste()
        for frame in range(1, 62, 5):
            self.assertEqual(fcurve.evaluate(frame), 2.0)

    def test_unknown_heights_keep_the_slope(self):
        # There is a bump between two equal values, which cannot be scaled.
        fcurve = self.animate_channel("meters", (1.0, 1.0, 1.0))
        for key in fcurve.keyframe_points:
            key.handle_left_type = key.handle_right_type = 'FREE'
        fcurve.keyframe_points[1].handle_right = (31, 4.0)
        ease = addon.easing.read_ease(fcurve.keyframe_points, 1)
        self.assertEqual((ease.height_left, ease.height_right), (0.0, None))
        self.select(fcurve, 1)
        bpy.ops.relative_ease.copy()

        fcurve = self.animate_channel("meters")
        self.select(fcurve, 1)
        key = fcurve.keyframe_points[1]
        key.handle_left_type = key.handle_right_type = 'FREE'
        key.handle_right = (41, 9.0)
        bpy.ops.relative_ease.paste()
        key = fcurve.keyframe_points[1]
        self.assertAlmostEqual(key.handle_right.x, 31, places=3)
        self.assertAlmostEqual(key.handle_right.y, 7.0, places=3)
        self.assertAlmostEqual(key.handle_left.y, 5.0, places=5)

    def test_outer_handles_are_copied(self):
        # The motion is imagined to continue before the first keyframe, from (-19, -5).
        fcurve = self.animate_channel("meters")
        key = fcurve.keyframe_points[0]
        key.handle_left_type = key.handle_right_type = 'FREE'
        key.handle_left, key.handle_right = (-4, -4.0), (11, 1.0)
        self.select(fcurve, 0)
        bpy.ops.relative_ease.copy()
        for index, left, right in (
            (0, (-4, -4.0), (11, 1.0)),
            (1, (16, 1.0), (41, 7.0)),
            (2, (51, 7.0), (81, 17.0)),
        ):
            with self.subTest(index=index):
                fcurve = self.animate_channel("meters")
                self.select(fcurve, index)
                bpy.ops.relative_ease.paste()
                key = fcurve.keyframe_points[index]
                for handle, expected in ((key.handle_left, left), (key.handle_right, right)):
                    self.assertAlmostEqual(handle.x, expected[0], places=3)
                    self.assertAlmostEqual(handle.y, expected[1], places=3)

    def test_smooth_outer_handles_follow_the_inner_ones(self):
        # The outer segment is imagined, so it does not limit the slope of the real one.
        self.animate_channel("meters")
        self.set_shape(((0.4, 0.4), (0.6, 0.6)))
        bpy.ops.relative_ease.set_graph()
        source = self.fcurves(self.obj)[0]
        self.assertEqual(source.keyframe_points[0].handle_left_type, 'ALIGNED')
        self.select(source, 0)
        bpy.ops.relative_ease.copy()
        fcurve = self.animate_channel("meters", (0.0, 1.0, 101.0))
        self.select(fcurve, 1)
        bpy.ops.relative_ease.paste()
        key = fcurve.keyframe_points[1]
        self.assertAlmostEqual(key.handle_right.y, 41.0, places=2)
        self.assertAlmostEqual(key.handle_left.y, 1.0 - 40.0 / 16.0 * 8.0, places=2)

    def test_smooth_keyframes_stay_smooth(self):
        def slopes(key):
            return [
                (handle.y - key.co.y) / (handle.x - key.co.x)
                for handle in (key.handle_left, key.handle_right)
            ]

        source = self.animate_channel("meters")
        for key in source.keyframe_points:
            key.handle_left_type = key.handle_right_type = 'AUTO'
        source.update()
        source_slope = slopes(source.keyframe_points[1])[0]
        self.assertGreater(source_slope, 0.1)
        bpy.ops.relative_ease.copy()

        # The same proportions give the same curve, at another scale.
        fcurve = self.animate_channel("meters", (0.0, 50.0, 150.0))
        bpy.ops.relative_ease.paste()
        for slope in slopes(fcurve.keyframe_points[1]):
            self.assertAlmostEqual(slope, 10.0 * source_slope, places=2)

        # Other proportions do not make a corner, nor overshoot.
        fcurve = self.animate_channel("meters", (0.0, 1.0, 100.0))
        bpy.ops.relative_ease.paste()
        left, right = slopes(fcurve.keyframe_points[1])
        self.assertAlmostEqual(left, right, places=3)
        self.assertGreater(left, 0.0)
        self.assertGreaterEqual(fcurve.keyframe_points[1].handle_left.y, 0.0)

        # The motion turns back.
        fcurve = self.animate_channel("meters", (0.0, 10.0, 3.0))
        bpy.ops.relative_ease.paste()
        for slope in slopes(fcurve.keyframe_points[1]):
            self.assertAlmostEqual(slope, 0.0, places=5)

    def test_tall_handles_are_read_and_copied(self):
        shape = ((0.25, -3.0), (0.6, 4.0))
        source = self.animate_channel("meters")
        for key in source.keyframe_points:
            key.handle_left_type = key.handle_right_type = 'FREE'
        source.keyframe_points[0].handle_right = (6, -15.0)
        source.keyframe_points[1].handle_left = (13, 20.0)
        self.select(source, 0, 1)
        handles = addon.easing.read_handles(addon.easing.selected_keyframes(bpy.context))
        self.assertAlmostEqual(handles.height_right, -3.0, places=4)
        self.assertAlmostEqual(handles.height_left, -3.0, places=4)
        bpy.ops.relative_ease.copy()

        fcurve = self.animate_channel("rotation in radians")
        self.select(fcurve, 0, 1)
        bpy.ops.relative_ease.paste()
        self.assertShape(fcurve, shape)


class DopeSheetYAxisTests(YAxisTests):
    """Repeats the tests in the Dope Sheet."""

    editor = 'DOPESHEET_EDITOR'


class CssTests(AddonTestCase):
    names = ("graph_x1", "graph_y1", "graph_x2", "graph_y2")

    def values(self):
        return [getattr(self.settings, name) for name in self.names]

    def assertValues(self, expected, places=4):
        for value, other in zip(self.values(), expected):
            self.assertAlmostEqual(value, other, places=places)

    def test_default(self):
        self.assertValues((0.33, 0.0, 0.67, 1.0))

    def test_well_known_curves(self):
        for name, curve in {
            "ease": (0.25, 0.1, 0.25, 1.0),
            "ease-in": (0.42, 0.0, 1.0, 1.0),
            "ease-out": (0.0, 0.0, 0.58, 1.0),
            "ease-in-out": (0.42, 0.0, 0.58, 1.0),
            "back": (0.68, -0.6, 0.32, 1.6),
        }.items():
            with self.subTest(curve=name):
                for key, value in zip(self.names, curve):
                    setattr(self.settings, key, value)
                self.assertValues(curve)

                fcurve = self.animate(keys=((0, 0.0), (100, 10.0)))
                self.select(fcurve, 0, 1)
                bpy.ops.relative_ease.set_graph()
                first, second = fcurve.keyframe_points
                handles = (*first.handle_right, *second.handle_left)
                for value, other, size in zip(handles, curve, (100, 10, 100, 10)):
                    self.assertAlmostEqual(value, other * size, delta=0.02)

                self.reset_graph()
                bpy.ops.relative_ease.read_handles()
                self.assertValues(curve, places=3)

    def test_each_value_is_independent(self):
        for name in self.names:
            for value in (0.0, 0.5, 1.0):
                with self.subTest(name=name, value=value):
                    expected = dict(zip(self.names, (0.3, 0.4, 0.6, 1.4)))
                    for key, initial in expected.items():
                        setattr(self.settings, key, initial)
                    setattr(self.settings, name, value)
                    expected[name] = value
                    self.assertValues(expected.values(), places=3)

    def test_height_survives_a_handle_without_length(self):
        self.settings.graph_y1 = 0.5
        self.settings.graph_x1 = 0.0
        self.assertEqual(self.settings.graph_x1, 0.0)
        self.settings.graph_x1 = 0.4
        self.assertAlmostEqual(self.settings.graph_y1, 0.5, places=3)

    def test_values_edit_the_keyframes(self):
        fcurve = self.animate(keys=((0, 0.0), (100, 10.0)))
        self.select(fcurve, 0, 1)
        for name, value in zip(self.names, (0.2, 0.7, 0.4, 1.5)):
            setattr(self.settings, name, value)
        first, second = fcurve.keyframe_points
        for value, expected in zip(
            (*first.handle_right, *second.handle_left), (20, 7, 40, 15)
        ):
            self.assertAlmostEqual(value, expected, places=2)


class PreferencesTests(AddonTestCase):
    def test_default_without_preferences(self):
        self.assertTrue(addon.preferences.show_percentages(bpy.context))
        self.assertFalse(addon.preferences.keep_ease(bpy.context))

    def test_choice_is_used(self):
        entry = bpy.context.preferences.addons.new()
        entry.module = PACKAGE
        self.addCleanup(bpy.context.preferences.addons.remove, entry)
        for name in ("show_percentages", "keep_ease"):
            with self.subTest(name=name):
                is_enabled = getattr(addon.preferences, name)
                self.assertTrue(is_enabled(bpy.context))
                setattr(entry.preferences, name, False)
                self.assertFalse(is_enabled(bpy.context))
        self.assertTrue(addon.preferences.show_names(bpy.context))
        entry.preferences.show_names = False
        self.assertFalse(addon.preferences.show_names(bpy.context))
        entry.preferences.show_names = True
        for size in addon.thumbnails.SIZES:
            entry.preferences.thumbnail_size = size
            self.assertEqual(addon.preferences.thumbnail_size(bpy.context), size)
            self.assertEqual(addon.preferences.show_names(bpy.context), size == 'LARGE')

    def test_every_interpolation_can_be_hidden(self):
        entry = bpy.context.preferences.addons.new()
        entry.module = PACKAGE
        self.addCleanup(bpy.context.preferences.addons.remove, entry)
        for identifier, name, _description in addon.operators.INTERPOLATIONS:
            with self.subTest(name=name):
                option = addon.preferences.interpolation_option(identifier)
                properties = type(entry.preferences).bl_rna.properties
                self.assertEqual(properties[option].name, name)
                is_default = identifier in ('EXPO_A', 'EXPO_B')
                is_shown = addon.preferences.shows_interpolation(bpy.context, identifier)
                self.assertEqual(is_shown, is_default)
                setattr(entry.preferences, option, True)
                self.assertTrue(addon.preferences.shows_interpolation(bpy.context, identifier))
                bpy.ops.relative_ease.hide_interpolation(type=identifier)
                self.assertFalse(addon.preferences.shows_interpolation(bpy.context, identifier))
        shown = [cell.name for cell in addon.thumbnails._cells(bpy.context)]
        self.assertEqual(shown, [preset.name for preset in addon.presets.shown()])
        result = bpy.ops.relative_ease.hide_interpolation(type="other")
        self.assertEqual(result, {'CANCELLED'})


class MirrorTests(AddonTestCase):
    def test_graph(self):
        view = addon.curve_widget.GraphView
        for side, opposite in (("right", "left"), ("left", "right")):
            with self.subTest(side=side):
                self.reset_graph()
                position = (0.2, 0.6) if side == "right" else (0.8, 0.4)
                self.place_handle(side, *position)
                view.mirror_handle(types.SimpleNamespace(settings=self.settings), side)
                result = addon.graph.handle_position(self.settings, opposite)
                self.assertAlmostEqual(result[0], 1.0 - position[0], places=4)
                self.assertAlmostEqual(result[1], 1.0 - position[1], places=4)

    def test_simple_view_edits_both_handles(self):
        fcurve = self.animate()
        self.select(fcurve, 1)
        self.settings.influence_left = 65
        view = types.SimpleNamespace(settings=self.settings)
        addon.curve_widget.SimpleView.mirror_handle(view, "left")
        self.assertInfluence(fcurve, 1, 65, 65)

    def test_reading_is_paused_while_dragging(self):
        read_mode = addon.read_mode
        self.addCleanup(setattr, read_mode, "_is_active", False)
        read_mode._is_active = True
        self.assertTrue(read_mode.is_active())
        read_mode.set_paused(True)
        self.assertFalse(read_mode.is_active())
        read_mode.set_paused(False)
        self.assertTrue(read_mode.is_active())


class ValueTests(AddonTestCase):
    """Changing a value of the panel, with keys held or not."""

    def setUp(self):
        super().setUp()
        self.addCleanup(setattr, addon.modifiers, "read", addon.modifiers.read)
        self.hold()

    def hold(self, **keys):
        addon.modifiers.read = lambda: addon.modifiers.Modifiers(**keys)

    def animate_different(self):
        """Animate three segments, whose handles have different influences and angles."""
        fcurve = self.animate(keys=((1, 0.0), (21, 10.0), (41, 40.0), (61, 0.0)))
        self.select(fcurve, *range(4))
        points = fcurve.keyframe_points
        for key in points:
            key.handle_left_type = key.handle_right_type = 'FREE'
        for index, offset in enumerate(((0.2, 0.1), (0.5, 0.8), (0.4, -0.2))):
            addon.easing.write_handle(points, index, "right", offset)
            addon.easing.write_handle(points, index + 1, "left", (0.3, 0.1 * index))
        fcurve.update()
        return fcurve

    @staticmethod
    def offsets(fcurve, side):
        points = fcurve.keyframe_points
        indices = range(3) if side == "right" else range(1, 4)
        return [addon.easing.handle_offset(points, index, side) for index in indices]

    def assertOffsets(self, offsets, expected):
        self.assertEqual(len(offsets), len(expected))
        for offset, other in zip(offsets, expected):
            self.assertAlmostEqual(offset[0], other[0], places=4)
            self.assertAlmostEqual(offset[1], other[1], places=4)

    def test_influence_keeps_the_height_or_the_slope_of_each_keyframe(self):
        fcurve = self.animate_different()
        left = self.offsets(fcurve, "left")
        height = [(0.6, 0.1), (0.6, 0.8), (0.6, -0.2)]
        slope = [(0.6, 0.3), (0.6, 0.96), (0.6, -0.3)]
        for name, value in (("graph_influence_right", 60), ("graph_x1", 0.6)):
            for keep_angle, expected in ((False, height), (True, slope), (False, height)):
                with self.subTest(name=name, keep_angle=keep_angle):
                    self.hold(keep_angle=keep_angle)
                    setattr(self.settings, name, value)
                    self.assertOffsets(self.offsets(fcurve, "right"), expected)
                    self.assertOffsets(self.offsets(fcurve, "left"), left)
                    # The graph shows the first segment.
                    shown = addon.graph.handle_offset(self.settings, "right")
                    self.assertOffsets([shown], expected[:1])
                    self.assertAlmostEqual(self.settings.graph_influence_left, 30, places=3)
                    self.assertAlmostEqual(self.settings.graph_height_left, 0.0, places=4)
            self.hold(is_cancelled=True)
            setattr(self.settings, name, value)
            self.hold()

    def test_factors_are_the_influences_of_the_simple_view(self):
        fcurve = self.animate_different()
        self.settings.factor_right = 0.6
        self.assertOffsets(self.offsets(fcurve, "right"), [(0.6, 0.0)] * 3)
        self.assertAlmostEqual(self.settings.influence_right, 60, places=4)
        self.settings.influence_left = 25
        self.assertAlmostEqual(self.settings.factor_left, 0.25, places=4)
        self.hold(mirror=True)
        self.settings.factor_right = 0.7
        self.assertAlmostEqual(self.settings.factor_left, 0.7, places=4)
        self.assertOffsets(self.offsets(fcurve, "left"), [(0.7, 0.0)] * 3)

    def test_the_panel_shows_rounded_values(self):
        fcurve = self.animate_different()
        for name, value, shown, expected in (
            ("influence_right", 0.178, "factor_right", 0.0),
            ("influence_right", 0.7, "percentage_right", 1),
            ("influence_left", 33.3333, "graph_percentage_left", 33),
            ("influence_left", 33.3333, "graph_x2", 0.67),
            ("graph_height_right", -0.004, "shown_height_right", 0.0),
            ("graph_height_left", 0.3456, "shown_height_left", 0.35),
        ):
            with self.subTest(name=name, shown=shown):
                setattr(self.settings, name, value)
                self.assertAlmostEqual(getattr(self.settings, shown), expected, places=5)
                self.assertAlmostEqual(getattr(self.settings, name), value, places=4)
        self.settings.graph_percentage_right = 45
        for x, _y in self.offsets(fcurve, "right"):
            self.assertAlmostEqual(x, 0.45, places=4)

    def test_every_value_of_the_panel_exists(self):
        for show_graph in (True, False):
            for show_percentages in (True, False):
                for name in addon.panels.value_names(show_graph, show_percentages):
                    self.assertIn(name, self.settings.bl_rna.properties)

    def test_a_handle_without_influence_remembers_its_angle(self):
        fcurve = self.animate_different()
        self.hold(keep_angle=True)
        slope = [y / x for x, y in self.offsets(fcurve, "right")]
        self.settings.factor_right = 0.001
        self.settings.factor_right = 0.5
        for (x, y), expected in zip(self.offsets(fcurve, "right"), slope):
            self.assertAlmostEqual(x, 0.5, places=4)
            self.assertAlmostEqual(y / x, expected, places=2)

    def test_height_keeps_the_influence_of_each_keyframe(self):
        fcurve = self.animate_different()
        self.settings.graph_height_right = 0.45
        expected = [(0.2, 0.45), (0.5, 0.45), (0.4, 0.45)]
        self.assertOffsets(self.offsets(fcurve, "right"), expected)
        self.assertAlmostEqual(self.settings.graph_influence_right, 20, places=3)

    def test_css_values_are_independent(self):
        fcurve = self.animate_different()
        self.settings.graph_x1 = 0.6
        self.assertOffsets(self.offsets(fcurve, "right"), [(0.6, 0.1), (0.6, 0.8), (0.6, -0.2)])
        self.assertAlmostEqual(self.settings.graph_y1, 0.1, places=4)
        self.settings.graph_y2 = 1.5
        self.assertOffsets(self.offsets(fcurve, "left"), [(0.3, -0.5)] * 3)
        self.assertAlmostEqual(self.settings.graph_x2, 0.7, places=4)

    def test_still_channels_are_not_shown_in_the_graph(self):
        still = self.animate(keys=((1, 3.0), (21, 3.0)), axis=0)
        moving = self.animate(keys=((1, 0.0), (21, 10.0)), axis=1)
        for fcurve in (still, moving):
            self.select(fcurve, 0, 1)
        moving.keyframe_points[0].handle_right_type = 'FREE'
        addon.easing.write_handle(moving.keyframe_points, 0, "right", (0.5, 0.5))
        self.hold(keep_angle=True)
        self.settings.graph_influence_right = 80
        self.assertAlmostEqual(self.settings.graph_height_right, 0.8, places=4)
        self.assertAlmostEqual(still.keyframe_points[0].handle_right.x, 17, places=3)
        self.assertEqual(still.keyframe_points[0].handle_right.y, 3.0)

    def test_mirroring_and_releasing_the_key(self):
        for name, opposite, value, change in (
            ("graph_influence_right", "graph_influence_left", 70, lambda x, y: (0.7, y)),
            ("graph_height_right", "graph_height_left", 0.6, lambda x, y: (x, 0.6)),
            ("graph_x1", "graph_x2", 0.55, lambda x, y: (0.55, y)),
            ("graph_y1", "graph_y2", 0.45, lambda x, y: (x, 0.45)),
        ):
            with self.subTest(name=name):
                self.reset_graph()
                fcurve = self.animate_different()
                left = self.offsets(fcurve, "left")
                bpy.ops.relative_ease.read_handles()
                before = getattr(self.settings, opposite)
                self.hold(mirror=True)
                setattr(self.settings, name, value)
                self.assertOffsets(self.offsets(fcurve, "left"), [change(*item) for item in left])
                expected = 1 - value if name in {"graph_x1", "graph_y1"} else value
                self.assertAlmostEqual(getattr(self.settings, opposite), expected, places=4)
                self.hold()
                setattr(self.settings, name, value)
                self.assertOffsets(self.offsets(fcurve, "left"), left)
                self.assertAlmostEqual(getattr(self.settings, opposite), before, places=4)

    def test_simple_view_can_keep_the_angles(self):
        fcurve = self.animate_different()
        right = self.offsets(fcurve, "right")
        kept = [(0.6, y / x * 0.6) for x, y in right]
        # The key can be pressed and released at any moment.
        for keep_angle, expected in ((True, kept), (False, [(0.6, 0.0)] * 3), (True, kept)):
            self.hold(keep_angle=keep_angle)
            self.settings.influence_right = 60
            self.assertOffsets(self.offsets(fcurve, "right"), expected)
        self.hold(keep_angle=True, mirror=True)
        self.settings.influence_right = 60
        for x, _y in self.offsets(fcurve, "left"):
            self.assertAlmostEqual(x, 0.6, places=4)

    def test_cancelling_restores_the_keyframes(self):
        for name in ("influence_right", "graph_influence_right", "graph_height_left", "graph_y1"):
            with self.subTest(name=name):
                addon.edits.finish_drag()
                fcurve = self.animate_different()
                before, value = self.snapshot(fcurve), getattr(self.settings, name)
                setattr(self.settings, name, value + 0.3)
                self.assertNotEqual(self.snapshot(fcurve), before)
                self.hold(is_cancelled=True)
                setattr(self.settings, name, value)
                self.assertEqual(self.snapshot(fcurve), before)
                self.hold()

    def test_other_edits_are_not_reverted(self):
        fcurve = self.animate_different()
        self.settings.influence_right = 60
        fcurve.keyframe_points[3].co.y = 25.0
        fcurve.keyframe_points[2].handle_left = (35, 30)
        fcurve.update()
        self.settings.influence_right = 61
        self.assertEqual(fcurve.keyframe_points[3].co.y, 25.0)
        self.assertEqual(fcurve.keyframe_points[2].handle_left[:], (35.0, 30.0))

    def test_the_selection_can_change(self):
        fcurve = self.animate_different()
        self.settings.graph_influence_right = 60
        before = self.offsets(fcurve, "right")
        self.select(fcurve, 1)
        self.settings.graph_influence_right = 30
        after = self.offsets(fcurve, "right")
        self.assertOffsets((after[0], after[2]), (before[0], before[2]))
        self.assertAlmostEqual(after[1][0], 0.3, places=4)


class VariationTests(AddonTestCase):
    def shown(self):
        return addon.variations.shown(bpy.context.area.as_pointer())

    def test_only_different_curves_are_shown(self):
        fcurve = self.animate(keys=[(1 + 10 * index, 10.0 * index) for index in range(5)])
        self.select(fcurve, *range(5))
        bpy.ops.relative_ease.set_graph()
        self.settings.graph_influence_right = 50
        self.assertFalse(self.shown())

        addon.easing.write_handle(fcurve.keyframe_points, 2, "right", (0.4, 0.4))
        self.settings.graph_x1 = 0.6
        self.assertEqual(len(self.shown()), 2)
        self.assertAlmostEqual(self.shown()[1][0][1], 0.4, places=4)
        bpy.ops.relative_ease.set_graph()
        self.assertFalse(self.shown())

        addon.easing.write_handle(fcurve.keyframe_points, 2, "right", (0.4, 0.4))
        bpy.ops.relative_ease.read_handles()
        self.assertEqual(len(self.shown()), 2)
        self.assertEqual(addon.variations.shown(0), [])

    def test_the_number_of_curves_is_limited(self):
        fcurve = self.animate(keys=[(1 + 10 * index, 10.0 * index) for index in range(40)])
        self.select(fcurve, *range(40))
        for index in range(39):
            offset = (0.4, 0.02 * index)
            addon.easing.write_handle(fcurve.keyframe_points, index, "right", offset)
        self.settings.graph_x2 = 0.5
        self.assertEqual(len(self.shown()), addon.variations.MAX_CURVES)


class RecordingLayout:
    """Layout that keeps the names of the properties and operators that are drawn."""

    def __init__(self, names):
        self.names = names

    def column(self, **_options):
        return RecordingLayout(self.names)

    row = grid_flow = column

    def label(self, **_options):
        pass

    def prop(self, data, name, **_options):
        assert hasattr(data, name)
        self.names.append(name)

    def operator(self, name, **_options):
        self.names.append(name)
        return types.SimpleNamespace()


class PresetMenuTests(AddonTestCase):
    def setUp(self):
        super().setUp()
        entry = bpy.context.preferences.addons.new()
        entry.module = PACKAGE
        self.addCleanup(bpy.context.preferences.addons.remove, entry)
        self.entry = entry
        self.names = []
        self.layout = RecordingLayout(self.names)

    def test_options(self):
        panel = types.SimpleNamespace(layout=self.layout)
        addon.presets.RELATIVE_EASE_PT_preset_options.draw(panel, bpy.context)
        interpolations = ["show_expo_a", "show_expo_b", "show_elastic", "show_bounce"]
        expected = ["thumbnail_size", "show_names", *interpolations]
        self.assertEqual(self.names, [*expected, "relative_ease.restore_presets"])

    def test_cells_open_their_menu(self):
        titles = []

        def popup_menu(draw, title):
            titles.append(title)
            draw(types.SimpleNamespace(layout=self.layout), bpy.context)

        context = types.SimpleNamespace(
            window_manager=types.SimpleNamespace(popup_menu=popup_menu)
        )
        self.entry.preferences.show_elastic = self.entry.preferences.show_bounce = True
        cells = addon.thumbnails._cells(bpy.context)
        for cell in cells:
            cell.open_menu(context)
        self.assertEqual(titles, [cell.name for cell in cells])
        self.assertEqual(self.names.count("relative_ease.hide_interpolation"), 4)
        self.assertEqual(self.names.count("relative_ease.delete_preset"), len(cells) - 4)


class InterpolationTests(AddonTestCase):
    def test_types_and_directions(self):
        fcurve = self.animate()
        self.select(fcurve, 0)
        for kind, direction, expected in (
            ('EXPO_A', 'END', ('EXPO', 'EASE_OUT')),
            ('EXPO_B', 'END', ('EXPO', 'EASE_IN')),
            ('ELASTIC', 'END', ('ELASTIC', 'EASE_OUT')),
            ('ELASTIC', 'START', ('ELASTIC', 'EASE_IN')),
            ('BOUNCE', 'END', ('BOUNCE', 'EASE_OUT')),
            ('BOUNCE', 'START', ('BOUNCE', 'EASE_IN')),
        ):
            with self.subTest(kind=kind, direction=direction):
                bpy.ops.relative_ease.set_interpolation(type=kind, direction=direction)
                key = fcurve.keyframe_points[0]
                self.assertEqual((key.interpolation, key.easing), expected)
                self.assertEqual(fcurve.keyframe_points[1].interpolation, 'BEZIER')

    def test_thumbnails_are_the_curves_of_blender(self):
        # Of any duration and change of value, as elastic is relative to them.
        for start, end in (((1, 0.0), (101, 1.0)), ((5, 3.0), (55, -400.0)), ((1, 0), (11, 0.01))):
            fcurve = self.animate(keys=(start, end), obj=self.add_object("Other"))
            self.select(fcurve, 0)
            for kind, thumbnail in addon.thumbnails.INTERPOLATION_THUMBNAILS.items():
                with self.subTest(kind=kind, end=end):
                    bpy.ops.relative_ease.set_interpolation(
                        type=kind, amplitude=100.0, period=30.0
                    )
                    for x, y in thumbnail.points[::7]:
                        value = fcurve.evaluate(start[0] + x * (end[0] - start[0]))
                        self.assertAlmostEqual(
                            (value - start[1]) / (end[1] - start[1]), y, places=2
                        )
            bpy.data.objects.remove(bpy.data.objects["Other"])

    def test_elastic_on_the_last_keyframe(self):
        fcurve = self.animate()
        self.select(fcurve, 2)
        self.assertEqual(bpy.ops.relative_ease.set_interpolation(type='ELASTIC'), {'FINISHED'})


class KeepEaseTests(AddonTestCase):
    KEYS = ((1, 0.0), (21, 5.0), (51, 20.0), (71, 10.0))

    def make_curve(self, handle_type='FREE', keys=KEYS):
        """Return an F-curve whose handles have the same influence and different slopes."""
        fcurve = self.animate(keys=keys)
        for index, key in enumerate(fcurve.keyframe_points):
            key.handle_left_type = key.handle_right_type = 'FREE'
            left, right = addon.easing.neighbor_gaps(fcurve.keyframe_points, index)
            slope = 0.1 * index
            key.handle_left = (key.co.x - 0.8 * left, key.co.y - 0.8 * left * slope)
            key.handle_right = (key.co.x + 0.4 * right, key.co.y + 0.4 * right * slope)
            key.handle_left_type = key.handle_right_type = handle_type
        fcurve.update()
        return fcurve

    def transform(self, frames=0.0, value=0.0, scale=None, keep_ease=True):
        """Transform the selected keyframes like the macros, which need the preferences."""
        if keep_ease:
            is_stretched = scale is not None
            result = bpy.ops.relative_ease.store_ease(is_stretched=is_stretched)
            self.assertEqual(result, {'FINISHED'})
        if scale is not None:
            bpy.context.scene.frame_set(1)
            bpy.ops.transform.transform(mode='TIME_SCALE', value=(scale, 0.0, 0.0, 0.0))
        elif self.editor == 'GRAPH_EDITOR':
            bpy.ops.transform.translate(value=(frames, value, 0.0))
        else:
            bpy.ops.transform.transform(mode='TIME_TRANSLATE', value=(frames, 0.0, 0.0, 0.0))
        if keep_ease:
            bpy.ops.relative_ease.restore_ease()

    @staticmethod
    def frames(fcurve):
        return [round(key.co.x, 3) for key in fcurve.keyframe_points]

    def slopes(self, fcurve, index):
        key = fcurve.keyframe_points[index]
        return [
            (handle.y - key.co.y) / (handle.x - key.co.x)
            for handle in (key.handle_left, key.handle_right)
        ]

    def test_moving_keeps_influence_and_speed(self):
        for handle_type in ('FREE', 'ALIGNED'):
            for frames in (-15, 12):
                with self.subTest(handle_type=handle_type, frames=frames):
                    fcurve = self.make_curve(handle_type)
                    self.select(fcurve, 1)
                    self.transform(frames)
                    self.assertEqual(self.frames(fcurve), [1, 21 + frames, 51, 71])
                    for index in range(4):
                        self.assertInfluence(fcurve, index, 80, 40)
                        for slope in self.slopes(fcurve, index):
                            self.assertAlmostEqual(slope, 0.1 * index, places=3)
                    self.assertEqual(fcurve.keyframe_points[1].handle_left_type, handle_type)
                    self.obj.animation_data_clear()

    def test_moving_past_another_keyframe(self):
        fcurve = self.make_curve()
        self.select(fcurve, 1)
        self.transform(40)
        self.assertEqual(self.frames(fcurve), [1, 51, 61, 71])
        for index, slope in enumerate((0.0, 0.2, 0.1, 0.3)):
            self.assertInfluence(fcurve, index, 80, 40)
            self.assertAlmostEqual(self.slopes(fcurve, index)[0], slope, places=3)

    def test_moving_onto_another_keyframe(self):
        fcurve = self.make_curve()
        self.select(fcurve, 1)
        self.transform(30)
        self.assertEqual(self.frames(fcurve), [1, 51, 71])
        self.assertEqual(fcurve.keyframe_points[1].co.y, 5.0)
        for index in range(3):
            self.assertInfluence(fcurve, index, 80, 40)

    def test_other_changes_are_the_ones_of_blender(self):
        """Nothing is adapted if the distances are the same, or if it is not possible."""
        for name, handle_type, indices, options in (
            ("all of them", 'FREE', (0, 1, 2, 3), {"frames": 10}),
            ("automatic", 'AUTO_CLAMPED', (1,), {"frames": 10}),
            ("vector", 'VECTOR', (1,), {"frames": 10}),
            ("negative scale", 'FREE', (1, 2, 3), {"scale": -1.0}),
        ):
            with self.subTest(name=name):
                results = []
                for keep_ease in (True, False):
                    fcurve = self.make_curve(handle_type)
                    self.select(fcurve, *indices)
                    self.transform(keep_ease=keep_ease, **options)
                    results.append((self.frames(fcurve), self.snapshot(fcurve)))
                    self.obj.animation_data_clear()
                self.assertEqual(results[0][0], results[1][0])
                for state, other in zip(results[0][1], results[1][1]):
                    self.assertEqual(state[:4], other[:4])
                    for value, expected in zip(state[4:], other[4:]):
                        self.assertAlmostEqual(value, expected, places=3)

    def test_elastic_is_relative(self):
        fcurve = self.make_curve()
        self.select(fcurve, 0, 1)
        bpy.ops.relative_ease.set_interpolation(type='ELASTIC', amplitude=150.0, period=30.0)
        self.select(fcurve, 1)
        self.transform(20)
        key = fcurve.keyframe_points[0]
        self.assertAlmostEqual(key.period, 0.3 * 40.0, places=3)
        self.assertAlmostEqual(key.amplitude, 1.5 * 5.0, places=3)

    def test_the_adapted_keyframes_are_counted(self):
        for handle_type, indices, count in (
            ('FREE', (1,), 3),
            ('FREE', (3,), 2),
            ('FREE', (0, 1, 2, 3), 0),
            ('AUTO_CLAMPED', (1,), 0),
        ):
            with self.subTest(handle_type=handle_type, indices=indices):
                fcurve = self.make_curve(handle_type)
                self.select(fcurve, *indices)
                addon.keep_ease.store([fcurve])
                self.transform(5, keep_ease=False)
                self.assertEqual(addon.keep_ease.restore([fcurve]), count)
                self.obj.animation_data_clear()

    def test_shortcuts_keep_their_order(self):
        """Dragging selects with a box before moving, which only the same event does."""
        def item(idname, event, mode=None):
            result = types.SimpleNamespace(idname=idname, event=event)
            result.properties = types.SimpleNamespace(mode=mode)
            result.compare = lambda other: other.event == event
            return result

        items = [
            item("action.clickselect", "click"),
            item("action.select_box", "drag"),
            item("action.select_box", "B"),
            item("transform.transform", "G", 'TIME_TRANSLATE'),
            item("transform.transform", "drag", 'TIME_TRANSLATE'),
            item("transform.transform", "other", 'ROTATION'),
            item("action.after", "drag"),
        ]
        operators = {"transform.transform": {'TIME_TRANSLATE'}}
        self.assertEqual(addon.keep_ease.find_shortcuts(items, operators), [1, 3, 4])

    def test_nothing_is_stored_without_a_selection(self):
        self.select(self.make_curve())
        self.assertEqual(bpy.ops.relative_ease.store_ease(), {'CANCELLED'})

    def test_the_result_is_only_reported_when_debugging(self):
        messages = []
        operator = types.SimpleNamespace(report=lambda _level, message: messages.append(message))
        self.addCleanup(setattr, bpy.app, "debug", bpy.app.debug)
        for is_debugging, expected in ((False, []), (True, ["Kept easing of 3 keyframes"])):
            with self.subTest(is_debugging=is_debugging):
                fcurve = self.make_curve()
                self.select(fcurve, 1)
                bpy.ops.relative_ease.store_ease()
                fcurve.keyframe_points[1].co.x += 5.0
                bpy.app.debug = is_debugging
                addon.keep_ease.RELATIVE_EASE_OT_restore_ease.execute(operator, bpy.context)
                bpy.app.debug = False
                self.assertEqual(messages, expected)

    def test_it_needs_the_preferences(self):
        self.select(self.make_curve(), 1)
        self.assertFalse(bpy.ops.relative_ease.translate.poll())
        self.assertFalse(bpy.ops.relative_ease.transform.poll())
        original = addon.preferences.get
        self.addCleanup(setattr, addon.preferences, "get", original)
        addon.preferences.get = lambda context: types.SimpleNamespace(keep_ease=True)
        self.assertTrue(bpy.ops.relative_ease.translate.poll())
        self.assertTrue(bpy.ops.relative_ease.transform.poll())


class GraphKeepEaseTests(KeepEaseTests):
    def test_moving_values_only_moves_the_handles(self):
        fcurve = self.make_curve()
        self.select(fcurve, 1)
        self.transform(value=3.0)
        self.assertEqual(fcurve.keyframe_points[1].co.y, 8.0)
        for index in range(4):
            self.assertInfluence(fcurve, index, 80, 40)
            self.assertAlmostEqual(self.slopes(fcurve, index)[0], 0.1 * index, places=3)

    def test_handles_can_be_edited(self):
        fcurve = self.make_curve()
        self.select(fcurve)
        fcurve.keyframe_points[1].select_right_handle = True
        before = fcurve.keyframe_points[1].handle_right.copy()
        self.transform(5, 2.0)
        after = fcurve.keyframe_points[1].handle_right
        self.assertAlmostEqual(after.x - before.x, 5.0, places=3)
        self.assertAlmostEqual(after.y - before.y, 2.0, places=3)


class DopeSheetKeepEaseTests(KeepEaseTests):
    editor = 'DOPESHEET_EDITOR'

    def test_stretching_keeps_the_shape(self):
        fcurve = self.make_curve()
        shapes = [addon.easing.read_ease(fcurve.keyframe_points, index) for index in range(4)]
        self.select(fcurve, 0, 1, 2, 3)
        self.transform(scale=2.0)
        self.assertEqual(self.frames(fcurve), [1, 41, 101, 141])
        for index, shape in enumerate(shapes):
            ease = addon.easing.read_ease(fcurve.keyframe_points, index)
            for value, expected in zip(ease[:4], shape[:4]):
                if expected is not None:
                    self.assertAlmostEqual(value, expected, places=3)

    def test_stretching_a_part_does_not_make_corners(self):
        fcurve = self.make_curve('ALIGNED')
        self.select(fcurve, 0, 1)
        self.transform(scale=1.5)
        self.assertEqual(self.frames(fcurve), [1, 31, 51, 71])
        for index in range(4):
            self.assertInfluence(fcurve, index, 80, 40)
            left, right = self.slopes(fcurve, index)
            self.assertAlmostEqual(left, right, places=3)
        # The distance to the previous keyframe has grown more, so its slope is gentler.
        self.assertAlmostEqual(self.slopes(fcurve, 1)[0], 0.1 / 1.5, places=3)


# Its tests are the ones of each editor.
del KeepEaseTests


SECTION_DEFAULTS = {
    "thumbnail_size": 'LARGE',
    "show_names": True,
    "show_expo_a": True,
    "show_expo_b": True,
    "show_elastic": False,
    "show_bounce": False,
}


class PresetTests(AddonTestCase):
    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "presets.json"
        self.presets = addon.presets
        original = self.presets._file_path
        self.addCleanup(setattr, self.presets, "_file_path", original)
        self.presets._file_path = lambda create=False: self.path
        self.presets.load()
        self.assertEqual(self.names(), ["88-66", "66-88"])
        make = self.presets.Preset
        self.presets._presets[:] = (
            make("A1", 20.0, 0.8, 100.0, 0.0),
            make("A2", 20.0, 0.6, 90.0, 0.0),
            make("B1", 100.0, 0.0, 0.0, 0.8),
            make("92-64", 64.0, 0.0, 92.0, 0.0),
        )
        self.presets._save(None)

    def names(self):
        return [preset.name for preset in self.presets.shown()]

    def set_graph(self, right, left):
        self.reset_graph()
        with addon.edits.live_update_disabled():
            self.settings.graph_influence_right, self.settings.graph_height_right = right
            self.settings.graph_influence_left, self.settings.graph_height_left = left

    def test_apply(self):
        fcurve = self.animate()
        self.select(fcurve, 0, 1)
        for index, preset in enumerate(self.presets.shown()):
            with self.subTest(name=preset.name):
                bpy.ops.relative_ease.apply_preset(index=index)
                selection = addon.easing.selected_keyframes(bpy.context)
                handles = addon.easing.read_handles(selection)
                self.assertAlmostEqual(handles.influence_right, preset.influence_right, delta=0.1)
                self.assertAlmostEqual(handles.influence_left, preset.influence_left, delta=0.1)
                self.assertAlmostEqual(handles.height_right, preset.height_right, delta=0.01)
                self.assertAlmostEqual(handles.height_left, preset.height_left, delta=0.01)
                self.assertTrue(preset.is_same_curve(self.presets.current(bpy.context)))

    def test_without_selection_it_is_only_shown(self):
        fcurve = self.animate()
        before = self.snapshot(fcurve)
        self.assertEqual(bpy.ops.relative_ease.apply_preset(index=0), {'FINISHED'})
        self.assertEqual(self.snapshot(fcurve), before)
        self.assertAlmostEqual(self.settings.influence_right, 20.0)
        self.assertAlmostEqual(self.settings.graph_height_right, 0.8)

    def test_save(self):
        self.set_graph((40.0, -0.25), (75.0, 0.5))
        bpy.ops.relative_ease.save_preset()
        self.assertEqual(self.names()[-1], "75-40")
        self.presets._presets[:] = []
        self.presets.load()
        saved = self.presets.shown()[-1]
        self.assertEqual(saved, self.presets.Preset("75-40", 40.0, -0.25, 75.0, 0.5))

    def test_the_same_curve_is_not_saved_twice(self):
        self.set_graph((64.0, 0.0), (92.0, 0.0))
        self.assertEqual(bpy.ops.relative_ease.save_preset(), {'CANCELLED'})
        self.assertEqual(self.names(), ["A1", "A2", "B1", "92-64"])

    def test_heights_are_not_saved_from_the_simple_view(self):
        self.addCleanup(setattr, bpy.context.workspace, "relative_ease_show_graph", True)
        self.set_graph((40.0, 0.5), (75.0, 0.5))
        bpy.context.workspace.relative_ease_show_graph = False
        bpy.ops.relative_ease.save_preset()
        saved = self.presets.shown()[-1]
        self.assertEqual((saved.height_right, saved.height_left), (0.0, 0.0))

    def test_edit(self):
        bpy.ops.relative_ease.rename_preset(index=0, name="  Suave ñ ")
        self.assertEqual(self.names(), ["Suave ñ", "A2", "B1", "92-64"])
        bpy.ops.relative_ease.rename_preset(index=0, name="  ")
        self.assertEqual(self.names()[0], "Suave ñ")
        bpy.ops.relative_ease.move_preset(index=0, direction='RIGHT')
        bpy.ops.relative_ease.move_preset(index=3, direction='RIGHT')
        self.assertEqual(self.names(), ["A2", "Suave ñ", "B1", "92-64"])
        bpy.ops.relative_ease.delete_preset(index=2)
        self.set_graph((10.0, 0.0), (50.0, 0.0))
        bpy.ops.relative_ease.replace_preset(index=1)
        bpy.ops.relative_ease.replace_preset(index=2)
        self.presets.load()
        self.assertEqual(self.names(), ["A2", "Suave ñ", "50-10"])
        self.assertAlmostEqual(self.presets.shown()[1].influence_left, 50.0)

    def test_restore(self):
        entry = bpy.context.preferences.addons.new()
        entry.module = PACKAGE
        self.addCleanup(bpy.context.preferences.addons.remove, entry)
        options = {name: getattr(entry.preferences, name) for name in SECTION_DEFAULTS}
        self.assertEqual(options, SECTION_DEFAULTS)
        entry.preferences.thumbnail_size = 'SMALL'
        for name in ("show_names", "show_expo_a", "show_expo_b"):
            setattr(entry.preferences, name, False)
        entry.preferences.show_elastic = entry.preferences.show_bounce = True
        entry.preferences.show_percentages = False
        self.assertEqual(bpy.ops.relative_ease.restore_presets(), {'FINISHED'})
        options = {name: getattr(entry.preferences, name) for name in SECTION_DEFAULTS}
        self.assertEqual(options, SECTION_DEFAULTS)
        # The other settings are not of this section.
        self.assertFalse(entry.preferences.show_percentages)
        self.assertEqual(self.names(), ["88-66", "66-88"])
        shown = [cell.name for cell in addon.thumbnails._cells(bpy.context)]
        self.assertEqual(shown, ["Expo In", "Expo Out", "88-66", "66-88"])
        self.presets._presets.clear()
        self.presets.load()
        self.assertEqual(self.names(), ["88-66", "66-88"])

    def test_grid_does_not_jump(self):
        """The buttons change size gradually, and always fit."""
        for name, size in addon.thumbnails.SIZES.items():
            previous = None
            for tenths in range(960, 8000):
                content = tenths / 10.0
                with self.subTest(size=name, content=content):
                    columns, width = addon.thumbnails.grid_size(content, size)
                    width = width or content / columns
                    self.assertLessEqual(columns * width, content + 1e-3)
                    self.assertGreater((columns + 1) * width, content)
                    self.assertLessEqual(width, size.max_width)
                    if previous is not None:
                        self.assertAlmostEqual(width, previous, delta=0.05)
                    previous = width

    def test_name_under_the_mouse(self):
        thumbnails = addon.thumbnails
        self.assertEqual(thumbnails.hovered_name(bpy.context), "")
        for cell in thumbnails._cells(bpy.context):
            thumbnails.set_hovered(bpy.context, cell)
            self.assertEqual(thumbnails.hovered_name(bpy.context), cell.name)
        bpy.ops.relative_ease.delete_preset(index=cell.identifier)
        self.assertEqual(thumbnails.hovered_name(bpy.context), "")
        thumbnails.set_hovered(bpy.context, None)
        self.assertEqual(thumbnails.hovered_name(bpy.context), "")

    def test_corners_of_the_grid(self):
        thumbnails, drawing = addon.thumbnails, addon.drawing
        bottom = drawing.BOTTOM_LEFT + drawing.BOTTOM_RIGHT
        for lengths, show_names, expected, exposed in (
            ((3,), False, [drawing.ALL_CORNERS], [0]),
            ((3,), True, [drawing.TOP], [3]),
            ((3, 3), False, [drawing.TOP, bottom], [3, 0]),
            ((3, 3, 1), False, [drawing.TOP, drawing.BOTTOM_RIGHT, bottom], [3, 1, 0]),
            ((3, 1), True, [drawing.TOP, 0], [3, 1]),
        ):
            with self.subTest(lengths=lengths, show_names=show_names):
                rows = [[None] * length for length in lengths]
                size = thumbnails.SIZES['MEDIUM']
                grid = thumbnails.Grid(size, show_names, 3, None, rows)
                corners = [thumbnails._rounded_corners(grid, i) for i in range(len(rows))]
                self.assertEqual(corners, expected)
                first = [thumbnails._first_exposed_column(grid, i) for i in range(len(rows))]
                self.assertEqual(first, exposed)

    def test_every_preset_can_be_deleted(self):
        for _name in self.names():
            bpy.ops.relative_ease.delete_preset(index=0)
        self.presets.load()
        self.assertEqual(self.names(), [])
        self.assertEqual(bpy.ops.relative_ease.apply_preset(index=0), {'CANCELLED'})

    def test_changes_of_another_window_are_kept(self):
        bpy.ops.relative_ease.rename_preset(index=0, name="Mine")
        other = self.path.read_text(encoding="utf-8")
        bpy.ops.relative_ease.delete_preset(index=0)
        self.path.write_text(other, encoding="utf-8")
        bpy.ops.relative_ease.delete_preset(index=0)
        self.assertEqual(self.names(), ["Mine", "B1", "92-64"])

    def test_a_damaged_file_is_kept(self):
        for content in (
            "{",
            "[]",
            '{"presets": [{"name": "A"}]}',
            '{"presets": [{"name": "A", "right": [50, NaN], "left": [50, 0]}]}',
        ):
            with self.subTest(content=content):
                self.path.write_text(content, encoding="utf-8")
                self.presets.load()
                self.assertTrue(self.names())
                backup = self.path.with_suffix(".json.bak")
                self.assertEqual(backup.read_text(encoding="utf-8"), content)

    def test_buttons_are_located_while_scrolling(self):
        """The limits are the same when the edge of the region hides a part of the button."""
        panel, button = (0.2, 0.2, 0.2), (0.3, 0.3, 0.3)
        outline, height, size = 1, 44, 200
        for bottom in range(-height + 6, size - 6):
            fill = range(bottom + outline, bottom + height - outline)
            pixels = [button if row in fill else panel for row in range(size)]
            for error in (-2, 0, 3):
                with self.subTest(bottom=bottom, error=error):
                    expected = (bottom + error, bottom + error + height)
                    found = addon.thumbnails._find_button(pixels, expected, outline, 1.0)
                    self.assertEqual(found, (bottom, bottom + height))

    def test_hidden_buttons_keep_the_expected_limits(self):
        pixels = [(0.2, 0.2, 0.2)] * 100
        for expected in ((-60, -16), (120, 164), (30, 74)):
            found = addon.thumbnails._find_button(pixels, expected, 1, 1.0)
            self.assertEqual(found, expected)


class DrawingTests(AddonTestCase):
    def test_straight_lines_are_sharp(self):
        for width in (1, 2, 3):
            for position in (10.0, 10.3, 10.5, 10.9):
                with self.subTest(width=width, position=position):
                    snapped = addon.drawing.snap_to_pixels(position, width)
                    self.assertEqual((snapped - width / 2.0) % 1.0, 0.0)
                    self.assertLessEqual(abs(snapped - position), 0.5)

    def test_line_keeps_its_width(self):
        points = [(x, 0.05 * x * x) for x in range(20)]
        (strip,) = addon.drawing.line_strips(points)
        self.assertEqual([point for point, _normal in strip], points)
        for (start, _normal), (end, normal) in zip(strip, strip[1:]):
            length = math.dist(start, end)
            across = ((start[1] - end[1]) / length, (end[0] - start[0]) / length)
            self.assertAlmostEqual(normal[0] * across[0] + normal[1] * across[1], 1.0)

    def test_line_is_split_at_sharp_corners(self):
        strips = addon.drawing.line_strips([(0, 0), (1, 5), (2, 0), (3, 0.1)])
        self.assertEqual([len(strip) for strip in strips], [2, 2, 2])
        self.assertEqual(strips[0][-1][0], strips[1][0][0])

    def test_lines_are_cut_at_the_edges(self):
        clip = addon.drawing.clip_line
        points = [(0, 0), (1, 4), (2, 0), (3, 1), (4, -3)]
        self.assertEqual(clip(points, -5, 5), [points])
        self.assertEqual(
            clip(points, 0, 2),
            [[(0, 0), (0.5, 2.0)], [(1.5, 2.0), (2, 0), (3, 1), (3.25, 0.0)]],
        )
        self.assertEqual(clip(points, 5, 6), [])
        self.assertEqual(clip([(0, 1), (3, 1)], 0, 2), [[(0, 1), (3, 1)]])
        self.assertEqual(clip([(0, 3), (3, 3)], 0, 2), [])

    def test_line_without_length(self):
        self.assertEqual(addon.drawing.line_strips([(1.0, 1.0), (1.0, 1.0)]), [])

    def test_tint(self):
        for color, target in (
            ((0.33, 0.33, 0.33), (0.2, 0.2, 0.2)),
            ((0.8, 0.8, 0.8), (0.9, 0.95, 0.9)),
            ((0.3, 0.5, 0.7), (0.4, 0.4, 0.7)),
        ):
            with self.subTest(color=color):
                *tint, opacity = addon.drawing.tint(color, target)
                self.assertLess(opacity, 1.0)
                for start, channel, end in zip(color, tint, target):
                    self.assertAlmostEqual(start * (1 - opacity) + channel * opacity, end)


class ThemeTests(AddonTestCase):
    def setUp(self):
        super().setUp()
        self.theme = sys.modules[f"{PACKAGE}.theme"]

    def test_values_come_from_the_theme(self):
        interface = bpy.context.preferences.themes[0].user_interface
        original = interface.wcol_num.roundness
        self.addCleanup(setattr, interface.wcol_num, "roundness", original)
        interface.wcol_num.roundness = 0.25
        self.assertAlmostEqual(self.theme.roundness(bpy.context), 0.125)

        color = self.theme.color(bpy.context, "user_interface.axis_z", (0.0, 0.0, 0.0))
        for value, expected in zip(color, interface.axis_z):
            self.assertAlmostEqual(value, expected, places=5)

    def test_unit_is_rounded_like_in_blender(self):
        cases = (
            (1.0, 1.0, 20),
            (1.25, 1.0, 25),
            (1.5, 1.0, 29),
            (2.0, 2.0, 40),
            # 110% on a screen with twice the pixels, which is 39.5 with less precision.
            (2.194444417953491, 2.0, 44),
        )
        for scale, pixel, expected in cases:
            with self.subTest(scale=scale):
                system = types.SimpleNamespace(ui_scale=scale, pixel_size=pixel)
                preferences = types.SimpleNamespace(system=system)
                context = types.SimpleNamespace(preferences=preferences)
                self.assertEqual(self.theme.unit_size(context), expected)

    def test_missing_values_have_a_fallback(self):
        fallback = (0.1, 0.2, 0.3)
        for path in ("missing", "user_interface.missing", "user_interface.wcol_num.roundness"):
            with self.subTest(path=path):
                self.assertEqual(self.theme.color(bpy.context, path, fallback), fallback)

        preferences = types.SimpleNamespace(themes=(), ui_styles=())
        context = types.SimpleNamespace(preferences=preferences)
        self.assertEqual(self.theme.color(context, "user_interface.axis_z", fallback), fallback)
        self.assertEqual(self.theme.roundness(context), self.theme.ROUNDNESS)
        self.assertEqual(self.theme.font_size(context), self.theme.FONT_SIZE)

    def test_paths_exist_in_this_version(self):
        widget = addon.curve_widget
        colors = widget._theme_colors(bpy.context)
        interface = bpy.context.preferences.themes[0].user_interface
        for value, expected in zip(colors["outline"], interface.wcol_num.outline):
            self.assertAlmostEqual(value, expected, places=5)


class RegistrationTests(AddonTestCase):
    def test_operators_support_undo(self):
        for name in ("set_influence", "set_handles", "set_interpolation", "paste"):
            self.assertIn('UNDO', getattr(bpy.ops.relative_ease, name).bl_options)

    def test_descriptions_of_every_button(self):
        operators = addon.operators
        for cls, name in (
            (operators.RELATIVE_EASE_OT_set_handles, "shape"),
            (operators.RELATIVE_EASE_OT_set_interpolation, "type"),
        ):
            properties = bpy.context.window_manager.operator_properties_last(cls.bl_idname)
            for item in properties.bl_rna.properties[name].enum_items:
                with self.subTest(item=item.identifier):
                    setattr(properties, name, item.identifier)
                    self.assertIn(item.description, cls.description(bpy.context, properties))

    def test_operators_are_disabled_in_other_editors(self):
        bpy.context.area.type = 'VIEW_3D'
        self.assertFalse(bpy.ops.relative_ease.set_influence.poll())

    def test_unregister_removes_the_scene_property(self):
        addon.unregister()
        self.assertFalse(hasattr(bpy.types.Scene, "relative_ease"))
        addon.register()


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful():
        raise SystemExit(1)
