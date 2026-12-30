# SPDX-FileCopyrightText: 2023-2026 Fede Parodi
# SPDX-License-Identifier: GPL-3.0-or-later

"""Shapes, colors and measurements shared by the drawings of the sidebar."""

import math

import gpu
from gpu_extras.batch import batch_for_shader

from . import theme

# Lengths are in twentieths of the height of a button, which are pixels for an
# interface scale of 1.
ROW_HEIGHT = 20

RECT_VERTEX_SHADER = """
void main()
{
  local = pos - rect.xy;
  gl_Position = ModelViewProjectionMatrix * vec4(pos, 0.0, 1.0);
}
"""

# Signed distance to a rounded rectangle, which gives exact antialiasing.
RECT_FRAGMENT_SHADER = """
void main()
{
  int corner_bit = (local.x > 0.0 ? 2 : 1) * (local.y > 0.0 ? 1 : 4);
  float radius = (int(shape.y + 0.5) & corner_bit) != 0 ? shape.x : 0.0;
  vec2 corner = abs(local) - rect.zw + radius;
  float distance = length(max(corner, 0.0)) + min(max(corner.x, corner.y), 0.0) - radius;
  float inside = clamp(0.5 - distance, 0.0, 1.0);
  float fill = clamp(0.5 - (distance + shape.z), 0.0, 1.0);
  fragColor = mix(borderColor, fillColor, fill);
  fragColor.a *= inside;
  // Leave only the part of the border that is closer to the bottom than to the sides.
  if (shape.w > 0.5 && (local.y > 0.0 || corner.y < corner.x)) {
    fragColor.a = 0.0;
  }
}
"""

# Corners of a rectangle that are rounded, which can be added.
TOP_LEFT, TOP_RIGHT, BOTTOM_LEFT, BOTTOM_RIGHT = 1, 2, 4, 8
TOP = TOP_LEFT + TOP_RIGHT
ALL_CORNERS = TOP + BOTTOM_LEFT + BOTTOM_RIGHT

LINE_VERTEX_SHADER = """
void main()
{
  fromLine = offset;
  gl_Position = ModelViewProjectionMatrix * vec4(pos, 0.0, 1.0);
}
"""

# Distance to the line, whose ends are round.
LINE_FRAGMENT_SHADER = """
void main()
{
  fragColor = color;
  fragColor.a *= clamp(radius + 0.5 - length(fromLine), 0.0, 1.0);
}
"""

# Cosine of the sharpest turn that is drawn without a round corner.
SHARP_TURN = 0.7

_rect_shader = None
_line_shader = None


def region_y(region, y):
    """Return the height in the region of a height of its scrollable view.

    The function of Blender returns whole numbers, rounded down. A height that is read
    from the screen could come back one pixel lower, depending on the scroll.
    """
    view = region.view2d
    start = view.region_to_view(0.0, 0.0)[1]
    unit = (view.region_to_view(0.0, 1000.0)[1] - start) / 1000.0
    return (y - start) / unit


def snap_to_pixels(position, width):
    """Move the center of a straight line so that its edges are between pixels.

    Otherwise a line of one pixel is blurred over two.
    """
    offset = 0.5 if round(width) % 2 else 0.0
    return math.floor(position - offset + 0.5) + offset


def pixel_scale(context, region):
    """Return the size of a layout pixel, with the zoom of the sidebar."""
    view = region.view2d
    zoom = (
        view.view_to_region(1000.0, 0.0, clip=False)[0]
        - view.view_to_region(0.0, 0.0, clip=False)[0]
    ) / 1000.0
    # The view can be one pixel wider than the region without being zoomed.
    if abs(zoom - 1.0) < 0.01:
        zoom = 1.0
    return theme.unit_size(context) / ROW_HEIGHT * zoom


def read_pixels(x, y, width, height):
    """Return the colors of a rectangle of the region that is being drawn."""
    region_x, region_y, _width, _height = gpu.state.viewport_get()
    pixels = gpu.state.active_framebuffer_get().read_color(
        region_x + x, region_y + y, width, height, 4, 0, 'FLOAT'
    )
    pixels.dimensions = width * height * 4
    values = list(pixels)
    return list(zip(values[0::4], values[1::4], values[2::4]))


def is_same_color(color, other):
    return all(abs(a - b) < 0.01 for a, b in zip(color, other))


def color_limits(pixels, index):
    """Return the start and the end of the area without lines around a pixel of a list.

    Neighbors are compared because buttons can have a gradient.
    """
    start, end = index, index + 1
    while start > 0 and is_same_color(pixels[start - 1], pixels[start]):
        start -= 1
    while end < len(pixels) and is_same_color(pixels[end], pixels[end - 1]):
        end += 1
    return start, end


