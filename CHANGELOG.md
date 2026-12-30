# Changelog

## 2.0.0 (2026-12-30)

Relative Ease is now a Blender extension, and requires Blender 4.2 or newer.

### Added

- Interactive handles, which replace the sliders.
- *Bezier Graph*, to edit the easing curve in real time, with overshoots and anticipations.
- Presets with a drawing of their curve, including your own ones.
- *Elastic* and *Bounce*, next to Expo, and *Vector* handles.
- *Keep Ease on Move*, to keep the easing when retiming keyframes.
- Copying and pasting includes the height of the handles and the interpolation.
- Reading works with any number of keyframes and channels.
- The easing of the first, last and only keyframes can be set, read and copied.
- Values can be shown as percentages, or like `cubic-bezier()` in CSS.
- Channels edited from the Dope Sheet are shown for a moment in the Graph Editor.

### Changed

- Expo-A and Expo-B are now called *Expo In*, which arrives softly, and *Expo Out*, which
  starts softly.
- `Alt`-clicking *Set* only reads the easing. It no longer edits the keyframe.
- Pasting on another number of keyframes than copied pastes as many as possible.
- Copying without a selection clears what was copied.

### Fixed

- Vertical handles are no longer sent far away from the curve.
- The left influence works when the previous segment is not Bezier.
- Expo no longer affects the segment after the last selected keyframe.
- Copying seven or more keyframes, and pasting on another number of them, no longer fails.
- Pasting works with automatic handles and very small values.
- Buttons no longer fail when there are no keyframes to edit.
- Editing is fast on F-curves with thousands of keyframes.

## 1.0.4

- Last version released before moving to the Blender Extensions platform.
