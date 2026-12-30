# 02 MCP server

Let Claude use Audacity through our own MCP server.

## What & why

- **MCP server**: a small program that gives Claude tools it can call
    - why: Claude can't open Audacity's pipes itself; the server does it and passes the answer back
    - the chain: Claude → `scripts/server.py` → pipes → Audacity
- **`uv`**: a command-line tool that manages Python versions, virtual environments and packages
    - why: the `mcp` package may need a newer Python than your `python` command starts; `uv` picks the right one for this project only
- **`pyproject.toml` and `uv.lock`**: what the project needs, and the exact versions
    - why: the same packages are installed on every computer
- **`.mcp.json`**: tells Claude Code how to start the server
    - why: Claude Code starts and stops it, nobody has to do it by hand

## Steps

- Windows only for now, like the connection to Audacity
- first finish [01 Prepare Audacity](01-prepare-audacity.md)

1. **Check that `uv` is installed.**
    ```powershell
    uv --version
    ```
    - expect: `uv` and a version number
    - not found: [install uv](https://docs.astral.sh/uv/getting-started/installation/)
2. **Choose where the packages go.**
    ```powershell
    $env:UV_PROJECT_ENVIRONMENT = "$env:LOCALAPPDATA\audacity-mcp\.venv"
    ```
    - expect: no output; it counts only for this PowerShell window
    - why: without it, `uv` creates `.venv` in the project folder, and a folder in OneDrive would sync all of it
    - `.mcp.json` names the same folder, so change both or neither
3. **Install the packages**, in the same window, in the project folder.
    ```powershell
    uv sync
    ```
    - expect: a list of installed packages
4. **Start the server once by hand.**
    ```powershell
    uv run python scripts/server.py
    ```
    - expect: nothing; it waits for a client, stop it with Ctrl+C
5. **Load it in Claude Code.**
    - VS Code: Ctrl+Shift+P > Reload Window, then open a conversation in this project
    - approve the `audacity` server if asked
    - expect: `/mcp` shows `audacity` as Connected
6. **Try it**, with a copy of a recording open in Audacity.
    - ask Claude: `Which tracks are open in Audacity, and how long are they?`
    - expect: the name and length of the recording

## Tools

| tool | what it does | changes audio |
|---|---|---|
| `get_tracks` | lists the tracks of the open project, with name, start and end in seconds | no |

## Lessons

- a tool is a normal function; its docstring is what Claude reads to decide when to use it
- a server that prints nothing is working: it waits for requests
- never `print` in the server: Claude and the server talk through that output
- only a `ToolError` brings its message to Claude; for other errors it sees just `Error executing tool`
- servers are loaded when a conversation starts, so a changed `server.py` needs a reconnect in `/mcp` or a window reload

## Problems

| problem | cause | fix |
|---|---|---|
| `audacity` is not in `/mcp` | the conversation started before `.mcp.json` existed | reload the window, open the conversation again |
| `/mcp` shows an error | the server can't start | do step 4 and read the message there |
| `could not open ToSrvPipe` | Audacity is closed, or its module is off | [01 Prepare Audacity](01-prepare-audacity.md#problems) |

## Changes

- 2026-12-30: first version, with the tool `get_tracks`
