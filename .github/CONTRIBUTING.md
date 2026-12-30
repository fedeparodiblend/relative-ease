# Contributing

Bug reports and pull requests are welcome. The tests run inside Blender:

```sh
blender --background --factory-startup --python-exit-code 1 --python tests/run_tests.py
```

The drawings of the panel have their own tests, which open a window and save captures:

```sh
blender --factory-startup --enable-event-simulate --window-geometry 0 0 1200 1000 --python tests/run_ui_tests.py -- --output captures
```
