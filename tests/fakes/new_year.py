"""NY1: the New Year module, on in a test's `scenario` (it has nothing to connect to, and the
family template doesn't have it)."""

from __future__ import annotations

import pytest


@pytest.fixture
def fake_new_year() -> bool:
    return True
