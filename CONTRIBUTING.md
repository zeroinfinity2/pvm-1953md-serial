# Contributing

Use Python 3.11 or later. Run the offline suite from an isolated environment.

```sh
python -m pip install -e .
python -m unittest discover -s tests -v
python -m pip install build twine
python -m build
python -m twine check dist/*
```

The tests require no serial device or connected monitor. Keep observed packets distinguishable from generated test data. Associate each protocol change with a production unit test or simulator test and link new hardware findings in the [evidence index](research/evidence-index.md).

For hardware evidence, record the exact monitor model, adapter and cable type, serial configuration, remote mode, input and signal type, before and after bytes, physical observations and restoration outcome. Sanitize machine paths, unit or adapter identifiers and operator information. Preserve successful, ambiguous and failed runs. Avoid combining multiple independent variables in a single experiment.

The historical scripts are research artifacts. Review their behavior before connecting hardware. See the [hardware safety guidance](docs/hardware-setup.md).
