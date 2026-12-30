# -----------------------------------------------------------------------------------------
#   author          : Kutay Coskuner
#   ai-contributors : Claude Opus 5.6 (claude-opus-5-6)
#   last update     : 2026-12-30
#   disclaimer      : Provided as is, without warranty of any kind; use at your own risk.
#                     Check outputs before relying on them.
# -----------------------------------------------------------------------------------------
"""
Finds Audacity on this computer and connects to it.

Checks in order: is Audacity running (if not: is it installed, and may we start it), are
its two pipes open, does it answer a harmless question. Stops at the first problem and
says how to fix it. An `audacity_path` that is set always counts: if it is wrong, or
another copy is running, the script stops instead of using a different Audacity.

`AudacityLink` is the reusable part: other code can import it to send commands.

Requires: Windows, Python 3.10+, Audacity 3 with `mod-script-pipe` enabled
(see docs/01-prepare-audacity.md), PyYAML.

Inputs -> outputs: config.yaml, or config.yaml.example until it exists -> config.yaml,
created as a copy of the example only after a yes.

Run: python scripts/audacity_link.py --help

The module is never enabled from here: it lets any program on the computer control
Audacity, so switching it on is the user's decision.
"""

import argparse
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

PIPE_FOLDER = "\\\\.\\pipe\\"
TO_PIPE = "ToSrvPipe"
FROM_PIPE = "FromSrvPipe"

COMMAND_END = "\r\n\0"
ANSWER_END = re.compile(rb"BatchCommand finished: (OK|Failed!)\r?\n\r?\n\Z")
TEST_COMMAND = "GetInfo: Type=Tracks Format=JSON"

START_TIMEOUT = 30.0
START_TRY_TIMEOUT = 3.0

PROJECT = Path(__file__).resolve().parent.parent
CONFIG = PROJECT / "config.yaml"
EXAMPLE = PROJECT / "config.yaml.example"
DEFAULTS = {"audacity_path": "", "timeout": 5.0}

DOWNLOAD_PAGE = "https://www.audacityteam.org/download/"

ENABLE_HELP = """\
  Audacity is running, but its pipes are not open. In Audacity:
    1. Edit > Preferences > Modules: set mod-script-pipe to Enabled, click OK
    2. close all Audacity windows and open Audacity again
    3. run this script again
  If Audacity was only just starting, simply run this script again.
  Details: docs/01-prepare-audacity.md"""


class AudacityError(Exception):
    """Audacity can't be reached, or didn't answer in time."""


# -----------------------------------------------------------------------------------------
#   settings
# -----------------------------------------------------------------------------------------
def confirm(question: str) -> bool:
    """Asks a yes/no question; no terminal or no answer counts as no."""
    try:
        reply = input(f"[?]    {question} [y/N] ")
    except EOFError:
        print()
        return False
    return reply.strip().lower() in ("y", "yes")


def read_config(path: Path) -> dict:
    """
    Reads a settings file.

    Raises:
        AudacityError: PyYAML is missing, or the file can't be read as settings.
    """
    try:
        import yaml
    except ImportError:
        raise AudacityError(
            "the Python package PyYAML is missing. Install it with:\n"
            "    python -m pip install pyyaml"
        ) from None
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as error:
        raise AudacityError(
            f"could not read {path}:\n{error}\n"
            "  A path with \\ needs single quotes, or use / instead."
        ) from error
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise AudacityError(f"{path} must hold lines like 'timeout: 5'")
    return data


def current_config() -> dict:
    """Settings for the help text: never asks, writes or fails."""
    try:
        config = read_config(CONFIG if CONFIG.is_file() else EXAMPLE)
    except AudacityError:
        config = {}
    return DEFAULTS | {key: config[key] for key in DEFAULTS if key in config}


