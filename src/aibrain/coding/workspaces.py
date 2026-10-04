from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from ..security import safe_path
from .review import IsolationMode
from .sessions import CodingSession


class WorkspacePreparationError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class PreparedWorkspace:
    path: Path
    repository_root: Path | None
    isolation: IsolationMode
    branch: str = ""


class GitWorkspaceManager:
    """Prepare isolated Git worktrees while supporting non-Git directories."""

    def __init__(self, managed_root: Path, allowed_roots: list[Path]):
        if not allowed_roots:
            raise ValueError("At least one approved workspace root is required")
        self._managed_root = managed_root.resolve()
        self._allowed_roots = [root.resolve() for root in allowed_roots]

    @staticmethod
    def _environment() -> dict[str, str]:
        allowed = {"HOME", "LANG", "LC_ALL", "PATH", "PATHEXT", "SYSTEMROOT", "TEMP", "TMP", "TMPDIR"}
        return {name: value for name, value in os.environ.items() if name.upper() in allowed}

    @classmethod
    def _git(cls, *args: str, cwd: Path) -> str:
        executable = shutil.which("git")
        if not executable:
            raise WorkspacePreparationError("Git is not installed or is not available on PATH")
        try:
            result = subprocess.run(
                [executable, *args],
                cwd=cwd,
                env=cls._environment(),
                check=False,
                capture_output=True,
                text=True,
                timeout=30,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise WorkspacePreparationError(f"Git workspace operation failed: {type(exc).__name__}") from exc
        if result.returncode:
            detail = (result.stderr or result.stdout).strip().splitlines()
            message = detail[-1] if detail else f"git exited with status {result.returncode}"
            raise WorkspacePreparationError(message[:500])
        return result.stdout.strip()

    def repository_root(self, workspace: Path) -> Path | None:
        approved = safe_path(workspace, self._allowed_roots)
        candidates = (approved, *approved.parents)
        marker = next(
            (
                candidate
                for candidate in candidates
                if (candidate / ".git").exists()
                and any(candidate == root or root in candidate.parents for root in self._allowed_roots)
            ),
            None,
        )
        if marker is None:
            return None
        root = self._git("rev-parse", "--show-toplevel", cwd=marker)
        repository = Path(root).resolve()
        safe_path(repository, self._allowed_roots)
        return repository

    @staticmethod
    def _branch_name(session: CodingSession) -> str:
        slug = re.sub(r"[^a-z0-9]+", "-", session.title.casefold()).strip("-")[:32] or "task"
        return f"aibrain/{slug}-{session.id[:8]}"

    def prepare(self, session: CodingSession) -> PreparedWorkspace:
        workspace = safe_path(session.workspace, self._allowed_roots)
        repository = self.repository_root(workspace)
        if session.isolation == IsolationMode.DIRECT or repository is None:
            return PreparedWorkspace(workspace, repository, IsolationMode.DIRECT)

        self._managed_root.mkdir(parents=True, exist_ok=True)
        destination = (self._managed_root / session.id).resolve()
        try:
            destination.relative_to(self._managed_root)
        except ValueError as exc:
            raise WorkspacePreparationError("Invalid managed workspace destination") from exc
        if destination.exists():
            raise WorkspacePreparationError(f"Managed workspace already exists for session {session.id}")

        branch = self._branch_name(session)
        self._git("worktree", "add", "-b", branch, str(destination), "HEAD", cwd=repository)
        return PreparedWorkspace(destination, repository, IsolationMode.WORKTREE, branch)
