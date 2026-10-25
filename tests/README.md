# Tests

Pytest suites use the `test_*.py` naming convention and are discovered by:

```bash
python -m pytest -q tests
```

Executable smoke scripts use the `*_test.py` naming convention and are not
collected by pytest. Run them directly, after activating the project
environment and configuring any required model or job paths.

This split keeps model-loading, server-startup and integration smoke scripts
from being misread as pytest functions.
