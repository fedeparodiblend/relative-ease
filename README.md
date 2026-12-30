# Relative Ease

A Blender add-on to ease keyframes with percentages, and to copy the easing of
some keyframes to others regardless of their timing.

The influence of a handle is its length relative to the distance to the
neighboring keyframe. An influence of 80% feels the same on a 10-frame move as
on a 100-frame one, which makes it easy to keep a consistent style across an
animation.

## Features

- **Interactive handles** to change the influence of the selected keyframes by
  dragging.
- **Bezier Graph** to shape the easing between keyframes in real time, with
  overshoots and anticipations.
- **Copy and paste easing** between keyframes, channels and objects, including
  overshoots and interpolations such as Bounce or Constant. It adapts to the duration and
  the change of value of each segment, so it works between channels with different units.
- **Keep Ease on Move**, an option to keep the easing when retiming keyframes.
- **Handle shapes** in one click: Flat, Vector, Auto Smooth and Auto Clamped.
- **Presets** with a drawing of their curve. Save your own ones and use them in any file.
- **Expo, Elastic and Bounce** in one click:
  - *Expo In* starts fast and arrives softly (Ease Out in Blender).
  - *Expo Out* starts softly and arrives fast (Ease In in Blender).
  - *Elastic* is relative to each segment, so it looks the same with any duration and
    change of value.

## Installation