def shade(color, amount):
    return tuple(min(max(channel + amount, 0.0), 1.0) for channel in color)


def veil(panel, button, text):
    """Return a translucent color that turns the panel into a button.

    It is drawn over the values, so it has to leave the color of the text as it is.
    That is not possible if the button is on the other side of the panel than the
    text, in which case it is transparent.
    """
    contrast = sum(text) - sum(panel)
    opacity = (sum(button) - sum(panel)) / contrast if contrast else 0.0
    if not 0.01 < opacity < 1.0:
        return (0.0, 0.0, 0.0, 0.0)
    color = [
        min(max((a - b * (1.0 - opacity)) / opacity, 0.0), 1.0) for a, b in zip(button, panel)
    ]
    return (*color, opacity)


def mix(color, other, factor):
    return tuple(a + (b - a) * factor for a, b in zip(color, other))


def tint(color, target):
    """Return the most transparent color that turns a color into another one.

    What is drawn below, such as a highlighted button, is visible through it.
    """
    opacity = 0.0
    for start, end in zip(color[:3], target[:3]):
        limit = 1.0 if end > start else 0.0
        if start != limit:
            opacity = max(opacity, (end - start) / (limit - start))
    if opacity <= 0.0:
        return (0.0, 0.0, 0.0, 0.0)
    channels = [(b - a * (1.0 - opacity)) / opacity for a, b in zip(color[:3], target[:3])]
    return (*(min(max(channel, 0.0), 1.0) for channel in channels), opacity)


def _get_rect_shader():
    global _rect_shader
    if _rect_shader is None:
        interface = gpu.types.GPUStageInterfaceInfo("relative_ease_rect")
        interface.smooth('VEC2', "local")
        info = gpu.types.GPUShaderCreateInfo()
        info.push_constant('MAT4', "ModelViewProjectionMatrix")
        info.push_constant('VEC4', "rect")
        info.push_constant('VEC4', "fillColor")
        info.push_constant('VEC4', "borderColor")
        # The radius of the corners, which of them are rounded, the width of the border, and
        # whether only its bottom is drawn. They are together because more constants would
        # exceed the size that every GPU supports.
        info.push_constant('VEC4', "shape")
        info.vertex_in(0, 'VEC2', "pos")
        info.vertex_out(interface)
        info.fragment_out(0, 'VEC4', "fragColor")
        info.vertex_source(RECT_VERTEX_SHADER)
        info.fragment_source(RECT_FRAGMENT_SHADER)
        _rect_shader = gpu.shader.create_from_info(info)
    return _rect_shader


def draw_rect(
    center,
    half_size,
    radius,
    fill,
    border,
    border_width,
    corners=ALL_CORNERS,
    only_bottom=False,
):
    """Draw a rectangle with some of its corners rounded, or only its bottom border."""
    x, y = center
    width, height = half_size[0] + 1.0, half_size[1] + 1.0
    positions = [(x - width, y - height), (x + width, y - height)]
    positions += [(x - width, y + height), (x + width, y + height)]
    shader = _get_rect_shader()
    batch = batch_for_shader(shader, 'TRI_STRIP', {"pos": positions})
    shader.bind()
    shader.uniform_float(
        "ModelViewProjectionMatrix",
        gpu.matrix.get_projection_matrix() @ gpu.matrix.get_model_view_matrix(),
    )
    shader.uniform_float("rect", (x, y, *half_size))
    shader.uniform_float("fillColor", fill)
    shader.uniform_float("borderColor", border)
    shader.uniform_float("shape", (radius, corners, border_width, float(only_bottom)))
    batch.draw(shader)


def draw_bottom_border(center, half_size, radius, color, border_width, corners):
    """Draw the bottom border of a rectangle that is already drawn."""
    fill = (*color[:3], 0.0)
    draw_rect(center, half_size, radius, fill, color, border_width, corners, only_bottom=True)


def draw_circle(center, radius, fill, border, border_width):
    draw_rect(center, (radius, radius), radius, fill, border, border_width)


