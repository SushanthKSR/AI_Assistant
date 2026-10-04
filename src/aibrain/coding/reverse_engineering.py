from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

from ..feature_choices import FeatureChoiceStore
from ..security import safe_path
from .executor import CommandRunner
from .policy import CommandRequest
from .sessions import WorkspaceTrust


class ReverseEngineeringTargetKind(StrEnum):
    AUTO = "auto"
    JAVASCRIPT_APPLICATION = "javascript_application"
    BINARY = "binary"


class ReverseEngineeringError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class ReaStatus:
    available: bool
    executable: str = ""

    def as_dict(self) -> dict[str, object]:
        return {"adapter": "rea", "available": self.available, "executable": self.executable}


class ReaAdapter:
    """Consent-gated adapter for Morluto REA's JSON CLI surface."""

    def __init__(
        self,
        runner: CommandRunner,
        feature_choices: FeatureChoiceStore,
        allowed_roots: list[Path],
        *,
        executable: str | None = None,
    ):
        self._runner = runner
        self._feature_choices = feature_choices
        self._allowed_roots = [root.resolve() for root in allowed_roots]
        self._configured_executable = executable

    def status(self) -> ReaStatus:
        executable = self._configured_executable or shutil.which("rea") or ""
        return ReaStatus(bool(executable), executable)

    def build_request(
        self,
        target: str | Path,
        kind: ReverseEngineeringTargetKind = ReverseEngineeringTargetKind.AUTO,
    ) -> CommandRequest:
        status = self.status()
        if not status.available:
            raise ReverseEngineeringError("REA is not installed or is not available on PATH")
        resolved_target = safe_path(target, self._allowed_roots)
        if not resolved_target.exists():
            raise FileNotFoundError(resolved_target)
        resolved_kind = ReverseEngineeringTargetKind(kind)
        operation = (
            "analyze-javascript-application"
            if resolved_kind == ReverseEngineeringTargetKind.JAVASCRIPT_APPLICATION
            else "analyze"
        )
        cwd = resolved_target if resolved_target.is_dir() else resolved_target.parent
        return CommandRequest(
            (status.executable, operation, str(resolved_target), "--json"),
            cwd,
            WorkspaceTrust.UNTRUSTED,
        )

    @staticmethod
    def parse_result(output: str) -> dict[str, Any]:
        try:
            result = json.loads(output)
        except json.JSONDecodeError as exc:
            raise ReverseEngineeringError("REA returned invalid JSON") from exc
        if not isinstance(result, dict):
            raise ReverseEngineeringError("REA returned an unexpected JSON document")
        return result

    async def analyze(
        self,
        target: str | Path,
        kind: ReverseEngineeringTargetKind = ReverseEngineeringTargetKind.AUTO,
        *,
        approved: bool = False,
    ) -> dict[str, Any]:
        request = self.build_request(target, kind)
        self._feature_choices.require_enabled("coding.reverse_engineering", workspace=request.cwd)
        result = await self._runner.run(request, approved=approved)
        if result.exit_code:
            detail = (result.stderr or result.stdout).strip()
            raise ReverseEngineeringError(detail[:1_000] or f"REA exited with status {result.exit_code}")
        return self.parse_result(result.stdout)