Relative Ease requires Blender 4.2 or newer. [Build the package](#development), and choose it in
*Edit > Preferences > Get Extensions > Install from Disk*, in the menu at the top right.

## Usage

Open the sidebar (`N`) of the Graph Editor, Dope Sheet or Timeline and go to the
**Relative Ease** tab.

- Click the title of a section to collapse it. *Copy & Paste* and *Settings* are collapsed
  at first.
- Drag the handles of the panel to change the influence of the selected keyframes,
  or type it below. **Set** applies both handles at once.
- `Alt`-click **Set** to read the easing of the selected keyframes without editing
  anything. With one keyframe selected it reads both of its handles, and with two
  it reads the handles between them. With more keyframes or channels, it reads the first
  ones with movement, and tells if the others are different.
- **Copy** takes the handles and the interpolation of the selected keyframes. If there are
  several channels, it takes the first one with movement. Without a selection, it clears
  what was copied.
- **Paste** applies them in order to the selected keyframes of each channel. If there are
  fewer than copied, only the first ones are pasted. If there are more, the last ones are
  not changed. A message tells what was pasted. Keyframes with smooth handles stay smooth,
  even if the segments next to them have other proportions.
- Expo, Elastic and Bounce affect the segments between consecutive selected keyframes.
  With a single keyframe selected, they affect the segment after it.

### Handles and Bezier Graph

The panel has two views. Click the **Bezier Graph** title to switch between them.

- **Handles**: a keyframe between its left and right handles, which are horizontal.
  The motion comes to rest on the keyframe.
- **Bezier Graph**: the movement between two keyframes, from the right handle of the
  first one to the left handle of the second one. It adds a height to each handle.

In both of them, dragging a handle or changing a value edits that handle of the
selected keyframes in real time. Other interpolations, such as Linear, become Bezier.
Clicking **Set** applies both handles at once.

The influences of the first view make the handles horizontal. The ones of the graph move
each handle along the X axis, keeping its height. In both of them, `Alt` keeps
the angle that each handle had. Changing a height keeps the influence of each handle.

The graph then shows the first segment with movement, and the others behind it for a
moment if they differ.

| Action | Handles | Bezier Graph |
| --- | --- | --- |
| Click **Set**, the blue keyframe or the curve | Apply both influences | Apply the curve |
| `Alt`-click any of them | Read the selected keyframes | Read the selected keyframes |
| Drag a handle | Change its influence and make it horizontal | Change its influence and height, snapping to the height of the keyframes |
| `Shift`-drag | Move slowly | Move slowly, without snapping |
| `Alt`-drag (`Option` on macOS) | Change the influence and keep the angle | Change the influence and keep the angle |
| `Cmd`-drag (macOS) or `Ctrl`-drag | Mirror the other handle | Mirror the other handle |
| `Esc` or right-click while dragging | Cancel | Cancel |
| Right-click | | Show the values as percentages or not |
| Double-click a handle | Apply its influence only | Apply that handle only |

`Alt`, `Cmd` and `Ctrl` do the same while dragging the values below. On Windows and
Linux, press `Ctrl` after starting to drag, because `Ctrl`-clicking a value types it.

While `Alt` is held, the blue parts turn gray and **Set** becomes **Read**.

Making a handle horizontal stops the motion on its keyframe. To change the influence
of keyframes that the motion goes through, hold `Alt` to keep their angle. Vertical
handles become horizontal then, as keeping their angle would send them far away.

The graph shapes consecutive selected keyframes between them. A keyframe selected on
its own gets both handles. Heights have no effect between keyframes with the same
value.

### Presets

The blue ones are interpolations of Blender, which have no handles. The amplitude and
period of *Elastic*, and the direction of *Elastic* and *Bounce*, can be changed after
applying them, in the *Adjust Last Operation* panel (`F9`).

The gray ones are Bezier curves, which turn blue under the mouse. Clicking one applies it
to the selected keyframes and shows it in the Bezier Graph. Without a selection, it is only
shown.

- **+** saves the current curve. Its name is the influence of its left and right handles,
  such as `88-66`.
- Right-click a preset to rename, replace, move or delete it.
- Right-click an interpolation of Blender to hide it.
- The menu next to **+** changes the size of the thumbnails, hides their names, and chooses which
  interpolations of Blender are shown. *Elastic* and *Bounce* are hidden at first.
- Small and medium thumbnails have no names. When they are hidden, the name of the preset under
  the mouse is shown next to the title.
- *Restore Defaults*, in the same menu, returns the whole section to how it was at first. It
  deletes your own presets, and asks before doing it.

The drawings are hidden on very narrow panels, where only the buttons are left.

Presets are saved for all your files, in the folder that Blender keeps for the extension.

### Keep Ease on Move

The handles of Blender have a fixed length in frames, so moving a keyframe changes the
influence of its handles and the ones next to it. **Keep Ease on Move** keeps it. It is
enabled by default, and can be disabled in the *Settings* of the panel.

| Action | Shortcut | Editors | What it keeps |
| --- | --- | --- | --- |
| Move | `G` or dragging | All of them | Influence and speed |
| Extend | `E` | All of them | Influence and speed |
| Scale | `S` | Dope Sheet and Timeline | Influence and shape of the curve |
| Time slide | `Shift T` | Dope Sheet and Timeline | Influence and shape of the curve |

- Moving a keyframe keeps the slope of its handles, which is the speed of the motion
  through it. Stretching the time makes everything faster or slower, so the slope changes
  to keep the shape.
- The handles are adapted when the movement is confirmed, not while dragging. Both things
  are undone at once.
- It works with the shortcuts of your keymap, which are only replaced while the option is
  enabled. If you change them, restart Blender, or disable the option and enable it again.
  The menus, duplicating keyframes and scaling in the Graph Editor work as always in
  Blender.
- *Automatic*, *Auto Clamped* and *Vector* handles are still calculated by Blender.
- Nothing runs in the background. The add-on reads the curves when the movement starts, and
  writes them when it ends.

### Settings

They are at the bottom of the panel, and in the add-on preferences (*Edit > Preferences >
Add-ons > Relative Ease*).

- **Keep Ease on Move**: see above.
- **Show Values as Percentages**: see below. It is also in the menu that
  opens by right-clicking the graph.

### Percentages or values from 0 to 1

There are two ways to show the values. Both describe the same easing.

| View | Percentages | From 0 to 1 |
| --- | --- | --- |
| Handles | Influence of the left and right handles: `33% 33%` | The same influences: `0.33 0.33` |
| Bezier Graph | Influence and height of each handle: `33% 0.00 33% 0.00` | X1, Y1, X2 and Y2, like in CSS: `0.33 0.00 0.67 1.00` |

Heights are measured from the keyframe of each handle: 0 is horizontal, and 1 reaches the
value of the other keyframe. Negative heights overshoot, or go back before starting.

Without percentages, the graph has the same four numbers, in the same order, as
`cubic-bezier()` in CSS and the design tools based on it. They are positions in the graph,
so X2 is 0.67 if the influence of the second handle is 0.33. X goes from 0 to 1, and Y goes from -1 to 2 to
allow overshooting.

### Which keyframes are edited

Relative Ease follows the same rule as Blender's own tools: it edits the selected
keyframes that are listed in the editor where you use it.

| Keyframes on | Graph Editor | Dope Sheet |
| --- | --- | --- |
| Locked or linked channels | Not edited | Not edited |
| Hidden objects | Not edited | Not edited |
| Objects or channels excluded by the editor's filters | Not edited | Not edited |
| Channels hidden with the eye icon | Not edited | Edited, as they are still listed |
| Channels that are listed but not selected | Edited | Edited |

By default, both editors filter out the objects that are not selected.

When the Dope Sheet edits a channel that an open Graph Editor is not showing, its
curve is drawn there in orange during the edit. The visibility of the channel does
not change.

## Development

The tests run inside Blender:

```sh
blender --background --factory-startup --python-exit-code 1 --python tests/run_tests.py
```

The drawings of the panel have their own tests, which open a window. They save the
captures in a folder. The screen needs a height of at least 1000 pixels:

```sh
blender --factory-startup --window-geometry 0 0 1200 1000 --python tests/run_ui_tests.py -- --output captures
```

In the debug mode of Blender, *Keep Ease on Move* tells in the status bar how many keyframes
have kept their easing. Start Blender with `--debug`, or run `bpy.app.debug = True` in its
Python console.

To build the package:

```sh
blender --command extension build
```

Bug reports and pull requests are welcome.

## License

GPL-3.0-or-later.

This extension is provided "as is", without warranty of any kind. Use it at your own risk.
See the [license](LICENSE) for details.
