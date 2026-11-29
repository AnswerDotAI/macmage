r"""Run commands under Imp.app, verify macOS TCC grants, and manage Imp-backed LaunchAgents.

macOS attaches TCC permissions to signed app bundles rather than scripts, so `macmage` delegates UI and permissions through Imp (`~/Applications/Imp.app`). `Imp` and its async twin `aimp` convert keyword arguments into CLI flags (underscores become hyphens, `True` emits a bare flag, and sequences expand into repeated arguments). `agent` and `unagent` manage `~/Library/LaunchAgents/*.plist` jobs running under Imp. Functions raise `ImpError` when Imp is missing or lacks a required grant, and `subprocess.TimeoutExpired` / `TimeoutError` on timeouts.
"""
# - order: 8
# - title: Imp and LaunchAgents

from fastcore.utils import *
from fastcore.aio import athreaded
import asyncio, ctypes, plistlib, subprocess
from .util import wait_until

__all__ = ['ImpError', 'app_path', 'launcher', 'install_msg', 'Imp', 'aimp', 'as_imp', 'need', 'aneed', 'imp_check', 'agent_state', 'agent', 'unagent']

app_path = Path.home()/'Applications/Imp.app'
launcher = app_path/'Contents/MacOS/Imp'
install_msg = 'curl -fsSL https://raw.githubusercontent.com/AnswerDotAI/imp/main/install.sh | sh'

_libc = ctypes.CDLL(None)
_libc.responsibility_get_pid_responsible_for_pid.argtypes = [ctypes.c_int]
_libc.responsibility_get_pid_responsible_for_pid.restype = ctypes.c_int


"""## Running Imp and checking permissions"""

def Imp(
    *args, # Command and positional arguments for Imp, after any flags
    input:str=None, # Optional text fed to stdin (used by `--show`)
    timeout:float=5, # Seconds before killing Imp (`None` blocks for wisps and grants)
    **flags, # Imp flags ahead of `args`: underscores become hyphens, `True` emits a bare flag, and lists/tuples expand into repeated values
)->subprocess.CompletedProcess: # Completed Imp process with decoded stdout and stderr
    "Run Imp synchronously with `flags` and `args`, capturing decoded stdout and stderr."
    if not launcher.exists(): raise ImpError(f'Imp is not installed: {install_msg}')
    return subprocess.run(_argv(*args, **flags), capture_output=True, text=True, input=input, timeout=timeout)


