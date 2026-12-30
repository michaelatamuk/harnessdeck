"""Register local and remote openJiuwen Agent Skills for one harness cycle."""

from __future__ import annotations

import uuid
from contextlib import suppress
from pathlib import Path
from typing import Any

from ....core.errors.system.configuration_error import ConfigurationError
from ..support.serialization import safe_error_message
from .remote_skill_spec import RemoteSkillSpec


class OpenJiuwenSkillRegistrar:
    """Own the skill system operation and skill registration for one harness."""

    def __init__(
        self,
        sdk: dict[str, Any],
        *,
        local_skills: tuple[str, ...],
        remote_skills: tuple[RemoteSkillSpec, ...],
    ) -> None:
        self._sdk = sdk
        self._local_skills = local_skills
        self._remote_skills = remote_skills
        self._sys_operation_id: str | None = None

    @property
    def sys_operation_id(self) -> str | None:
        return self._sys_operation_id

    def prepare(self) -> None:
        """Register the per-harness local SysOperation used by skills."""

        if not self._local_skills and not self._remote_skills:
            return
        op_id = f"harnessdeck-skills-{uuid.uuid4().hex[:16]}"
        try:
            card = self._sdk["SysOperationCard"](
                id=op_id,
                mode=self._sdk["OperationMode"].LOCAL,
                work_config=self._sdk["LocalWorkConfig"](),
            )
            result = self._sdk["Runner"].resource_mgr.add_sys_operation(card)
        except Exception as exc:
            raise ConfigurationError(
                f"failed to register openjiuwen skill system operation: {safe_error_message(exc)}"
            ) from None
        is_ok = getattr(result, "is_ok", None)
        if callable(is_ok) and not is_ok():
            raise ConfigurationError("failed to register openjiuwen skill system operation")
        self._sys_operation_id = op_id

    async def attach(self, agent: Any) -> None:
        """Download remote skills, register all skills, and expose read_file."""

        if not self._local_skills and not self._remote_skills:
            return
        paths = list(self._resolve_local_paths())
        for spec in self._remote_skills:
            paths.append(await self._download_remote(agent, spec))
        try:
            if paths:
                await agent.register_skill(paths)
            cards = self._sdk["Runner"].resource_mgr.get_sys_op_tool_cards(
                sys_operation_id=self._sys_operation_id,
                operation_name="fs",
                tool_name="read_file",
            )
            for card in cards if isinstance(cards, (list, tuple)) else [cards]:
                if card is not None:
                    agent.ability_manager.add(card)
        except ConfigurationError:
            raise
        except Exception as exc:
            raise ConfigurationError(
                f"failed to register openjiuwen skills: {safe_error_message(exc)}"
            ) from None

    def release(self) -> None:
        """Remove the per-harness skill system operation from the global Runner."""

        op_id = self._sys_operation_id
        self._sys_operation_id = None
        if op_id is not None:
            with suppress(Exception):
                self._sdk["Runner"].resource_mgr.remove_sys_operation(op_id)

    def resolve_local_paths(self) -> tuple[str, ...]:
        """Resolve and validate configured local skill paths without touching the SDK."""
        return self._resolve_local_paths()

    def _resolve_local_paths(self) -> tuple[str, ...]:
        resolved: list[str] = []
        for raw in self._local_skills:
            path = Path(raw).expanduser()
            if not path.is_absolute():
                path = Path.cwd() / path
            try:
                path = path.resolve()
            except OSError as exc:
                raise ConfigurationError(f"invalid openjiuwen skill path {raw!r}: {exc}") from None
            if path.is_file():
                if path.name.lower() != "skill.md":
                    raise ConfigurationError(
                        f"openjiuwen skill file must be named SKILL.md: {raw!r}"
                    )
            elif path.is_dir():
                if not self._directory_has_skill(path):
                    raise ConfigurationError(
                        f"openjiuwen skill directory has no SKILL.md: {raw!r}"
                    )
            else:
                raise ConfigurationError(f"openjiuwen skill path does not exist: {raw!r}")
            resolved.append(str(path))
        return tuple(resolved)

    @staticmethod
    def _directory_has_skill(path: Path) -> bool:
        try:
            entries = list(path.iterdir())
        except OSError:
            return False
        if any(entry.is_file() and entry.name.lower() == "skill.md" for entry in entries):
            return True
        for entry in entries:
            if not entry.is_dir():
                continue
            try:
                if any(
                    child.is_file() and child.name.lower() == "skill.md"
                    for child in entry.iterdir()
                ):
                    return True
            except OSError:
                continue
        return False

    async def _download_remote(self, agent: Any, spec: RemoteSkillSpec) -> str:
        path = Path(spec.skills_dir).expanduser()
        if not path.is_absolute():
            path = Path.cwd() / path
        try:
            path = path.resolve()
            path.mkdir(parents=True, exist_ok=True)
            tree = self._sdk["GitHubTree"](
                repo_owner=spec.repo_owner,
                repo_name=spec.repo_name,
                tree_ref=spec.tree_ref,
                directory=spec.directory,
            )
            await agent.register_remote_skills(
                skills_dir=str(path),
                github_tree=tree,
                token=spec.token or "",
            )
        except ConfigurationError:
            raise
        except Exception as exc:
            raise ConfigurationError(
                "failed to download openjiuwen remote skill from "
                f"{spec.repo_owner}/{spec.repo_name}: {safe_error_message(exc)}"
            ) from None
        return str(path)


__all__ = ["OpenJiuwenSkillRegistrar"]
