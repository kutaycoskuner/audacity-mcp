# -----------------------------------------------------------------------------------------
#   author          : Kutay Coskuner
#   ai-contributors : Claude Opus 5.6 (claude-opus-5-6)
#   last update     : 2026-12-30
#   disclaimer      : Provided as is, without warranty of any kind; use at your own risk.
#                     Check outputs before relying on them.
# -----------------------------------------------------------------------------------------
"""
The MCP server: the tools Claude can use in Audacity.

Each function marked with `@mcp.tool()` is one tool; its docstring is what Claude reads to
decide when to use it. The connection itself lives in audacity_link.py.

Requires: the project's uv environment (docs/02-mcp-server.md), and Audacity open with
`mod-script-pipe` enabled (docs/01-prepare-audacity.md).

Run: started by Claude Code through .mcp.json. By hand, `uv run python scripts/server.py`
waits silently for a client; stop it with Ctrl+C.

Never `print` here: Claude and the server talk through standard output, so any other text
there breaks the conversation. Raise `ToolError` for problems Claude should read about;
the message of any other exception is hidden from it.
"""

import json

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from audacity_link import AudacityError, AudacityLink

mcp = MCPServer("audacity")


@mcp.tool()
def get_tracks() -> list[dict]:
    """List the tracks in the open Audacity project, with name, start and end in seconds."""
    try:
        with AudacityLink() as link:
            ok, answer = link.ask("GetInfo: Type=Tracks Format=JSON")
    except AudacityError as error:
        raise ToolError(str(error)) from error
    if not ok:
        raise ToolError(answer)
    return json.loads(answer)


if __name__ == "__main__":
    mcp.run()
