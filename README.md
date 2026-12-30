# Relative Ease

A Blender add-on to ease keyframes with percentages, and to copy the easing of some
keyframes to others, whatever their timing.

An influence of 80% feels the same on a 10-frame move as on a 100-frame one, which makes
it easy to keep a consistent style across an animation.

<p>
  <img src="docs/images/bezier-graph.png" width="49%" alt="Panel with the Bezier Graph">
  <img src="docs/images/handles.png" width="49%" alt="Panel with the handles and the presets">
</p>

## Features

- **Interactive handles** to change the influence of the selected keyframes by dragging.
- **Bezier Graph** to shape the easing in real time, with overshoots and anticipations.
- **Copy and paste easing** between keyframes, channels and objects.
- **Presets**: Expo, Elastic, Bounce and your own curves.
- **Handle shapes** in one click: Flat, Vector, Auto Smooth and Auto Clamped.
- **Keep Ease on Move** to retime keyframes without losing their easing.

## Usage

Download the zip file of the
[latest release](https://github.com/fedeparodiblend/relative-ease/releases/latest) and
install it in Blender 4.2 or newer.

The panel is in the sidebar (`N`) of the Graph Editor, Dope Sheet and Timeline. Select some
keyframes and drag the handles, or click a preset. The [manual](docs/manual.md) has all the
shortcuts and options.

## License

GPL-3.0-or-later.

This extension is provided "as is", without warranty of any kind. Use it at your own risk.
See the [license](LICENSE) for details.
