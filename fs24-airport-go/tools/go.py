#!/usr/bin/env python3
"""One door to all tools of the fs24-airport-go skill. Usage: go.py COMMAND [--ws FOLDER] ...   go.py --help lists the commands."""
import argparse
import importlib
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fs24go.core import WorkspaceError  # noqa: E402

# Windows starts a program from the current folder before PATH. A workspace may come from somebody else, so switch that off.
os.environ['NoDefaultCurrentDirectoryInExePath'] = '1'

# Each module has COMMANDS = {name: (help, add_arguments(parser), run(args))}. run returns an exit code or None.
MODULES = ('project', 'layout', 'lights', 'lamps', 'pictures', 'package')


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='replace')
    parser = argparse.ArgumentParser(prog='go.py', description='Tools for making an MSFS 2024 airport, sprint by sprint.')
    sub = parser.add_subparsers(dest='command', required=True, metavar='COMMAND')
    for module in MODULES:
        for name, (text, add, run) in importlib.import_module(f'fs24go.{module}').COMMANDS.items():
            p = sub.add_parser(name, help=text, description=text)
            if name != 'new':
                p.add_argument('--ws', default='.', metavar='FOLDER', help='workspace folder (default: here)')
            add(p)
            p.set_defaults(run=run)
    args = parser.parse_args(argv)
    try:
        return args.run(args) or 0
    except WorkspaceError as error:
        print(f'go.py: {error}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
