from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from ..security import safe_path
from .sessions import WorkspaceTrust


class PolicyVerdict(StrEnum):
    ALLOW = "allow"
    REQUIRE_APPROVAL = "require_approval"
    DENY = "deny"


@dataclass(frozen=True, slots=True)
class CommandRequest:
    argv: tuple[str, ...]
    cwd: Path
    trust: WorkspaceTrust = WorkspaceTrust.UNTRUSTED


@dataclass(frozen=True, slots=True)
class CommandDecision:
    verdict: PolicyVerdict
    reason: str
    feature_id: str | None = None


class CommandPolicy:
    """Classify structured commands before an executor is allowed to run them.

    Commands are represented as argument arrays rather than shell strings. This
    prevents implicit pipes, redirects, substitutions, and chained commands from
    crossing the execution boundary unnoticed.
    """

    _DENIED_EXECUTABLES = {
        "bash",
        "cmd",
        "cmd.exe",
        "doas",
        "fish",
        "powershell",
        "powershell.exe",
        "pwsh",
        "rm",
        "rmdir",
        "sh",
        "shutdown",
        "sudo",
        "zsh",
    }
    _NETWORK_EXECUTABLES = {"curl", "ftp", "scp", "ssh", "wget"}
    _READ_ONLY_GIT = {"diff", "log", "rev-parse", "show", "status"}
    _UNSAFE_GIT_OPTIONS = {"--ext-diff", "--no-index", "--output", "--textconv"}

    def __init__(self, allowed_roots: list[Path]):
        if not allowed_roots:
            raise ValueError("At least one approved workspace root is required")
        self._allowed_roots = [root.resolve() for root in allowed_roots]

    def resolve_cwd(self, cwd: str | Path) -> Path:
        resolved = safe_path(cwd, self._allowed_roots)
        if not resolved.is_dir():
            raise NotADirectoryError(resolved)
        return resolved

    @staticmethod
    def _executable(argv: tuple[str, ...]) -> str:
        return Path(argv[0]).name.casefold()

    @classmethod
    def _is_read_only_git(cls, argv: tuple[str, ...]) -> bool:
        if len(argv) < 2 or argv[1].casefold() not in cls._READ_ONLY_GIT:
            return False
        args = (part.casefold() for part in argv[2:])
        return not any(
            option == blocked or option.startswith(f"{blocked}=")
            for option in args
            for blocked in cls._UNSAFE_GIT_OPTIONS
        )

    @classmethod
    def _is_test_command(cls, argv: tuple[str, ...]) -> bool:
        executable = cls._executable(argv)
        args = tuple(part.casefold() for part in argv[1:])
        if executable.startswith("python"):
            return len(args) >= 2 and args[0] == "-m" and args[1] in {"pytest", "unittest"}
        if executable in {"npm", "npm.cmd"}:
            return bool(args) and (args[0] == "test" or args[:2] == ("run", "test"))
        if executable == "cargo":
            return bool(args) and args[0] in {"check", "clippy", "test"}
        if executable == "go":
            return bool(args) and args[0] == "test"
        if executable == "ruff":
            return bool(args) and args[0] == "check" and "--fix" not in args
        return executable == "pytest"

    def assess(self, request: CommandRequest) -> CommandDecision:
        if not request.argv or not request.argv[0].strip():
            return CommandDecision(PolicyVerdict.DENY, "An executable is required")
        try:
            self.resolve_cwd(request.cwd)
        except PermissionError:
            return CommandDecision(PolicyVerdict.DENY, "Working directory is outside approved roots")
        except NotADirectoryError:
            return CommandDecision(PolicyVerdict.DENY, "Working directory does not exist")

        executable = self._executable(request.argv)
        if executable in self._DENIED_EXECUTABLES:
            return CommandDecision(
                PolicyVerdict.DENY,
                "Shells, privilege escalation, and destructive executables are not accepted by the structured runner",
            )
        if executable in self._NETWORK_EXECUTABLES:
            return CommandDecision(
                PolicyVerdict.REQUIRE_APPROVAL,
                "Network commands require approval",
                "coding.network_access",
            )
        if executable == "git" and self._is_read_only_git(request.argv):
            return CommandDecision(PolicyVerdict.ALLOW, "Read-only repository inspection")
        if self._is_test_command(request.argv):
            if request.trust == WorkspaceTrust.TRUSTED:
                return CommandDecision(
                    PolicyVerdict.ALLOW,
                    "Test command in a trusted workspace",
                    "coding.run_tests",
                )
            return CommandDecision(
                PolicyVerdict.REQUIRE_APPROVAL,
                "Project code is not trusted yet",
                "coding.run_tests",
            )
        return CommandDecision(PolicyVerdict.REQUIRE_APPROVAL, "Command is outside the automatic allowlist")
