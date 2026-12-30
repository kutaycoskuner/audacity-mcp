# 01 Prepare Audacity

Let other programs, such as our MCP server, send commands to Audacity.

## What & why

- **`mod-script-pipe`**: a module that ships with Audacity and accepts commands from other programs
    - why: it is the way our MCP server reaches Audacity
- **pipe**: a channel that two running programs use to send each other text
    - `ToSrvPipe` carries commands to Audacity, `FromSrvPipe` carries the answers back
- **security**: while the module is enabled, any program on the computer that can open the pipes can control Audacity
    - why it matters: the [Audacity manual](https://manual.audacityteam.org/man/scripting.html) says this weakens the computer's security, and advises against it on a system with several simultaneous users
    - switch it off when it is not needed: [Switch it off again](#switch-it-off-again)

## Steps

1. **Check the version.**
    - in Audacity: Help > About Audacity
    - expect: a version starting with `3.`
    - Audacity 4 is not tested here and may not have the module
2. **Enable the module.**
    - <windows>
        - Edit > Preferences > Modules
    - <macos>
        - Audacity > Preferences > Modules
    - <linux>
        - Edit > Preferences > Modules
        - the manual names only Windows and macOS as shipping the module; if it is not in the list, it is not installed
    - set `mod-script-pipe` to `Enabled`, click OK
    - expect: it showed `New` before the first change
3. **Restart Audacity.**
    - close all its windows, open it again and leave it open
    - expect: Preferences > Modules still shows `Enabled`
    - why: modules are only loaded when Audacity starts
4. **Check the connection.**
    - Windows only for now; needs Python 3.10 or newer and the package PyYAML
        - PyYAML missing: the script says so and shows the install command
    - in PowerShell, in the project folder:
        ```powershell
        python scripts/audacity_link.py --connect
        ```
    - the first run offers to create `config.yaml`, your own settings file: [Set the path](#set-the-path)
    - it asks for the list of tracks and changes no audio; if Audacity is closed, it offers to start it
    - expect, with an empty project:
        ```text
        [OK]   Audacity is running: C:\Program Files\Audacity\Audacity.exe
        [OK]   both pipes are open
        [OK]   Audacity answers

        Connected. Tracks in the open project:
        [  ]
        ```

## Set the path

- only needed when the script can't find Audacity, or there are several copies

1. **Create `config.yaml`.**
    - run the check from step 4 and answer `y` when it offers to create the file
    - it is a copy of `config.yaml.example` in the project folder, and git ignores it
2. **Fill in `audacity_path`.**
    - the full path of `Audacity.exe`, or of its folder
        ```yaml
        audacity_path: 'D:/Apps/Audacity/Audacity.exe'
        ```
    - Audacity is open: this shows its path
        ```powershell
        Get-Process audacity | Format-List Path
        ```
    - for one run only: `--audacity-path D:/Apps/Audacity`
3. **Run the check again.**
    - expect: `[OK]` lines as in step 4
    - a wrong path stops the script; it never switches to another Audacity by itself

## Switch it off again

1. **Disable the module.**
    - same page as in step 2: set `mod-script-pipe` to `Disabled`, click OK
2. **Restart Audacity.**
    - expect: the check from step 4 now reports the pipes as missing

## Lessons

- the module needs a restart of Audacity before its pipes appear
- an answer starts with an empty line and ends with `BatchCommand finished: OK` or `Failed!`, then another empty line
- open pipes don't mean Audacity is ready: they appear while it is still starting, only an answer proves it
    - a question sent too early is never answered: waiting longer does not help, asking again does
    - so after starting Audacity itself, the script asks again every few seconds for up to 30 s
- reading a pipe waits forever if nothing comes, so every command needs a time limit

## Problems

- messages of `audacity_link.py` and what to do:

| message | cause | fix |
|---|---|---|
| `missing: ToSrvPipe, FromSrvPipe` | module not enabled, or Audacity not restarted since | steps 2 and 3 |
| `Cannot find Audacity` | not installed, or in a folder the script doesn't search | [install it](https://www.audacityteam.org/download/), or [set the path](#set-the-path) |
| `audacity_path does not exist` | wrong path in `config.yaml` or `--audacity-path` | correct it, or leave it empty to search automatically |
| `another Audacity is running` | the open copy is not the one in `audacity_path` | close it, or change `audacity_path` |
| `could not open ToSrvPipe` | possibly another program is connected to Audacity | close that program, run the check again |
| `no answer within 5 s` | Audacity is still starting (the question is lost), busy, or possibly shows a dialog | run the check again, close an open dialog; allow more time with `--timeout 15` or `timeout` in `config.yaml` |

## Changes

- 2026-12-30: a question sent while Audacity starts is lost; the script asks again
- 2026-12-30: settings in `config.yaml`, new section "Set the path", new messages
- 2026-12-30: first version; steps 2 to 4 done on Windows 10 with Audacity 3.7
