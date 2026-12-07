"""Fixtures for tests that run inside a real Home Assistant instance.

These tests need ``pytest-homeassistant-custom-component`` and are kept
apart from ``tests/``, which loads the pure modules without Home Assistant.
"""

from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

pytest_plugins = "pytest_homeassistant_custom_component"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Allow loading custom_components/grid_frequency."""
    return
