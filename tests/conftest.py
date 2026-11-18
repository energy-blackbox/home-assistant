"""Test setup: load the integration from this repository's custom_components."""

from pathlib import Path

import pytest

import custom_components

# pytest-homeassistant-custom-component ships its own custom_components
# package, which can shadow this repository's folder; make sure ours is on it.
_OURS = str(Path(__file__).parent.parent / "custom_components")
if _OURS not in list(custom_components.__path__):
    custom_components.__path__.insert(0, _OURS)


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield
