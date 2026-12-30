# SPDX-FileCopyrightText: 2023-2026 Fede Parodi
# SPDX-License-Identifier: GPL-3.0-or-later

"""Tests for the drawings of the panel, which need a window and a GPU backend.

They open the panel, read its pixels and look for the curves where they should be.
Usage, from the root of the repository:

    blender --factory-startup --gpu-backend vulkan --python tests/run_ui_tests.py -- \
        --backend VULKAN --output captures

The backend is only given to check that Blender has not replaced it with another one.
"""

import argparse
import importlib.util
import os
import sys
import traceback
from pathlib import Path

import bpy
import gpu
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = "relative_ease"
# Seconds between steps, for Blender to redraw. Software renderers are slow.
INTERVAL = 0.5
# Scales of the interface, whose sizes in pixels are rounded in different ways.
UI_SCALES = (0.9, 1.05, 1.1, 1.25, 1.5)
# Widths of the lines of the interface, which also change the size of the buttons.
LINE_WIDTHS = ('THIN', 'THICK')
LINE_WIDTH_SCALES = (0.9, 1.0, 1.25)
# Presets that do not fit in the window, to scroll the panel.
MANY_PRESETS = 120
FIRST_INTERVAL = 3.0


def load_addon():
    spec = importlib.util.spec_from_file_location(
        PACKAGE, ROOT / "__init__.py", submodule_search_locations=[str(ROOT)]
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[PACKAGE] = module
    spec.loader.exec_module(module)
    return module


def parse_arguments():
    parser = argparse.ArgumentParser()
    parser.add_argument("--backend")
    parser.add_argument("--output", type=Path, default=Path("captures"))
    arguments = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    return parser.parse_args(arguments)


class PanelTest:
    """Opens the panel on the biggest editor of the window and checks its captures."""

    def __init__(self, output):
        self.output = output.resolve()
        self.output.mkdir(parents=True, exist_ok=True)
        self.window = bpy.context.window_manager.windows[0]
        self.area = max(self.window.screen.areas, key=lambda area: area.width * area.height)
        # Pixels of the sidebar before and after the add-on draws on it.
        self.original = self.pixels = None
        # Handlers are called in the order in which they are added.
        self.add_handler("original")
        addon.register()
        self.add_handler("pixels")

    @property
    def sidebar(self):
        return next(region for region in self.area.regions if region.type == 'UI')

    def override(self):
        return bpy.context.temp_override(
            window=self.window, area=self.area, region=self.sidebar
        )

    # Steps. Blender redraws between them.

    def open_editor(self):
        self.window.workspace.relative_ease_show_graph = True
        obj = bpy.context.object
        for frame, value in ((1, 0.0), (40, 5.0), (80, -3.0)):
            obj.location[0] = value
            obj.keyframe_insert("location", index=0, frame=frame)
        self.area.type = 'GRAPH_EDITOR'
        self.area.spaces.active.show_region_ui = True

    def open_panel(self):
        self.sidebar.active_panel_category = addon.curve_widget.PANEL_CATEGORY

    def redraw(self):
        self.area.tag_redraw()

    def show_simple_view(self):
        self.window.workspace.relative_ease_show_graph = False

    def show_graph(self):
        self.window.workspace.relative_ease_show_graph = True

    def enable_preferences(self):
        self.preferences = bpy.context.preferences.addons.new()
        self.preferences.module = PACKAGE

    def add_presets(self, count):
        """Fill more than one row, and leave the last one incomplete."""
        make = addon.presets.Preset
        addon.presets._presets += [
            make(
                str(index),
                90.0 - 10.0 * (index % 9),
                0.0,
                30.0 + 5.0 * (index % 9),
                -0.1 * (index % 3),
            )
            for index in range(count)
        ]

    def show_tall_curve(self):
        """Show a curve whose handles do not fit in the graph, and save it as a preset."""
        settings = self.window.scene.relative_ease
        settings.graph_influence_right, settings.graph_height_right = 80.0, 8.0
        settings.graph_influence_left, settings.graph_height_left = 60.0, 5.5
        addon.presets._presets.append(addon.presets.Preset("tall", 80.0, 8.0, 60.0, 5.5))

    def hover_handle(self, side):
        with self.override():
            addon.curve_widget._set_state(bpy.context, side)

    def check_tall_curve(self, name):
        """Check that nothing is drawn outside of the graph, up to the next buttons."""
        self.check(name)
        with self.override():
            view = addon.curve_widget._get_view(bpy.context, bpy.context.region)
        columns = slice(view.x_min, view.x_max)
        above = slice(view.y_max, view.y_max + round(4 * view.scale))
        difference = np.abs(self.pixels - self.original)[above, columns]
        assert difference.max() < 0.01, "The curve is drawn outside of the graph"

    def set_thumbnails(self, size, show_names):
        self.preferences.preferences.thumbnail_size = size
        self.preferences.preferences.show_names = show_names

    def set_hovered(self, index):
        cells = [cell for row in self.grid.rows for cell in row]
        with self.override():
            addon.thumbnails.set_hovered(bpy.context, None if index is None else cells[index])

    def set_scale(self, scale):
        bpy.context.preferences.view.ui_scale = scale

    def set_line_width(self, width):
        bpy.context.preferences.view.ui_line_width = width

    def scroll(self):
        with self.override():
            for _step in range(3):
                bpy.ops.view2d.scroll_down()

    # Checks.

    def add_handler(self, name):
        bpy.types.SpaceGraphEditor.draw_handler_add(
            self.read_sidebar, (name,), 'UI', 'POST_PIXEL'
        )

    def read_sidebar(self, name):
        """Keep the pixels that the sidebar has when the handler is called.

        The screenshots of Blender are black with OpenGL on a virtual screen.
        """
        if bpy.context.area == self.area:
            region = bpy.context.region
            colors = addon.drawing.read_pixels(0, 0, region.width, region.height)
            pixels = np.array(colors, dtype=np.float32)
            setattr(self, name, pixels.reshape(region.height, region.width, 3))

    def save(self, name):
        height, width, _channels = self.pixels.shape
        image = bpy.data.images.new(name, width, height)
        pixels = np.ones((height, width, 4), dtype=np.float32)
        pixels[:, :, :3] = self.pixels
        image.pixels.foreach_set(pixels.ravel())
        image.filepath_raw = str(self.output / f"{name}.png")
        image.file_format = 'PNG'
        image.save()
        bpy.data.images.remove(image)

    @staticmethod
    def has_color(pixels, position, color, background, reach=2):
        """Return whether a color is next to a position of the region.

        It can be mixed with the background, as thin lines can be between two pixels.
        """
        x, y = (int(value) for value in position)
        area = pixels[max(y - reach, 0) : y + reach + 1, max(x - reach, 0) : x + reach + 1]
        change = np.array(color) - np.array(background)
        opacity = ((area - background) @ change / (change @ change)).clip(0.0, 1.0)
        difference = np.abs(area - background - opacity[:, :, None] * change).max(axis=2)
        return bool(((opacity > 0.5) & (difference < 0.06)).any())

    def check(self, name, is_scrolled=False):
        self.save(name)
        pixels = self.pixels
        with self.override():
            context = bpy.context
            view = addon.curve_widget._get_view(context, context.region)
            colors = addon.curve_widget._theme_colors(context)
            edges = addon.thumbnails._column_edges(self.area.as_pointer(), self.grid, view)
            limits = [
                row.in_region(context.region)
                for row in addon.thumbnails._limits[self.area.as_pointer()]
            ]
        marker = (pixels[:, :, 0] > 0.9) & (pixels[:, :, 1] < 0.1) & (pixels[:, :, 2] > 0.9)
        assert not marker.any(), "The marker is visible, so nothing is drawn over it"

        blue, background = colors["preset"][:3], colors["background"][:3]
        height = pixels.shape[0]
        targets = {}
        if context.workspace.relative_ease_show_graph:
            targets["first keyframe"] = view.to_region((0.0, 0.0))
            targets["last keyframe"] = view.to_region((1.0, 1.0))
            points = addon.graph.curve_points(view.right, view.left)
            targets["center of the curve"] = view.to_region(points[len(points) // 2])
        else:
            targets["keyframe"] = view.to_region(view.keyframe)
        targets = {name: (position, blue) for name, position in targets.items()}
        padding_x = self.grid.size.padding_x * view.scale
        padding_y = self.grid.size.padding_y * view.scale
        assert len(limits) == len(self.grid.rows)
        for index, (row, (bottom, top)) in enumerate(zip(self.grid.rows, limits)):
            for column, cell in enumerate(row):
                # The curves start above the bottom if they or their handles go below it.
                thumbnail = cell.thumbnail
                heights = [y for _x, y in (*thumbnail.points, *thumbnail.handles)]
                lowest, highest = max(min(heights), -1.0), min(max(heights), 2.0)
                rise = -lowest / (highest - lowest) * (top - bottom - 2.0 * padding_y)
                start = (edges[column] + padding_x, bottom + padding_y + rise)
                is_hovered = addon.thumbnails._hovered == (self.area.as_pointer(), cell.identifier)
                is_blue = cell.is_interpolation or is_hovered
                color = blue if is_blue else colors["custom_preset"][:3]
                targets[f"thumbnail {column + 1} of row {index + 1}"] = (start, color)

        visible = {
            target: (position, color)
            for target, (position, color) in targets.items()
            if 3 <= position[1] < height - 3
        }
        assert visible, "Nothing to check is visible"
        if is_scrolled:
            assert len(visible) < len(targets), "The window is too tall to scroll the panel"
        else:
            # Otherwise there would be drawings that nobody checks.
            is_panel = np.abs(self.original[4, view.x_min] - colors["panel"]).max() < 0.01
            is_whole = len(visible) == len(targets) and not is_panel
            assert is_whole, "The window is too small for the panel"
        missing = [
            target
            for target, (position, color) in visible.items()
            if not self.has_color(pixels, position, color, background)
        ]
        assert not missing, f"Not drawn: {', '.join(missing)}"
        self.check_bottom_edges(limits, edges, background)
        self.check_values(view, colors["outline"][:3])
        self.check_thumbnails(view)
        print(f"{name}: {len(visible)} of {len(targets)} drawings are visible and correct")

    @staticmethod
    def runs(pixels):
        """Return the start and the end of each area of a line of pixels with the same color."""
        changes = np.abs(np.diff(pixels, axis=0)).max(axis=1) > 0.008
        edges = [0, *(np.flatnonzero(changes) + 1).tolist(), len(pixels)]
        return list(zip(edges, edges[1:]))

    # The next checks look for the buttons in the pixels that Blender has drawn, because the
    # positions that the add-on uses could be wrong.

    def find_button(self, view):
        """Return the vertical limits of the button below the values, without its outline."""
        height = round(addon.drawing.ROW_HEIGHT * view.scale - view.pixel)
        column = self.original[:, view.x_min + round(6 * view.scale)]
        button = addon.theme.color(bpy.context, "user_interface.wcol_tool.inner", (0.0,) * 3)
        limits = [
            (start, end)
            for start, end in self.runs(column)
            if end - start == height and np.abs(column[start] - button).max() < 0.02
        ]
        # The other sections, which are below, also have buttons.
        return max((pair for pair in limits if pair[1] < view.y_min), default=None)

    def check_values(self, view, outline):
        """Check that the values have the same size and one line between them.

        The add-on draws the percentages, and Blender the numbers.
        """
        button = self.find_button(view)
        if button is None:
            assert view.y_min < 2 * addon.drawing.ROW_HEIGHT * view.scale, "No button is found"
            return
        pixel = round(view.pixel)
        height = button[1] - button[0]
        expected = (button[1] + pixel, button[1] + pixel + height)
        for index in range(view.values):
            x = round(view.x_min + (view.x_max - view.x_min) * index / view.values)
            column = self.pixels[:, x + round(4 * view.scale)]
            limits = next(run for run in self.runs(column) if run[0] <= expected[0] < run[1])
            assert limits == expected, f"Value {index + 1} is at {limits} and not at {expected}"

        # The text is above.
        row = self.pixels[expected[0] + max(pixel, round(view.scale)), view.x_min : view.x_max]
        lines = np.abs(row - outline).max(axis=1) < 0.02
        starts = np.flatnonzero(np.diff(lines.astype(int)) == 1) + 1
        ends = np.flatnonzero(np.diff(lines.astype(int)) == -1) + 1
        # Without the ones at the sides.
        widths = [end - start for start, end in zip(starts, ends[ends > starts[0]])]
        assert widths == [pixel] * (view.values - 1), f"Lines between the values: {widths}"

    def check_thumbnails(self, view):
        """Check that each row of drawings covers its buttons and nothing else."""
        pixel = round(view.pixel)
        size = self.grid.size
        x = view.x_min + round(5 * view.scale)
        column = self.original[:, x]
        height = size.rows * addon.drawing.ROW_HEIGHT * view.scale
        button = addon.theme.color(bpy.context, "user_interface.wcol_tool.inner", (0.0,) * 3)
        buttons = [
            (start, end)
            for start, end in self.runs(column)
            if end <= view.y_min
            and 0 < start
            and end < len(column)
            and abs(end - start + 2 * pixel - height) <= 2 * pixel + 1
            and np.abs(column[start] - button).max() < 0.02
        ]
        changes = np.abs(self.pixels[:, x] - column).max(axis=1) > 0.008
        for start, end in buttons:
            assert changes[start:end].all(), f"The button at {start}, {end} is not covered"
            # Above, there is the outline that it can share.
            above = changes[end : end + pixel]
            assert not above.any(), f"Something is drawn above the button at {start}, {end}"
        # Whole rows, as the edges of the region can hide the others.
        visible = [
            limits
            for limits in self.row_limits()
            if limits[0] > pixel and limits[1] < len(column) - pixel
        ]
        assert len(buttons) == len(visible), f"{len(buttons)} rows instead of {len(visible)}"

        # The right edge of each row.
        for cells, (start, end) in zip(self.grid.rows, sorted(buttons, reverse=True)):
            row = slice(view.x_min, None)
            y = (start + end) // 2
            runs = [run for run in self.runs(self.original[y, row]) if run[1] - run[0] > 8]
            right = view.x_min + runs[len(cells) - 1][1]
            changes = np.abs(self.pixels[y] - self.original[y]).max(axis=1) > 0.008
            last = np.flatnonzero(changes)[-1] + 1
            assert last == right, f"The drawings end at {last} and the buttons at {right}"

    def row_limits(self):
        with self.override():
            region = bpy.context.region
            limits = addon.thumbnails._limits[self.area.as_pointer()]
            return [row.in_region(region) for row in limits]

    def check_bottom_edges(self, limits, edges, background):
        """Check that no line crosses the bottom of the thumbnails without others below."""
        for index, (row, (bottom, _top)) in enumerate(zip(self.grid.rows, limits)):
            for column in range(addon.thumbnails._first_exposed_column(self.grid, index), len(row)):
                x = (edges[column] + edges[column + 1]) // 2
                if 0 <= bottom < self.pixels.shape[0]:
                    difference = np.abs(self.pixels[bottom, x] - background).max()
                    assert difference < 0.01, f"Line below thumbnail {column + 1}, row {index + 1}"

    @property
    def grid(self):
        return addon.thumbnails._grids[self.area.as_pointer()]

    def steps(self):
        redraw = [self.redraw] * 3
        yield from (self.open_editor, *redraw, self.open_panel, *redraw)
        yield lambda: self.check("graph")
        yield from (self.show_simple_view, *redraw)
        yield lambda: self.check("simple")
        yield self.enable_preferences
        yield lambda: self.add_presets(9)
        for size, show_names, name in (
            ('LARGE', True, "large_names"),
            ('LARGE', False, "large"),
            ('SMALL', False, "small"),
            ('MEDIUM', False, "medium"),
        ):
            yield lambda: self.set_thumbnails(size, show_names)
            yield from redraw
            yield lambda: self.check(name)
        # A preset, which is blue under the mouse.
        yield lambda: self.set_hovered(5)
        yield from redraw
        yield lambda: self.check("hovered")
        yield lambda: self.set_hovered(None)
        for show_view, name in ((self.show_simple_view, "simple"), (self.show_graph, "graph")):
            yield show_view
            for scale in UI_SCALES:
                yield lambda: self.set_scale(scale)
                yield from redraw
                yield lambda: self.check(f"{name}_{round(scale * 100)}")
        for width in LINE_WIDTHS:
            yield lambda: self.set_line_width(width)
            for show_view, name in ((self.show_simple_view, "simple"), (self.show_graph, "graph")):
                yield show_view
                for scale in LINE_WIDTH_SCALES:
                    yield lambda: self.set_scale(scale)
                    yield from redraw
                    yield lambda: self.check(f"{name}_{round(scale * 100)}_{width.lower()}")
        yield lambda: self.set_line_width('AUTO')
        yield lambda: self.set_scale(1.0)
        yield self.show_tall_curve
        yield from redraw
        yield lambda: self.check_tall_curve("tall")
        yield lambda: self.hover_handle("right")
        yield from redraw
        yield lambda: self.check_tall_curve("tall_hovered")
        yield lambda: self.hover_handle(None)
        yield lambda: self.add_presets(MANY_PRESETS)
        yield from (*redraw, self.scroll, *redraw)
        yield lambda: self.check("scrolled", is_scrolled=True)


def run(arguments):
    """Run one step each time that the timer calls it, and close Blender at the end."""
    steps = PanelTest(arguments.output).steps()

    def advance():
        try:
            step = next(steps, None)
            if step is not None:
                step()
                return INTERVAL
        except Exception:
            traceback.print_exc()
            finish(1)
        print("OK")
        finish(0)

    def finish(code):
        # Closing Blender normally does not allow to return an exit code.
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(code)

    bpy.app.timers.register(advance, first_interval=FIRST_INTERVAL)


arguments = parse_arguments()
backend = gpu.platform.backend_type_get()
print(f"Backend: {backend}, {gpu.platform.renderer_get()}, {gpu.platform.version_get()}")
if arguments.backend and backend != arguments.backend:
    print(f"The backend should be {arguments.backend}")
    sys.stdout.flush()
    os._exit(1)
bpy.context.preferences.view.show_splash = False
addon = load_addon()
run(arguments)