def load_settings(args: argparse.Namespace) -> dict:
    """
    Merges settings: flags > config.yaml > defaults. Offers to create config.yaml.

    Returns:
        `audacity_path` as the Path of an existing program, or None to search for it;
        `timeout` in seconds.
    """
    if not CONFIG.is_file() and EXAMPLE.is_file():
        if confirm("There is no config.yaml yet. Create config.yaml from the example?"):
            shutil.copyfile(EXAMPLE, CONFIG)
            print(f"[OK]   created {CONFIG}")
        else:
            print("       not created; using config.yaml.example for this run")

    source = CONFIG if CONFIG.is_file() else EXAMPLE
    config = read_config(source) if source.is_file() else {}
    for key in config.keys() - DEFAULTS.keys():
        print(f"[NOTE] {source.name}: unknown setting '{key}' is ignored")
    for key in DEFAULTS.keys() - config.keys():
        print(f"[NOTE] {source.name}: '{key}' is missing, using {DEFAULTS[key]!r}")

    settings = DEFAULTS | {key: config[key] for key in DEFAULTS if key in config}
    path_source = timeout_source = source.name
    if args.audacity_path is not None:
        settings["audacity_path"], path_source = args.audacity_path, "--audacity-path"
    if args.timeout is not None:
        settings["timeout"], timeout_source = args.timeout, "--timeout"

    try:
        settings["timeout"] = positive_seconds(str(settings["timeout"]))
    except (ValueError, argparse.ArgumentTypeError):
        raise AudacityError(
            f"{timeout_source}: timeout must be a number above 0 and up to 3600, "
            f"not {settings['timeout']!r}"
        ) from None
    settings["audacity_path"] = resolve_program(settings["audacity_path"], path_source)
    return settings


def resolve_program(value: object, source: str) -> Path | None:
    """Turns the audacity_path setting into the program's path; None if it is empty."""
    if value is None or not str(value).strip():
        return None
    path = Path(str(value).strip())
    if not path.is_absolute():
        raise AudacityError(f"{source}: audacity_path must be a full path, not {str(path)!r}")
    if path.is_dir():
        path = path / "Audacity.exe"
    if not path.is_file():
        raise AudacityError(
            f"{source}: audacity_path does not exist: {path}\n"
            "  Correct it, or leave it empty to search automatically."
        )
    return path


# -----------------------------------------------------------------------------------------
#   connection
# -----------------------------------------------------------------------------------------
class AudacityLink:
    """
    An open connection to Audacity. Use it with `with`, so the pipes are closed again.

    Args:
        timeout: seconds to wait for the connection, and for each answer.
    """

    def __init__(self, timeout: float = DEFAULTS["timeout"]):
        self.timeout = timeout
        self._stuck = False
        self._worker: threading.Thread | None = None
        # unbuffered: Python's buffered files can block at exit while a read is waiting
        self._to = self._open(TO_PIPE, "wb")
        try:
            self._from = self._open(FROM_PIPE, "rb")
        except AudacityError:
            self._to.close()
            raise

    def __enter__(self) -> "AudacityLink":
        return self

    def __exit__(self, *_) -> None:
        self.close()

    def _open(self, name: str, mode: str):
        # retried: Audacity needs a moment to reopen a pipe after the last program left
        deadline = time.monotonic() + self.timeout
        while True:
            try:
                return open(PIPE_FOLDER + name, mode, buffering=0)
            except OSError as error:
                if time.monotonic() >= deadline:
                    raise AudacityError(
                        f"could not open {name}: {error}. "
                        "Is another program connected to Audacity?"
                    ) from error
                time.sleep(0.1)

    def ask(self, command: str) -> tuple[bool, str]:
        """
        Sends one command and waits for the answer.

        Returns:
            Whether Audacity reports success, and its answer without the closing line.

        Raises:
            AudacityError: no answer in time, or the connection broke. After a timeout
                close this link and open a new one: a late answer would be mistaken for
                the answer to the next command.
        """
        if self._stuck:
            raise AudacityError("this connection timed out before; open a new one")

        result: queue.Queue = queue.Queue()
        # a thread, because a blocked pipe read can't be given a time limit itself
        self._worker = threading.Thread(
            target=self._exchange, args=(command, result), daemon=True
        )
        self._worker.start()
        try:
            answer = result.get(timeout=self.timeout)
        except queue.Empty:
            self._stuck = True
            raise AudacityError(
                f"no answer within {self.timeout:g} s. "
                "Is Audacity still starting, busy, or showing a dialog?"
            ) from None
        if isinstance(answer, OSError):
            raise AudacityError(f"the connection broke: {answer}") from answer

        end = ANSWER_END.search(answer)
        text = answer[: end.start()].decode("utf-8", errors="replace").strip()
        return end.group(1) == b"OK", text

    def _exchange(self, command: str, result: queue.Queue) -> None:
        try:
            self._to.write((command + COMMAND_END).encode("utf-8"))
            answer = b""
            while not ANSWER_END.search(answer):
                part = self._from.read(65536)
                if not part:
                    raise OSError("Audacity closed the pipe")
                answer += part
            result.put(answer)
        except OSError as error:
            result.put(error)

    def close(self) -> None:
        """Closes both pipes, also when an answer is still missing."""
        if self._worker is not None and self._worker.is_alive():
            # closing a pipe that a thread is still reading would block, so the waiting
            # read is cancelled first
            cancel_waiting(self._from)
            cancel_waiting(self._to)
            self._worker.join(timeout=1)
            if self._worker.is_alive():
                return  # Windows closes the pipes when the program ends
        self._to.close()
        self._from.close()


