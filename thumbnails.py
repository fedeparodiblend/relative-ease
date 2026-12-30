# SPDX-FileCopyrightText: 2023-2026 Fede Parodi
# SPDX-License-Identifier: GPL-3.0-or-later

"""Grid of buttons with a drawing of the curve that each one applies.

Blender's buttons can only have small icons. These ones are empty, and the curves are
drawn over them with a translucent background, so that their highlight is visible.
"""

import math
from typing import NamedTuple

from . import drawing, preferences, presets, theme
from .graph import curve_points, is_visible, limit_height, segment_positions
from .operators import INTERPOLATIONS


class Size(NamedTuple):
    """Measurements of the thumbnails, in the units of `drawing.ROW_HEIGHT`.

    Few columns share the width of the panel. Their width is within the limits, and the
    space that is left is at the right, so that they do not change size to fill it.
    """

    columns: int
    min_width: int
    max_width: int
    # Height, in rows of buttons.
    rows: float
    padding_x: float
    padding_y: float
    curve_width: float
    point_radius: float


SIZES = {
    'SMALL': Size(6, 32, 42, 1.6, 7.5, 7.0, 1.5, 1.5),
    'MEDIUM': Size(5, 40, 52, 1.9, 8.5, 8.0, 1.5, 1.6),
    # Wide enough for the names of the default presets.
    'LARGE': Size(4, 52, 64, 2.2, 10.0, 9.0, 1.5, 1.75),
}

# Lengths are in the units of `drawing.ROW_HEIGHT`.
# Approximate distance from the button above the section to the first row of thumbnails.
OFFSET_TOP = 26
# Greatest difference between the expected position of a button and the one that it has.
TOLERANCE = 8
# The same for its height, in pixels, besides an outline that it can share.
HEIGHT_TOLERANCE = 2
# The same for the edges of the columns.
COLUMN_TOLERANCE = 3
# Shorter parts of a button could be the space next to it.
MIN_VISIBLE_HEIGHT = 4
HANDLE_WIDTH = 1
HANDLE_OPACITY = 0.6

# The corners of the bounce are at multiples of 1/11, so they need a multiple of 11 to be
# sharp.
SAMPLES = 88
# Settings of the elastic curve, relative to its segment. Also used by its operator.
ELASTIC_AMPLITUDE = 1.0
ELASTIC_PERIOD = 0.3


class Thumbnail(NamedTuple):
    """Curve to draw, with the handles that define it if it is a Bezier curve."""

    points: list
    handles: tuple = ()


class Cell(NamedTuple):
    """Button of the grid, which applies a preset or an interpolation of Blender."""

    is_interpolation: bool
    # The type of the interpolation, or the index of the preset.
    identifier: str | int
    name: str
    thumbnail: Thumbnail

    def add_button(self, layout, text):
        if self.is_interpolation:
            layout.operator("relative_ease.set_interpolation", text=text).type = self.identifier
        else:
            layout.operator("relative_ease.apply_preset", text=text).index = self.identifier

    def open_menu(self, context):
        if self.is_interpolation:
            presets.open_interpolation_menu(context, self.identifier)
        else:
            presets.open_menu(context, self.identifier)


class Grid(NamedTuple):
    """Buttons that are shown in an area."""

    size: Size
    show_names: bool
    columns: int
    # In layout pixels, or None if the columns take all the width of the panel.
    width: float | None
    # Lists of cells.
    rows: list

    @property
    def names_height(self):
        """Height of the names below each row of thumbnails."""
        return drawing.ROW_HEIGHT if self.show_names else 0


class Limits(NamedTuple):
    """Vertical position of a row."""

    # In the scrollable view.
    bottom: float
    # In pixels, so that it is the same wherever the row is.
    height: int

    def in_region(self, region):
        """Return the lowest and highest pixels in the region."""
        bottom = round(drawing.region_y(region, self.bottom))
        return bottom, bottom + self.height


# Grid of each area, by pointer.
_grids = {}
# Limits of each row, by area pointer.
_limits = {}
# Exact limits of the buttons that have been completely visible, from the bottom of the
# widget, by area pointer. They come with the scale and the shape of their grid.
_measured = {}
# Exact limits of the columns, by area pointer. They come with what they depend on.
_columns = {}
# Area pointer and identifier of the cell under the mouse.
_hovered = None


# Curves


def _expo(x):
    return (1.0 - 2.0 ** (-10.0 * x)) / (1.0 - 2.0**-10.0)


