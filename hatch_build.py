"""Hatchling build hook to bake branch/commit version metadata into built artifacts."""

from __future__ import annotations

from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from typing import Any

from hatchling.builders.hooks.plugin.interface import BuildHookInterface


class VersionBakeBuildHook(BuildHookInterface):
    """Writes src/wardendb/_build_info.py so wheels/Docker know commit ID without .git."""

    PLUGIN_NAME = "custom"

    def initialize(self, version: str, build_data: dict[str, Any]) -> None:
        root = Path(self.root)
        version_mod_path = root / "src" / "wardendb" / "version.py"
        spec = spec_from_file_location("wardendb_build_version", version_mod_path)
        if spec is None or spec.loader is None:
            raise RuntimeError(f"Cannot load {version_mod_path}")
        module = module_from_spec(spec)
        spec.loader.exec_module(module)

        info = module.resolve_version_info(root=root)
        target = root / "src" / "wardendb" / "_build_info.py"
        payload = info.to_dict()
        target.write_text(
            '"""Auto-generated at build time by hatch_build.py. Do not commit."""\n\n'
            f"BUILD_INFO = {payload!r}\n",
            encoding="utf-8",
        )
        force_include = build_data.setdefault("force_include", {})
        force_include[str(target)] = "wardendb/_build_info.py"