def cancel_waiting(pipe) -> None:
    """Makes Windows give up a read or write that another thread is waiting in."""
    # imported here because they only exist on Windows, and --help should work anywhere
    import ctypes
    import msvcrt
    from ctypes import wintypes

    cancel = ctypes.WinDLL("kernel32").CancelIoEx
    cancel.argtypes = [wintypes.HANDLE, wintypes.LPVOID]
    cancel(msvcrt.get_osfhandle(pipe.fileno()), None)


# -----------------------------------------------------------------------------------------
#   detection
# -----------------------------------------------------------------------------------------
def missing_pipes() -> list[str]:
    """Lists which of Audacity's two pipes are not open."""
    open_pipes = os.listdir(PIPE_FOLDER)
    return [name for name in (TO_PIPE, FROM_PIPE) if name not in open_pipes]


def running_programs() -> list[str] | None:
    """
    Finds running copies of Audacity.

    Returns:
        Their paths ("" where Windows doesn't tell), or None if none is running.
    """
    output = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         "[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
         "Get-Process audacity -ErrorAction SilentlyContinue | "
         "ForEach-Object { 'found:' + $_.Path }"],
        capture_output=True, encoding="utf-8", errors="replace",
    ).stdout
    paths = [line[6:].strip() for line in output.splitlines() if line.startswith("found:")]
    return paths or None


def install_candidates() -> list[Path]:
    """Lists the usual places of Audacity.exe, whether or not it is there."""
    bases = [
        os.environ.get("ProgramFiles"),
        os.environ.get("ProgramFiles(x86)"),
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs"),
    ]
    return [Path(base) / "Audacity" / "Audacity.exe" for base in bases if base]


# -----------------------------------------------------------------------------------------
#   steps
# -----------------------------------------------------------------------------------------
def ensure_running(wanted: Path | None) -> bool:
    """
    Makes sure Audacity runs; starts it only after the user agrees.

    Args:
        wanted: the program set by the user, or None to accept any copy.

    Returns:
        Whether Audacity was started here, so it may not be ready to answer yet.
    """
    running = running_programs()
    if running is not None:
        known = [path for path in running if path]
        if wanted and known and not any(os.path.samefile(wanted, path) for path in known):
            raise AudacityError(
                f"another Audacity is running: {known[0]}\n"
                f"  audacity_path is: {wanted}\n"
                "  Close the running one, or change audacity_path."
            )
        print(f"[OK]   Audacity is running: {known[0] if known else 'path unknown'}")
        return False

    candidates = [wanted] if wanted else install_candidates()
    program = next((path for path in candidates if path.is_file()), None)
    if program is None:
        looked = "\n".join(f"    {path}" for path in candidates)
        raise AudacityError(
            f"Cannot find Audacity. Looked in:\n{looked}\n"
            f"  Not installed? Install it: {DOWNLOAD_PAGE}\n"
            "  Already installed? Put its path in config.yaml:\n"
            "    audacity_path: 'D:/Apps/Audacity/Audacity.exe'\n"
            f"  The file belongs here: {CONFIG}"
        )
    print(f"[OK]   Audacity is installed: {program}")

    if not confirm("Audacity is not running. Start it now?"):
        raise AudacityError("Audacity is not running. Start it, then run this script again.")

    subprocess.Popen([str(program)])
    print(f"       starting, waiting up to {START_TIMEOUT:g} s for its pipes ...")
    deadline = time.monotonic() + START_TIMEOUT
    while missing_pipes() and time.monotonic() < deadline:
        time.sleep(0.5)
    return True


