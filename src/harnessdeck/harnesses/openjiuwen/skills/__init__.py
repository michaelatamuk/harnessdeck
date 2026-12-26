"""openJiuwen Agent Skills configuration and registration helpers."""

from .remote_skill_spec import RemoteSkillSpec
from .skill_registrar import OpenJiuwenSkillRegistrar

__all__ = ["OpenJiuwenSkillRegistrar", "RemoteSkillSpec"]
