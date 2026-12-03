"""Tests for the blueprint installer (file logic only)."""

import importlib.util
from pathlib import Path
import sys
import types

import yaml

ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "grid_frequency"

# Minimal stand-in for homeassistant.core, only the name is imported.
ha = sys.modules.setdefault("homeassistant", types.ModuleType("homeassistant"))
core = types.ModuleType("homeassistant.core")
core.HomeAssistant = object
sys.modules.setdefault("homeassistant.core", core)

spec = importlib.util.spec_from_file_location(
    "custom_components.grid_frequency.blueprint_installer",
    ROOT / "blueprint_installer.py",
)
installer = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = installer
spec.loader.exec_module(installer)


def test_install_update_and_respect_user_copy(tmp_path):
    assert installer._install(tmp_path) == []
    target = tmp_path / "blueprints/automation/grid_frequency/grid_frequency_alert.yaml"
    assert target.read_text(encoding="utf-8").startswith(installer.MANAGED_MARKER)

    # Unchanged: nothing to do
    assert installer._install(tmp_path) == []

    # Old managed version gets updated
    target.write_text(installer.MANAGED_MARKER + "\nold", encoding="utf-8")
    assert installer._install(tmp_path) == ["grid_frequency_alert.yaml"]

    # A user's own version is left alone
    target.write_text("blueprint: mine", encoding="utf-8")
    installer._install(tmp_path)
    assert target.read_text(encoding="utf-8") == "blueprint: mine"


def test_bundled_blueprint_is_valid_yaml():
    class Loader(yaml.SafeLoader):
        pass

    Loader.add_constructor("!input", lambda loader, node: loader.construct_scalar(node))
    data = yaml.load(
        (ROOT / "blueprints/grid_frequency_alert.yaml").read_text(encoding="utf-8"),
        Loader=Loader,
    )
    assert data["blueprint"]["domain"] == "automation"
    assert {t["event_type"] for t in data["triggers"]} == {
        "grid_frequency_status_changed",
        "grid_frequency_local_mismatch",
    }