def _get_line_shader():
    global _line_shader
    if _line_shader is None:
        interface = gpu.types.GPUStageInterfaceInfo("relative_ease_line")
        interface.smooth('VEC2', "fromLine")
        info = gpu.types.GPUShaderCreateInfo()
        info.push_constant('MAT4', "ModelViewProjectionMatrix")
        info.push_constant('VEC4', "color")
        info.push_constant('FLOAT', "radius")
        info.vertex_in(0, 'VEC2', "pos")
        info.vertex_in(1, 'VEC2', "offset")
        info.vertex_out(interface)
        info.fragment_out(0, 'VEC4', "fragColor")
        info.vertex_source(LINE_VERTEX_SHADER)
        info.fragment_source(LINE_FRAGMENT_SHADER)
        _line_shader = gpu.shader.create_from_info(info)
    return _line_shader


def line_strips(points):
    """Split a line at its sharp corners.

    Returns lists of (point, normal), where the normals are longer at the turns to keep
    the width of the line.
    """
    corners = [points[0]]
    corners += [end for start, end in zip(points, points[1:]) if math.dist(start, end) > 1e-3]
    if len(corners) < 2:
        return []
    normals = []
    for (x1, y1), (x2, y2) in zip(corners, corners[1:]):
        length = math.dist((x1, y1), (x2, y2))
        normals.append(((y1 - y2) / length, (x2 - x1) / length))
    strips = [[(corners[0], normals[0])]]
    for point, before, after in zip(corners[1:], normals, normals[1:]):
        cosine = before[0] * after[0] + before[1] * after[1]
        if cosine < SHARP_TURN:
            strips[-1].append((point, before))
            strips.append([(point, after)])
        else:
            scale = 1.0 / (1.0 + cosine)
            normal = ((before[0] + after[0]) * scale, (before[1] + after[1]) * scale)
            strips[-1].append((point, normal))
    strips[-1].append((corners[-1], normals[-1]))
    return strips


def draw_line(points, width, color):
    """Draw a line with round ends.

    The lines of Blender are made of separate segments, whose smooth edges leave marks
    where they meet. This one is a single shape.
    """
    radius = width / 2.0
    # Leave space for the smooth edge.
    extent = radius + 1.0
    positions, offsets, triangles = [], [], []
    for strip in line_strips(points):
        first = len(positions)
        (start, start_normal), (end, end_normal) = strip[0], strip[-1]
        # The direction of the line is its normal turned clockwise.
        before = (start[0] - start_normal[1] * extent, start[1] + start_normal[0] * extent)
        after = (end[0] + end_normal[1] * extent, end[1] - end_normal[0] * extent)
        rows = [(before, start_normal, extent)]
        rows += [(point, normal, 0.0) for point, normal in strip]
        rows.append((after, end_normal, extent))
        for (x, y), (normal_x, normal_y), distance in rows:
            normal_x, normal_y = normal_x * extent, normal_y * extent
            positions += ((x + normal_x, y + normal_y), (x - normal_x, y - normal_y))
            offsets += ((distance, extent), (distance, -extent))
        for index in range(first, len(positions) - 2, 2):
            triangles.append((index, index + 1, index + 2))
            triangles.append((index + 1, index + 3, index + 2))
    if not triangles:
        return
    shader = _get_line_shader()
    batch = batch_for_shader(
        shader, 'TRIS', {"pos": positions, "offset": offsets}, indices=triangles
    )
    shader.bind()
    shader.uniform_float(
        "ModelViewProjectionMatrix",
        gpu.matrix.get_projection_matrix() @ gpu.matrix.get_model_view_matrix(),
    )
    shader.uniform_float("color", color)
    shader.uniform_float("radius", radius)
    batch.draw(shader)


def clip_line(points, bottom, top):
    """Return the parts of a line that are between two heights, as lists of points."""
    parts = []
    for start, end in zip(points, points[1:]):
        change = end[1] - start[1]
        if change:
            limits = sorted(((bottom - start[1]) / change, (top - start[1]) / change))
            first, last = max(limits[0], 0.0), min(limits[1], 1.0)
        else:
            first, last = (0.0, 1.0) if bottom <= start[1] <= top else (0.0, 0.0)
        if first >= last:
            continue
        ends = [
            point if factor == limit else tuple(a + factor * (b - a) for a, b in zip(start, end))
            for factor, limit, point in ((first, 0.0, start), (last, 1.0, end))
        ]
        if parts and parts[-1][-1] == ends[0]:
            parts[-1].append(ends[1])
        else:
            parts.append(ends)
    return parts


def draw_clipped_line(points, width, color, bottom, top):
    """Draw the parts of a line that are between two heights, including its width."""
    for part in clip_line(points, bottom + width / 2.0, top - width / 2.0):
        draw_line(part, width, color)


def register():
    """Nothing to do: the shaders are created when they are needed."""


def unregister():
    global _line_shader, _rect_shader
    _line_shader = _rect_shader = None
