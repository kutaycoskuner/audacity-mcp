# audacity-mcp
mcp for audacity 

## Contents

- Install
    - [01 Prepare Audacity](docs/01-prepare-audacity.md): let other programs send commands to Audacity, and check the connection
        - [Steps](docs/01-prepare-audacity.md#steps)
        - [Set the path](docs/01-prepare-audacity.md#set-the-path)
        - [Switch it off again](docs/01-prepare-audacity.md#switch-it-off-again)
        - [Problems](docs/01-prepare-audacity.md#problems)
    - [02 MCP server](docs/02-mcp-server.md): install the packages and connect the server to Claude Code
        - [Steps](docs/02-mcp-server.md#steps)
        - [Tools](docs/02-mcp-server.md#tools)
        - [Problems](docs/02-mcp-server.md#problems)

## Settings

- your settings are in `config.yaml`; `python scripts/audacity_link.py --connect` offers to create it from `config.yaml.example`
- git ignores `config.yaml`; a flag overrides a setting for one run

| setting | flag | default | meaning |
|---|---|---|---|
| `audacity_path` | `--audacity-path` | empty | full path of `Audacity.exe` or its folder; empty: search automatically |
| `timeout` | `--timeout` | `5` | seconds to wait for the connection and for each answer |
