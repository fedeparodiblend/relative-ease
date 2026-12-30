# Relative Ease manual

The **influence** of a handle is its length, relative to the distance to the neighboring
keyframe. Its **height** is relative to the change of value: 0 is horizontal, and 1 reaches
the value of the other keyframe.

## Handles and Bezier Graph

Click the **Bezier Graph** title to switch between both views:

- **Handles**: a keyframe with its left and right handles, which are horizontal.
- **Bezier Graph**: the curve between two keyframes, where handles also have a height.

| Action | Result |
| --- | --- |
| Drag a handle | Edit that side of the selected keyframes |
| `Alt`-drag (`Option` on macOS) | Keep the angle |
| `Ctrl`-drag (`Cmd` on macOS) | Mirror the other handle |
| `Shift`-drag | Move slowly, without snapping |
| `Esc` or right-click while dragging | Cancel |
| Double-click a handle | Apply that side only |
| Click **Set**, the curve or the blue keyframe | Apply both sides |
| `Alt`-click any of them | Read the easing of the selected keyframes |

- `Alt` and `Ctrl` also work while dragging the values. On Windows and Linux, press `Ctrl`
  after starting to drag.
- Handles taller than the graph are cut at its edge. They can be dragged back from there.
- The first and last keyframes are eased as if the motion continued beyond them. A channel
  with a single keyframe uses a distance of 30 frames.

## Presets

The blue ones are interpolations of Blender, and the gray ones are Bezier curves.

- **+** saves the current curve, for all your files.
- Right-click a preset to rename, replace, move, delete or hide it.
- The menu next to **+** has the size of the thumbnails, their names, and the
  interpolations that are shown. *Elastic* and *Bounce* are hidden at first, and have more
  options in *Adjust Last Operation* (`F9`).

*Expo In* arrives softly and *Expo Out* starts softly, like in other animation software.
Blender calls them the other way around.

## Copy and paste

It includes handles and interpolations, and adapts to the duration and the change of value
of each segment. Keyframes are pasted in order on each channel. Copying without a selection
clears what was copied.

## Keep Ease on Move

The handles of Blender have a fixed length, so moving a keyframe changes its easing. This
option keeps it when moving (`G`) or extending (`E`) keyframes, and when scaling (`S`) or
time sliding (`Shift T`) them in the Dope Sheet and Timeline. The handles are adapted at the
end of the movement.

## Percentages or values from 0 to 1

If *Show Values as Percentages* is disabled, the graph has the same four numbers as
`cubic-bezier()` in CSS.

## Which keyframes are edited

The selected ones that are listed in the editor, like with the tools of Blender. Locked and
linked channels are never edited.