def _elastic(x):
    if x in (0.0, 1.0):
        return x
    # An amplitude like the change of value starts a quarter of a period later.
    phase = (x - ELASTIC_PERIOD / 4.0) * math.tau / ELASTIC_PERIOD
    return ELASTIC_AMPLITUDE * 2.0 ** (-10.0 * x) * math.sin(phase) + 1.0


def _bounce(x):
    for limit, start, height in (
        (1.0, 0.0, 0.0),
        (2.0, 1.5, 0.75),
        (2.5, 2.25, 0.9375),
        (2.75, 2.625, 0.984375),
    ):
        if x <= limit / 2.75:
            return 7.5625 * (x - start / 2.75) ** 2 + height
    return 1.0


def _sample(function):
    return [(index / SAMPLES, function(index / SAMPLES)) for index in range(SAMPLES + 1)]


# Curves of the interpolations of Blender that have a button.
INTERPOLATION_THUMBNAILS = {
    'EXPO_A': Thumbnail(_sample(_expo)),
    'EXPO_B': Thumbnail(_sample(lambda x: 1.0 - _expo(1.0 - x))),
    'ELASTIC': Thumbnail(_sample(_elastic)),
    'BOUNCE': Thumbnail(_sample(_bounce)),
}


def _preset_thumbnail(preset):
    right, left = segment_positions(preset)
    return Thumbnail(curve_points(right, left), (right, left))


# Panel


def begin_panel(context):
    """Forget the grid. Called for the panel header, even if the grid is hidden."""
    _grids.pop(context.area.as_pointer(), None)


def grid_size(content_width, size):
    """Return how many columns fit in a width, and their width if there is space left."""
    width = min(max(content_width / size.columns, size.min_width), size.max_width)
    columns = max(int(content_width / width + 1e-6), 1)
    is_filled = width < size.max_width and columns == size.columns
    return columns, None if is_filled else width


def _cells(context):
    """Return the interpolations of Blender that are shown, followed by the presets."""
    cells = [
        Cell(True, identifier, name, INTERPOLATION_THUMBNAILS[identifier])
        for identifier, name, _description in INTERPOLATIONS
        if preferences.shows_interpolation(context, identifier)
    ]
    cells += [
        Cell(False, index, preset.name, _preset_thumbnail(preset))
        for index, preset in enumerate(presets.shown())
    ]
    return cells


def draw_layout(context, layout, content_width, show_curves=True):
    """Draw the buttons. The width of the panel is needed to know how many fit."""
    cells = _cells(context)
    layout = layout.column(align=True)
    if not show_curves:
        for cell in cells:
            cell.add_button(layout, cell.name)
        return
    size = SIZES[preferences.thumbnail_size(context)]
    show_names = preferences.show_names(context)
    columns, width = grid_size(content_width, size)
    rows = [cells[start : start + columns] for start in range(0, len(cells), columns)]
    for row_cells in rows:
        row = layout.row(align=True)
        if width is not None:
            row.alignment = 'LEFT'
        for index in range(columns):
            col = row.column(align=True)
            if width is not None:
                col.ui_units_x = width / drawing.ROW_HEIGHT
            if index >= len(row_cells):
                col.label(text="")
                continue
            image = col.column(align=True)
            image.scale_y = size.rows
            # Without any text, the tooltip would start with the name of the operator.
            row_cells[index].add_button(image, " ")
            if show_names:
                row_cells[index].add_button(col, row_cells[index].name)
    _grids[context.area.as_pointer()] = Grid(size, show_names, columns, width, rows)


# Drawing


def _expected_limits(grid, view):
    """Yield the approximate limits of each row."""
    row_height = drawing.ROW_HEIGHT * view.scale
    height = grid.size.rows * row_height
    # The values and a button are between the widget and the section.
    top = view.y_min - 2.0 * row_height - OFFSET_TOP * view.scale
    for _row in grid.rows:
        yield top - height, top
        top -= height + grid.names_height * view.scale


