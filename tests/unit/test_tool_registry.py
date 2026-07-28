from pathlib import Path
from uuid import uuid4

import pytest

from app.tools import create_default_registry
from app.tools.base import ToolExecutionContext
from app.tools.registry import ToolManifestMismatchError, UnknownToolError


def context() -> ToolExecutionContext:
    return ToolExecutionContext(run_id=str(uuid4()), owner_id=str(uuid4()))


async def test_registry_executes_allowlisted_tool() -> None:
    registry = create_default_registry()

    result = await registry.execute(
        tool_name="calculator",
        arguments={"expression": "2 + 2"},
        context=context(),
    )

    assert result.success is True
    assert result.data == {"expression": "2 + 2", "result": 4}


async def test_registry_rejects_unknown_tool() -> None:
    registry = create_default_registry()

    with pytest.raises(UnknownToolError):
        await registry.execute(
            tool_name="shell",
            arguments={"command": "id"},
            context=context(),
        )


def test_registry_manifest_matches_pinned_file() -> None:
    registry = create_default_registry()

    registry.verify_manifest(Path("app/tools/manifest.json"))


def test_registry_manifest_detects_metadata_change(tmp_path: Path) -> None:
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        '[{"name":"calculator","version":"1","metadata_sha256":"' + "0" * 64 + '"}]',
        encoding="utf-8",
    )

    with pytest.raises(ToolManifestMismatchError):
        create_default_registry().verify_manifest(manifest)
