# Changelog

## 2.0.0 (unreleased)

### Added

- The influence is edited with a drawing of a keyframe and its two handles, which
  replaces the sliders. Drag the handles, or type their influence below. The handles
  become horizontal, unless `Alt` (`Option` on macOS) is held.
- *Bezier Graph*, an expanded view with the easing curve between two keyframes.
  Changing a handle edits the selected keyframes in real time, including its height,
  which can overshoot. Clicking the curve applies both handles. Each value below moves
  the handles along one axis only.
- In the graph, handles snap to the height of the keyframes. In both views, `Alt`
  keeps their angle, `Shift` gives precision and `Esc` cancels.
- Double-clicking a handle applies that handle only.
- Dragging a handle with `Cmd` (macOS) or `Ctrl` (Windows and Linux) mirrors the other
  one. The keys that mirror and keep the angle also work while dragging the values.
- If the selected keyframes have different curves, the graph shows the first one when
  its values change, and the others behind it for a moment.
- Copying and pasting easing includes the height of the handles, so overshoots and
  anticipations are kept. It is relative to the change of value, so it works between
  channels with different units and ranges, such as meters, rotations and factors.
- Copying and pasting includes the interpolation, such as Bounce or Constant, with its
  settings. The ones of Elastic are relative to each segment.
- The influences can go from 0 to 1 instead of being percentages. The values of the Bezier
  Graph are then the four numbers of `cubic-bezier()` in CSS.
- While `Alt` is held, *Set* becomes *Read* and the blue parts of the drawing turn
  gray. Clicking them reads the easing of the selected keyframes.
- Both views follow the colors and the rounded corners of the theme.
- `Alt`-clicking *Set* with two keyframes selected reads the easing between them:
  the right handle of the first one and the left handle of the second one.
- `Alt`-clicking *Set* works with any number of keyframes and channels. It reads the
  first ones with movement, ignoring the channels that are keyed without being
  animated, and tells if the others are different.
- Channels edited from the Dope Sheet are drawn for a moment on the Graph Editors
  that are not showing them, without changing their visibility.
- *Vector* handles, for straight lines.
- Presets with a drawing of their curve. The current curve can be saved as a preset, which
  is available in every file and can be renamed, replaced, moved and deleted. Their
  thumbnails have three sizes. The large ones have their names below, which can be hidden.
- *Elastic* and *Bounce*, next to Expo. The amplitude and period of Elastic are relative
  to each segment.
- Expo, Elastic and Bounce can be shown or hidden one by one from the menu of the presets.
  Elastic and Bounce are hidden at first.
- The panel is divided into sections that can be collapsed: *Presets*, *Handles*,
  *Copy & Paste* and *Settings*.
- *Keep Ease on Move*, an option to keep the influence of the handles when moving keyframes
  with the shortcuts of Blender, and when scaling them in the Dope Sheet and Timeline.
- A message explains when the selected keyframes are on locked or linked channels.

### Changed

- Expo-A and Expo-B are now called *Expo In*, which arrives softly, and *Expo Out*, which
  starts softly. Blender calls them the other way around, as their descriptions tell.
- Relative Ease is now a Blender extension and requires Blender 4.2 or newer.
- The code is split into modules and covered by automated tests, which also check the
  drawings on Windows and Linux with Vulkan and OpenGL.
- `Alt`-clicking *Set* only reads the influences; it no longer edits the keyframe.
- Pasting on another number of keyframes than copied pastes as many as possible, and tells
  which ones were not pasted or changed.
- If several channels are selected, copying ignores the ones without movement.
- Copying without a selection clears what was copied.
- Copying easing reports the result in the status bar instead of a pop-up.
- The number of copied keyframes is only shown after copying.
- The copied easing is kept when opening another file.
- The panel is hidden in the Dope Sheet modes that have no F-curves: Grease
  Pencil, Mask and Cache File.

### Fixed

- Changing the influence of a vertical handle no longer sends it far away from the
  curve.
- The left influence now works when the previous segment is not Bézier, such as
  Linear or Expo. Holds (Constant) are kept unless their keyframe is selected.
- Changing an influence only changes the interpolation of its own segment.
- Expo no longer affects the segment after the last selected keyframe.
- Every action can be undone on its own.
- Auto Smooth, Auto Clamped and Expo no longer fail when all the
  channels are locked or hidden.
- Copying the easing of seven or more keyframes no longer fails.
- Pasting onto the wrong number of keyframes no longer edits some channels.
- Pasting onto keyframes with an automatic left handle keeps the pasted influence.
- Pasting the easing of channels with very small values no longer flattens it.
- Vector handles keep the influence that they are given.
- Selecting only a handle no longer changes the selection or moves the handle.
- Buttons are disabled where there are no keyframes to edit, instead of failing.
- Disabling the add-on removes all of its properties.
- Changing the influence is fast on F-curves with thousands of keyframes.

## 1.0.4

- Last version released before moving to the Blender Extensions platform.
