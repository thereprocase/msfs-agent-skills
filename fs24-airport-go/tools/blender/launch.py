"""Find Blender and run a script in it. This file runs outside Blender; it is beside the scripts that run inside."""
import os
import re
import subprocess
import sys
from pathlib import Path

from fs24go.core import WorkspaceError

HERE = Path(__file__).resolve().parent
OLDEST = (4, 2)


def add_option(parser):
    parser.add_argument('--blender', metavar='FILE', help='the Blender program (default: the BLENDER variable, PATH, usual folders)')


def _version_in(path):
    found = re.search(r'(\d+)\.(\d+)', path.parent.name)
    return tuple(map(int, found.groups())) if found else (0, 0)


def _installed():
    """Blender programs in the usual folders, newest first."""
    places = []
    for variable in ('ProgramFiles', 'ProgramW6432'):
        if os.environ.get(variable):
            places += Path(os.environ[variable]).glob('Blender Foundation/Blender*/blender.exe')
    places += Path('/Applications').glob('Blender*.app/Contents/MacOS/Blender')
    for folder in ('/opt', '/usr/local', str(Path.home())):
        places += Path(folder).glob('blender-*/blender')
    places += [p for p in map(Path, ('/snap/bin/blender', '/var/lib/flatpak/exports/bin/org.blender.Blender')) if p.exists()]
    return sorted(set(places), key=_version_in, reverse=True)


def _is_program(path):
    """Only the program itself: a .bat or .cmd called blender could do anything."""
    return path.is_absolute() and path.is_file() and os.access(path, os.X_OK) and (sys.platform != 'win32' or path.name.lower() == 'blender.exe')


def _within(path, folders):
    """Is a file in one of these folders? The top of a disk does not count, or a shell started there would rule out everything."""
    real = path.resolve()
    return any(folder.parent != folder and real.is_relative_to(folder) for folder in (Path(f).resolve() for f in folders if f))


def _on_path(workspace):
    """Blender on PATH. Workspaces come from other people, so a program in one, or in the folder where the shell happens to be, is not run."""
    for folder in os.environ.get('PATH', '').split(os.pathsep):
        path = Path(folder.strip('"') or '.') / ('blender.exe' if sys.platform == 'win32' else 'blender')
        if not path.is_file():
            continue
        if not path.is_absolute() or _within(path, (Path.cwd(), workspace)):
            print(f'not used: {path.absolute()}, because it is in the current folder or in the workspace')
        elif _is_program(path):
            return str(path)
    return None


def find_blender(given=None, workspace=None):
    for source, name in (('--blender', given), ('the BLENDER variable', os.environ.get('BLENDER'))):
        if name:
            path = Path(name)
            if not _is_program(path):
                raise WorkspaceError(f'{source} names {name}; give the full path of the Blender program' + (' (blender.exe)' if sys.platform == 'win32' else ''))
            if _within(path, (workspace,)):
                raise WorkspaceError(f'{source} names a program inside the workspace; workspaces hold data, so it is not run')
            return str(path)
    found = _on_path(workspace) or next((str(p) for p in _installed() if _is_program(p) and not _within(p, (workspace,))), None)
    if not found:
        raise WorkspaceError('Blender was not found. Install 4.2 or later, or name it with --blender FILE or the BLENDER variable')
    return found


def has_blender():
    try:
        return bool(find_blender())
    except WorkspaceError:
        return False


def _workspace_of(file):
    """The workspace that a job file belongs to."""
    return next((folder for folder in Path(file).resolve().parents if (folder / 'airport.json').is_file()), None)


def _quiet_start():
    """Renders are long; a simulator or an editor on the same computer goes first."""
    if sys.platform == 'win32':
        return {'creationflags': subprocess.BELOW_NORMAL_PRIORITY_CLASS}
    return {'preexec_fn': lambda: os.nice(10)}


def run(script, arguments, blender=None, log=None):
    """Run tools/blender/SCRIPT. Returns the lines it printed with "GO " in front. A failure shows the end of Blender's own output."""
    program = find_blender(blender, _workspace_of(arguments[0]) if arguments else None)
    command = [program, '--background', '--factory-startup', '--python-exit-code', '3', '--python', str(HERE / script), '--', *map(str, arguments)]
    done = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace', **_quiet_start())
    if log:
        Path(log).write_text(done.stdout, encoding='utf-8')
    version = re.search(r'Blender (\d+)\.(\d+)', done.stdout)
    if version and tuple(map(int, version.groups())) < OLDEST:
        raise WorkspaceError(f'Blender {version[1]}.{version[2]} is too old; 4.2 or later is needed')
    if done.returncode:
        raise WorkspaceError(f'Blender stopped with code {done.returncode}:\n' + '\n'.join(done.stdout.strip().splitlines()[-15:]))
    return [line[3:] for line in done.stdout.splitlines() if line.startswith('GO ')]