def ensure_pipes() -> None:
    missing = missing_pipes()
    if missing:
        raise AudacityError(f"missing: {', '.join(missing)}\n{ENABLE_HELP}")
    print("[OK]   both pipes are open")


def ask_once(timeout: float) -> tuple[bool, str]:
    with AudacityLink(timeout) as link:
        return link.ask(TEST_COMMAND)


def ask_until_ready() -> tuple[bool, str]:
    """
    Asks again and again until Audacity answers.

    Needed right after a start: the pipes open early, but a question sent then is never
    answered, so waiting longer for the same answer doesn't help.
    """
    print(f"       waiting up to {START_TIMEOUT:g} s until it answers ...")
    deadline = time.monotonic() + START_TIMEOUT
    while True:
        try:
            return ask_once(START_TRY_TIMEOUT)
        except AudacityError as error:
            if time.monotonic() >= deadline:
                raise AudacityError(
                    f"Audacity was started, but did not answer within {START_TIMEOUT:g} s.\n"
                    f"  Last try: {error}"
                ) from error
            print("       no answer yet, asking again ...")
            time.sleep(0.5)


def test_connection(timeout: float, started: bool) -> None:
    ok, answer = ask_until_ready() if started else ask_once(timeout)
    if not ok:
        raise AudacityError(f"Audacity refused the test command: {answer}")
    print("[OK]   Audacity answers")
    print(f"\nConnected. Tracks in the open project:\n{answer}")


# -----------------------------------------------------------------------------------------
#   command line
# -----------------------------------------------------------------------------------------
def positive_seconds(text: str) -> float:
    value = float(text)
    if not 0 < value <= 3600:
        raise argparse.ArgumentTypeError("must be between 0 and 3600 seconds")
    return value


def build_parser(config: dict) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Finds Audacity on this computer and connects to it.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "examples:\n"
            "  python scripts/audacity_link.py --connect               check and connect\n"
            "  python scripts/audacity_link.py --connect --timeout 15  wait longer\n"
            "  python scripts/audacity_link.py --connect --audacity-path D:/Apps/Audacity\n"
            "\n"
            "Settings: config.yaml (example: config.yaml.example); a flag overrides one run\n"
            "\n"
            "Preparing Audacity: docs/01-prepare-audacity.md"
        ),
    )
    parser.add_argument(
        "--connect", action="store_true",
        help="check each step, connect and ask for the track list; changes no audio",
    )
    # % is argparse's placeholder sign, so one in a path must be doubled
    path_now = str(config["audacity_path"] or "search automatically").replace("%", "%%")
    timeout_now = str(config["timeout"]).replace("%", "%%")
    parser.add_argument(
        "--audacity-path", metavar="PATH",
        help=f"Audacity.exe or its folder (now: {path_now})",
    )
    parser.add_argument(
        "--timeout", type=positive_seconds, metavar="SECONDS",
        help=f"how long to wait for an answer (now: {timeout_now})",
    )
    return parser


def main(argv: list[str]) -> int:
    parser = build_parser(current_config())
    args = parser.parse_args(argv)
    if not args.connect:
        parser.print_help()
        if argv:
            print("\nNothing run: add --connect to start, e.g. "
                  f"python scripts/audacity_link.py --connect {' '.join(argv)}")
        return 2 if argv else 0

    if sys.platform != "win32":
        print("[FAIL] this script supports Windows only for now")
        return 1

    try:
        settings = load_settings(args)
        started = ensure_running(settings["audacity_path"])
        ensure_pipes()
        test_connection(settings["timeout"], started)
    except AudacityError as error:
        print(f"[FAIL] {error}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
