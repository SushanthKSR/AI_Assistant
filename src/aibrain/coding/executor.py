from __future__ import annotations

import asyncio
import os
from dataclasses import dataclass
from time import monotonic

from ..feature_choices import FeatureChoiceStore
from .policy import CommandDecision, CommandPolicy, CommandRequest, PolicyVerdict


class CommandRejectedError(PermissionError):
    pass


class CommandApprovalRequiredError(PermissionError):
    pass


@dataclass(frozen=True, slots=True)
class CommandResult:
    argv: tuple[str, ...]
    exit_code: int
    stdout: str
    stderr: str
    duration_ms: float
    truncated: bool
    policy: CommandDecision


class CommandRunner:
    """Run policy-approved argument arrays without invoking a system shell."""

    def __init__(
        self,
        policy: CommandPolicy,
        feature_choices: FeatureChoiceStore,
        *,
        timeout_seconds: float = 120,
        max_output_bytes: int = 1_000_000,
    ):
        if timeout_seconds <= 0:
            raise ValueError("Command timeout must be positive")
        if max_output_bytes < 1_024:
            raise ValueError("Command output limit must be at least 1024 bytes")
        self._policy = policy
        self._feature_choices = feature_choices
        self._timeout_seconds = timeout_seconds
        self._max_output_bytes = max_output_bytes

    @staticmethod
    def _environment() -> dict[str, str]:
        """Pass only process-discovery and locale settings, never API credentials."""
        allowed = {
            "COMSPEC",
            "LANG",
            "LC_ALL",
            "PATH",
            "PATHEXT",
            "SYSTEMDRIVE",
            "SYSTEMROOT",
            "TEMP",
            "TMP",
            "TMPDIR",
            "WINDIR",
        }
        return {name: value for name, value in os.environ.items() if name.upper() in allowed}

    async def _read_stream(self, stream: asyncio.StreamReader) -> tuple[bytes, bool]:
        chunks: list[bytes] = []
        retained = 0
        truncated = False
        while chunk := await stream.read(65_536):
            remaining = self._max_output_bytes - retained
            if remaining > 0:
                chunks.append(chunk[:remaining])
                retained += min(len(chunk), remaining)
            if len(chunk) > remaining:
                truncated = True
        return b"".join(chunks), truncated

    @staticmethod
    async def _stop(process: asyncio.subprocess.Process) -> None:
        if process.returncode is not None:
            return
        process.terminate()
        try:
            await asyncio.wait_for(process.wait(), timeout=2)
        except TimeoutError:
            process.kill()
            await process.wait()

    async def run(self, request: CommandRequest, *, approved: bool = False) -> CommandResult:
        decision = self._policy.assess(request)
        if decision.feature_id:
            self._feature_choices.require_enabled(decision.feature_id, workspace=request.cwd)
        if decision.verdict == PolicyVerdict.DENY:
            raise CommandRejectedError(decision.reason)
        if decision.verdict == PolicyVerdict.REQUIRE_APPROVAL and not approved:
            raise CommandApprovalRequiredError(decision.reason)

        started = monotonic()
        cwd = self._policy.resolve_cwd(request.cwd)
        process = await asyncio.create_subprocess_exec(
            *request.argv,
            cwd=cwd,
            env=self._environment(),
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        assert process.stdout is not None
        assert process.stderr is not None
        stdout_task = asyncio.create_task(self._read_stream(process.stdout))
        stderr_task = asyncio.create_task(self._read_stream(process.stderr))
        try:
            await asyncio.wait_for(process.wait(), timeout=self._timeout_seconds)
        except TimeoutError:
            await self._stop(process)
            await asyncio.gather(stdout_task, stderr_task)
            raise TimeoutError(f"Command exceeded {self._timeout_seconds:g} seconds") from None
        stdout_result, stderr_result = await asyncio.gather(stdout_task, stderr_task)
        stdout, stdout_truncated = stdout_result
        stderr, stderr_truncated = stderr_result
        return CommandResult(
            argv=request.argv,
            exit_code=process.returncode or 0,
            stdout=stdout.decode("utf-8", errors="replace"),
            stderr=stderr.decode("utf-8", errors="replace"),
            duration_ms=round((monotonic() - started) * 1000, 1),
            truncated=stdout_truncated or stderr_truncated,
            policy=decision,
        )
