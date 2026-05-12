"""YAML loaders for case files and rubrics."""

from __future__ import annotations

from pathlib import Path

import yaml

from aeval.schema import CasesFile, RubricsFile


def load_cases(path: Path | str) -> CasesFile:
    path = Path(path)
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return CasesFile.model_validate(data)


def load_rubrics(path: Path | str) -> RubricsFile:
    path = Path(path)
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return RubricsFile.model_validate(data)
