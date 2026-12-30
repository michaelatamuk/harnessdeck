"""HarnessDeck adapter over one openJiuwen DeepAgent session."""

from __future__ import annotations

from typing import Any

from ...core.models.harness.harness_context import HarnessContext
from ..openjiuwen.harness import OpenJiuwenHarness
from ..openjiuwen.support.sdk import load_openjiuwen_deep_sdk
from .metadata import OPENJIUWEN_DEEP_HARNESS_INFO


class OpenJiuwenDeepHarness(OpenJiuwenHarness):
    """HarnessDeck adapter over one openJiuwen DeepAgent session."""

    info = OPENJIUWEN_DEEP_HARNESS_INFO

    def _load_sdk(self) -> dict[str, Any]:
        return load_openjiuwen_deep_sdk()

    def _build_agent(
        self, context: HarnessContext, sdk: dict[str, Any], *, model_name: str
    ) -> Any:
        config = self._config
        card = sdk["AgentCard"](
            id=context.agent_id,
            name=context.agent_name or "harnessdeck-agent",
            description="Agent run by HarnessDeck through openJiuwen DeepAgent",
        )
        react_config, system_prompt = self._build_react_config(
            context, sdk, model_name=model_name
        )
        model_config = getattr(react_config, "model_config_obj", None)
        if model_config is None:
            model_config = sdk["ModelRequestConfig"](model_name=model_name)
        model = sdk["Model"](
            model_client_config=react_config.model_client_config,
            model_config=model_config,
        )
        return sdk["create_deep_agent"](
            model=model,
            card=card,
            tool_owner_id=context.agent_id,
            system_prompt=system_prompt,
            max_iterations=config.max_iterations,
            workspace=context.workspace or ".",
            restrict_to_work_dir=True,
        )


__all__ = ["OpenJiuwenDeepHarness"]
