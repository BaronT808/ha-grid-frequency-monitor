"""Load the pure modules without importing Home Assistant."""

import importlib.util
from pathlib import Path
import sys
import types

PKG = "custom_components.grid_frequency"
ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "grid_frequency"

for name, path in (("custom_components", ROOT.parent), (PKG, ROOT)):
    if name not in sys.modules:
        module = types.ModuleType(name)
        module.__path__ = [str(path)]
        sys.modules[name] = module

for sub in ("const", "logic", "messages", "stats"):
    full = f"{PKG}.{sub}"
    if full not in sys.modules:
        spec = importlib.util.spec_from_file_location(full, ROOT / f"{sub}.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[full] = module
        spec.loader.exec_module(module)