def locate(context, region, view):
    """Find the exact limits of the buttons, which are rounded by the layout.

    They are read from the screen, before anything is drawn over them. The buttons that
    are out of the sidebar have the limits that they had when they were visible, or
    approximate ones.
    """
    area = context.area.as_pointer()
    if area not in _grids:
        return
    grid = _grids[area]
    scale = view.scale
    edges = _column_edges(area, grid, view)
    x = (edges[0] + edges[1]) // 2
    pixels = drawing.read_pixels(x, 0, 1, region.height)
    key = (scale, grid.size, grid.show_names, len(grid.rows))
    if area not in _measured or _measured[area][0] != key:
        _measured[area] = (key, {})
    measured = _measured[area][1]
    limits = []
    # What was wrong in a button is also wrong in the ones below.
    correction = 0
    are_columns_located = False
    for row, approximate in enumerate(_expected_limits(grid, view)):
        if row in measured:
            expected = tuple(view.y_min + distance for distance in measured[row])
        else:
            expected = tuple(round(limit) + correction for limit in approximate)
        bottom, top = _find_button(pixels, expected, view.pixel, scale)
        if bottom > 0 and top < len(pixels):
            if (bottom, top) != expected:
                measured[row] = (bottom - view.y_min, top - view.y_min)
            if not are_columns_located:
                are_columns_located = True
                _locate_columns(area, region, grid, view, row, (bottom + top) // 2)
        correction = bottom - round(approximate[0])
        limits.append(Limits(region.view2d.region_to_view(0.0, bottom)[1], top - bottom))
    _limits[area] = limits


def _locate_columns(area, region, grid, view, row, y):
    """Find the exact limits of the columns in a row of the grid, given its center."""
    edges = _approximate_column_edges(grid, view)
    pixels = drawing.read_pixels(0, y, region.width, 1)
    for column in range(len(grid.rows[row])):
        x = (edges[column] + edges[column + 1]) // 2
        if not 0 <= x < region.width:
            return
        edge = round(drawing.color_limits(pixels, x)[1] + view.pixel)
        if abs(edge - edges[column + 1]) > COLUMN_TOLERANCE * view.scale:
            return
        edges[column + 1] = edge
    _columns[area] = (_columns_key(grid, view), edges)


def _columns_key(grid, view):
    return (grid.columns, grid.width, view.scale, view.pixel, view.x_min, view.x_max)


def _column_edges(area, grid, view):
    """Return the horizontal limits of the columns."""
    key, edges = _columns.get(area, (None, None))
    return edges if key == _columns_key(grid, view) else _approximate_column_edges(grid, view)


def _approximate_column_edges(grid, view):
    if grid.width is None:
        width = (view.x_max - view.x_min) / grid.columns
    else:
        # The layout rounds it down.
        width = int(grid.width * view.scale)
    return [round(view.x_min + width * index) for index in range(grid.columns + 1)]


def cell_at(context, view, x, y):
    """Return the cell at a position of the region, or None."""
    area = context.area.as_pointer()
    if area not in _grids or area not in _limits or not 0 <= y < context.region.height:
        return None
    grid = _grids[area]
    edges = _column_edges(area, grid, view)
    column = next((i for i in range(grid.columns) if edges[i] <= x < edges[i + 1]), None)
    if column is None:
        return None
    for cells, row_limits in zip(grid.rows, _limits[area]):
        bottom, top = row_limits.in_region(context.region)
        if bottom - grid.names_height * view.scale <= y < top and column < len(cells):
            return cells[column]
    return None


def set_hovered(context, cell):
    """Highlight the cell under the mouse, if there is one."""
    global _hovered
    hovered = None
    if cell is not None and context.area is not None:
        hovered = (context.area.as_pointer(), cell.identifier)
    if hovered != _hovered:
        _hovered = hovered
        if context.region is not None:
            context.region.tag_redraw()


def hovered_name(context):
    """Return the name of the cell under the mouse, or an empty text."""
    if _hovered is None or _hovered[0] != context.area.as_pointer():
        return ""
    identifier = _hovered[1]
    names = {other: name for other, name, _description in INTERPOLATIONS}
    names.update(enumerate(preset.name for preset in presets.shown()))
    return names.get(identifier, "")


def _find_button(pixels, expected, outline, scale):
    """Return the limits of a button in a column of pixels, given the expected ones.

    If the edge of the region hides one of its limits, the other one is enough, because
    the height of the buttons is known.
    """
    height = expected[1] - expected[0]
    visible_bottom, visible_top = max(expected[0], 0), min(expected[1], len(pixels))
    if visible_bottom >= visible_top:
        return expected
    bottom, top = drawing.color_limits(pixels, (visible_bottom + visible_top - 1) // 2)
    visible_height = top - bottom
    is_bottom_visible, is_top_visible = bottom > 0, top < len(pixels)
    bottom, top = round(bottom - outline), round(top + outline)
    if not is_bottom_visible:
        bottom = top - height
    if not is_top_visible:
        top = bottom + height
    is_found = visible_height >= MIN_VISIBLE_HEIGHT * scale and (
        is_bottom_visible or is_top_visible
    )
    if (
        is_found
        and abs(bottom - expected[0]) <= TOLERANCE * scale
        and abs(top - bottom - height) <= HEIGHT_TOLERANCE + outline
    ):
        return bottom, top
    return expected


def draw(context, region, view, colors):
    """Draw the curves over their buttons."""
    area = context.area.as_pointer()
    if area not in _grids or area not in _limits:
        return
    grid = _grids[area]
    background = drawing.tint(colors["button"], colors["background"])
    radius = theme.roundness(context) * drawing.ROW_HEIGHT * view.scale
    edges = _column_edges(area, grid, view)
    for index, (cells, row_limits) in enumerate(zip(grid.rows, _limits[area])):
        bottom, top = row_limits.in_region(region)
        if top <= 0 or bottom >= region.height or top <= bottom:
            continue
        left, right = edges[0], edges[len(cells)]
        drawing.draw_rect(
            ((left + right) / 2.0, (bottom + top) / 2.0),
            ((right - left) / 2.0, (top - bottom) / 2.0),
            radius,
            background,
            colors["outline"],
            view.pixel,
            _rounded_corners(grid, index),
        )
        # The outline has the color of the panel, and below it there is the shadow that
        # Blender draws under its buttons. Between two dark areas, it looks like a gap.
        first = _first_exposed_column(grid, index)
        if first < len(cells) and drawing.is_same_color(colors["outline"][:3], colors["panel"]):
            left = edges[first]
            corners = _rounded_corners(grid, index)
            drawing.draw_bottom_border(
                ((left + right) / 2.0, (bottom + top) / 2.0),
                ((right - left) / 2.0, (top - bottom) / 2.0),
                radius,
                colors["background"],
                view.pixel,
                corners & ~drawing.BOTTOM_LEFT if first else corners,
            )
        for cell, start, end in zip(cells, edges, edges[1:]):
            # The presets of the user are gray, to tell them from the ones of Blender.
            is_blue = cell.is_interpolation or _hovered == (area, cell.identifier)
            color = colors["preset" if is_blue else "custom_preset"]
            rectangle = (start, bottom, end, top)
            _draw_thumbnail(
                cell.thumbnail, rectangle, grid.size, view.scale, view.pixel, color, colors
            )


def _first_exposed_column(grid, index):
    """Return the first column of a row that has nothing attached below."""
    if grid.show_names:
        return len(grid.rows[index])
    return len(grid.rows[index + 1]) if index + 1 < len(grid.rows) else 0


def _rounded_corners(grid, index):
    """Return the corners of a row that are at the corners of the grid."""
    corners = 0 if index else drawing.TOP
    # The names are attached to the bottom edge.
    if not grid.show_names:
        if index == len(grid.rows) - 1:
            corners += drawing.BOTTOM_LEFT + drawing.BOTTOM_RIGHT
        elif len(grid.rows[index + 1]) < len(grid.rows[index]):
            corners += drawing.BOTTOM_RIGHT
    return corners


def _draw_thumbnail(thumbnail, rectangle, size, scale, pixel, color, colors):
    left, bottom, right, top = rectangle
    # What is too tall for the graph is cut at the edges of the button.
    limits = (bottom + pixel, top - pixel)
    left, right = left + size.padding_x * scale, right - size.padding_x * scale
    bottom, top = bottom + size.padding_y * scale, top - size.padding_y * scale
    heights = [limit_height(y) for _x, y in (*thumbnail.points, *thumbnail.handles)]
    lowest, highest = min(heights), max(heights)

    def to_region(point):
        return (
            left + point[0] * (right - left),
            bottom + (point[1] - lowest) / (highest - lowest) * (top - bottom),
        )

    keyframes = (to_region((0.0, 0.0)), to_region((1.0, 1.0)))
    handles = [to_region(point) for point in thumbnail.handles]
    for ends in zip(keyframes, handles):
        line_color = (*colors["handle"], HANDLE_OPACITY)
        drawing.draw_clipped_line(ends, HANDLE_WIDTH * scale, line_color, *limits)
    points = [to_region(point) for point in thumbnail.points]
    drawing.draw_clipped_line(points, size.curve_width * scale, color, *limits)
    if not handles:
        return
    handles = [to_region(point) for point in thumbnail.handles if is_visible(point)]
    for centers, fill in ((keyframes, color), (handles, (*colors["handle"], 1.0))):
        for center in centers:
            drawing.draw_circle(center, size.point_radius * scale, fill, fill, 0.0)


def register():
    """Nothing to do: the panel draws the buttons."""


def unregister():
    global _hovered
    _hovered = None
    _grids.clear()
    _limits.clear()
    _measured.clear()
    _columns.clear()
