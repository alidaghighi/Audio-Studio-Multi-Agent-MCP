# Custom Python Agents Setup Guide

Connect custom Python agents, LangGraph/CrewAI/AutoGen pipelines, or automated test harnesses directly to HeyPuter Audio Studio Multi-Agent MCP using the official [`mcp`](https://github.com/modelcontextprotocol/python-sdk) Python SDK.

---

## 1. Print Client Configuration

```bash
ai-audiostudio configure-client python_agent
```

---

## 2. Minimal Async Python MCP Client Example (`stdio`)

```python
import asyncio
import json
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def run_agent_workflow(install_root: Path, wav_path: Path) -> None:
    exe_name = "ai-audiostudio-mcp.exe" if sys.platform == "win32" else "ai-audiostudio-mcp"
    bin_dir = "Scripts" if sys.platform == "win32" else "bin"
    mcp_exe = install_root / ".venv" / bin_dir / exe_name

    env = dict(os.environ)
    env["AI_AUDIOSTUDIO_HOME"] = str(install_root)

    server_params = StdioServerParameters(
        command=str(mcp_exe),
        args=[
            "--transport",
            "stdio",
            "--profile",
            "python_agent",
            "--install-root",
            str(install_root),
        ],
        env=env,
    )

    async with stdio_client(server_params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()

            # 1. Open headed Audio Studio browser session
            await session.call_tool("audiostudio_launch", {"headless": False})

            # 2. Open audio file safely (creates working copy + backup)
            await session.call_tool("audiostudio_open_audio", {"path": str(wav_path)})

            # 3. Apply verified Audio Studio effect visibly
            await session.call_tool("waveform_adjust_gain", {"gain_db": 3.0})

            # 4. Export WAV and validate with independent QA
            out_wav = install_root / "exports" / "agent_amplified.wav"
            await session.call_tool("export_wav", {"output_path": str(out_wav)})
            qa_res = await session.call_tool("qa_generate_report", {"path": str(out_wav)})
            print("Exported QA:", qa_res.content[0].text)

            # 5. Cleanly close browser session
            await session.call_tool("audiostudio_disconnect", {"stop_server": True})


if __name__ == "__main__":
    asyncio.run(run_agent_workflow(Path(".").resolve(), Path("sample.wav").resolve()))
```

---

## 3. Multi-Agent Coordination Notes

- Pass distinct `agent_id` values when running multiple concurrent Python agents so the SQLite `SessionLockManager` tracks ownership and heartbeats cleanly.
- Read-only tools (`audio_inspect`, `audiostudio_get_active_document`, `session_status`) can execute concurrently across agents while mutating operations serialize automatically on the per-session write lock.
