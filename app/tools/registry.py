"""Static allowlist registry for agent tools.

Registry принимает только заранее созданные tool instances. Он не импортирует
модули по имени и не доверяет имени инструмента от модели без allowlist lookup.
"""

import hashlib
import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.tools.base import BaseTool, ToolExecutionContext
from app.tools.calculator import CalculatorTool
from app.tools.http_api import HttpApiTool
from app.tools.knowledge_search import KnowledgeSearchTool
from app.tools.result import ToolExecutionResult
from app.tools.usage_statistics import UsageStatisticsTool


class ToolManifestEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    version: str
    metadata_sha256: str = Field(min_length=64, max_length=64)


class ToolRegistry:
    def __init__(self, tools: list[BaseTool[Any, Any]]) -> None:
        self._tools = {tool.name: tool for tool in tools}
        if len(self._tools) != len(tools):
            raise ValueError("tool names must be unique")

    def get(self, tool_name: str) -> BaseTool[Any, Any]:
        tool = self._tools.get(tool_name)
        if tool is None:
            raise UnknownToolError(f"unknown tool: {tool_name}")
        return tool

    async def execute(
        self,
        *,
        tool_name: str,
        arguments: dict[str, Any],
        context: ToolExecutionContext,
    ) -> ToolExecutionResult:
        tool = self.get(tool_name)
        return await tool.run(arguments, context)

    def manifest_entries(self) -> list[ToolManifestEntry]:
        return [
            ToolManifestEntry(
                name=tool.name,
                version=tool.version,
                metadata_sha256=tool_metadata_hash(tool),
            )
            for tool in sorted(self._tools.values(), key=lambda item: item.name)
        ]

    def verify_manifest(self, manifest_path: Path) -> None:
        expected = [entry.model_dump() for entry in self.manifest_entries()]
        actual = json.loads(manifest_path.read_text(encoding="utf-8"))
        if actual != expected:
            raise ToolManifestMismatchError("tool manifest does not match registered tools")


class UnknownToolError(ValueError):
    pass


class ToolManifestMismatchError(ValueError):
    pass


def create_default_registry() -> ToolRegistry:
    return ToolRegistry(
        [CalculatorTool(), HttpApiTool(), KnowledgeSearchTool(), UsageStatisticsTool()]
    )


def tool_metadata_hash(tool: BaseTool[Any, Any]) -> str:
    payload = {
        "name": tool.name,
        "version": tool.version,
        "description": tool.description,
        "args_schema": tool.args_model.model_json_schema(),
        "result_schema": tool.result_model.model_json_schema(),
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()