async def aimp(
    *args, # Command and positional arguments for Imp, after any flags
    input:str=None, # Optional text fed to Imp's stdin (used by `--show`)
    timeout:float=None, # Seconds before killing Imp (`None` blocks for wisps and grants)
    **flags, # Imp flags ahead of `args`, formatted as in `Imp`
)->subprocess.CompletedProcess: # Completed Imp process with decoded stdout and stderr
    "Run Imp asynchronously without blocking the event loop, returning a `CompletedProcess`."
    if not launcher.exists(): raise ImpError(f'Imp is not installed: {install_msg}')
    argv = _argv(*args, **flags)
    p = await asyncio.create_subprocess_exec(*argv, stdin=asyncio.subprocess.PIPE if input is not None else None,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    try: out, err = await asyncio.wait_for(p.communicate(input.encode() if input is not None else None), timeout)
    except TimeoutError:
        p.kill()
        raise
    return subprocess.CompletedProcess(argv, p.returncode, out.decode(), err.decode())

class ImpError(RuntimeError):
    "Raised when Imp is missing, the process is not running under Imp, a required grant is missing, or a live wisp exits abnormally."


def _argv(*args, **flags):
    res = [str(launcher)]
    for k,v in flags.items():
        res.append(f'--{k.replace("_","-")}')
        if v is not True: res += [str(o) for o in v] if isinstance(v, (list,tuple)) else [str(v)]
    return res + [str(o) for o in args]






def _exe(pid):
    buf = ctypes.create_string_buffer(4096)
    return buf.value.decode() if _libc.proc_pidpath(pid, buf, 4096) > 0 else ''


def as_imp()->bool: # `True` when macOS attributes this process's TCC responsibility to Imp
    "Return whether macOS attributes this process to Imp (deciding whose permissions apply)."
    rpid = _libc.responsibility_get_pid_responsible_for_pid(os.getpid())
    return _exe(rpid) == str(launcher.resolve())


_ok = set()


def need(
    *names:str, # Permission names accepted by `Imp --grant`
)->None:
    "Raise `ImpError` unless this process runs under Imp with every grant in `names`; caches verified grants per process."
    todo = [o for o in names if o not in _ok]
    if not todo: return
    if not as_imp(): raise ImpError(
        f'macmage needs {", ".join(todo)}, which only applies to processes run under Imp.\n'
        f'Run it as: {launcher} {sys.executable} ...\n'
        f'For the agent: macmage --install' + ('' if launcher.exists() else f'\nImp is not installed: {install_msg}'))
    missing = [o for o in todo if Imp(check=o).returncode != 0]
    if missing: raise ImpError(
        f'Imp has not been granted {", ".join(missing)}.\n'
        f'Run: Imp --grant {",".join(missing)}\n'
        'Then restart this process (for the agent: touch its config.py)')
    _ok.update(todo)


aneed = athreaded(need)
aneed.__doc__ = "Async `athreaded` variant of `need`: raise `ImpError` unless this process runs under Imp with `names` granted."


def _domain(): return f'gui/{os.getuid()}'
def _plist(label): return Path.home()/f'Library/LaunchAgents/{label}.plist'


def imp_check(
    *names:str, # Permission names accepted by `Imp --grant`
)->bool: # `True` when Imp is installed and holds every named grant
    "Return whether Imp itself holds all `names` grants (works even outside Imp)."
    if not launcher.exists(): return False
    return Imp(check=','.join(names)).returncode==0


"""## LaunchAgents"""

def agent(
    label:str, # launchd label and plist filename stem, e.g. `com.answerdotai.macmage`
    args:list, # Command to run under Imp, e.g. `[python, '-u', script]`
    workdir=None, # Optional working directory for the agent
    env:dict=None, # Optional environment variables
    stdout=None, # Optional stdout log path
    stderr=None, # Optional stderr log path
    keepalive:bool=True, # Restart the agent automatically when it exits
)->Path: # Path to the written `~/Library/LaunchAgents/<label>.plist`
    "Write and bootstrap a launchd agent running `args` under Imp so it inherits Imp's TCC grants."
    if not launcher.exists(): raise ImpError(f'Imp is not installed: {install_msg}')
    d = dict(Label=label, ProgramArguments=[str(launcher)]+[str(o) for o in args], RunAtLoad=True, KeepAlive=keepalive)
    if workdir: d['WorkingDirectory'] = str(workdir)
    if env: d['EnvironmentVariables'] = {k:str(v) for k,v in env.items()}
    if stdout: d['StandardOutPath'] = str(stdout)
    if stderr: d['StandardErrorPath'] = str(stderr)
    p = _plist(label)
    p.parent.mkdir(parents=True, exist_ok=True)
    unagent(label)
    p.write_bytes(plistlib.dumps(d))
    subprocess.run(['launchctl', 'bootstrap', _domain(), str(p)], check=True)
    return p
def unagent(
    label:str, # launchd label, e.g. `com.answerdotai.macmage`
)->None:
    "Stop the launchd agent named `label`, wait for it to unload, and remove its plist."
    quiet = dict(stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    gone = lambda: subprocess.run(['launchctl', 'print', f'{_domain()}/{label}'], **quiet).returncode
    subprocess.run(['launchctl', 'bootout', f'{_domain()}/{label}'], **quiet)
    wait_until(gone, 5)
    _plist(label).unlink(missing_ok=True)
def agent_state(
    label:str, # launchd label, e.g. `com.answerdotai.macmage`
)->tuple[Path, bool, str]: # `(plist_path, is_loaded, launchctl_output)`
    "Query launchd for `label`, returning its plist path, loaded status, and `launchctl print` output."
    r = subprocess.run(['launchctl', 'print', f'{_domain()}/{label}'], capture_output=True, text=True)
    return _plist(label), r.returncode==0, r.stdout




