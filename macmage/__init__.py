r"""Terminal-native macOS automation agent, `@mage` cantrip decorator, and top-level re-exports.

`macmage` runs `$XDG_CONFIG_HOME/macmage/config.py` in a background macOS LaunchAgent under Imp so hotkeys, input watching, typing, UI wisps, and Apple frameworks inherit Imp's permission grants. Saving any `.py` file in the config directory reloads the agent automatically, and `$XDG_CONFIG_HOME/macmage/.env` loads before `config.py` without overwriting existing environment variables.

```python
@mage(keys='ctrl-alt-cmd-r', hold=True)
async def dictate():
    yield
    await type_text(await transcribe(await record(5)))
```

All public symbols from `macmage.keys`, `macmage.app`, `macmage.clip`, `macmage.ui`, `macmage.pim`, `macmage.media`, `macmage.imp` (except `aneed`), and `macmage.util` are re-exported at top level so user `config.py` files can import directly from `macmage`.
"""
# - order: 1
# - title: Agent and cantrips


from fastcore.utils import *
from fastcore.xdg import *
from fastcore.script import call_parse
from dotenv import load_dotenv
import asyncio, importlib.metadata, inspect, json, plistlib, re, select, threading, time, traceback
from .util import *
from .app import *
from .clip import *
from .keys import *
from .keys import _layout_cache, _quit_loop
from .ui import *
from .pim import *
from .media import *
from .imp import ImpError, agent, agent_state, Imp, aimp, imp_check, install_msg, launcher, unagent, as_imp, need


_name = 'macmage'
_label = f'com.answerdotai.{_name}'
_config_home, _state_home = xdg_config_home(), xdg_state_home()
_config_dir, _state_dir = _config_home/_name, _state_home/_name
_run_args = [str(Path(sys.executable).with_name('python')), '-u', str(Path(sys.executable).with_name(_name))]


def _log_exc(e, ctx):
    print(f'{time.strftime("%F %T")} macmage: unhandled exception in {ctx}', file=sys.stderr, flush=True)
    traceback.print_exception(e)


def mage(
    f=None, # Handler to wrap (`None` when used as `@mage(keys=...)`)
    *,
    keys:str|list=None, # Combo or list of combos (e.g. `'alt-`'` or `'ctrl-alt-cmd-t'`) to bind via `hotkey`
    hold:bool=False, # Treat `f` as an async generator: body before `yield` runs on press, rest on release
): # Wrapped handler (or partial decorator when `f` is `None`)
    r"""Wrap a cantrip handler so unhandled exceptions log to stderr instead of stopping the agent, optionally binding `keys` as a global hotkey.

    Raises `ValueError` if `hold=True` and `f` is not an async generator function.
    """
    if f is None: return partial(mage, keys=keys, hold=hold)
    # a wrapper is a generator (or async) function only by its own body's syntax, so the cases cannot share one body
    if hold:
        if not inspect.isasyncgenfunction(f):
            raise ValueError(f'A `hold` handler needs `async def` with a `yield`: {f.__name__} is not an async generator function')
        @functools.wraps(f)
        async def _f(*args, **kwargs):
            try:
                async for x in f(*args, **kwargs): yield x
            except Exception as e: _log_exc(e, f.__name__)
    elif inspect.iscoroutinefunction(f):
        @functools.wraps(f)
        async def _f(*args, **kwargs):
            try: return await f(*args, **kwargs)
            except Exception as e: _log_exc(e, f.__name__)
    else:
        @functools.wraps(f)
        def _f(*args, **kwargs):
            try: return f(*args, **kwargs)
            except Exception as e: _log_exc(e, f.__name__)
    for o in L(keys): hotkey(o, _f, hold=hold)
    return _f


def _watch_config(loop):
    "Reload on any config change: kqueue vnode events surface through the loop's own selector"
    global _watch_kq  # `select.kqueue` closes its fd when the object is collected, so a local here means watching a dead fd
    _watch_kq = select.kqueue()
    fds = [os.open(p, os.O_EVTONLY) for p in (_config_dir, *_config_dir.glob('*.py'))]
    flags = select.KQ_NOTE_WRITE | select.KQ_NOTE_ATTRIB | select.KQ_NOTE_RENAME | select.KQ_NOTE_DELETE
    events = [select.kevent(o, filter=select.KQ_FILTER_VNODE, flags=select.KQ_EV_ADD | select.KQ_EV_ONESHOT, fflags=flags) for o in fds]
    _watch_kq.control(events, 0)
    loop.add_reader(_watch_kq.fileno(), _quit_loop)  # `run` reloads on the main thread once its loop exits


def _load_config():
    loop = asyncio.get_running_loop()
    _watch_config(loop)
    sys.path.insert(0, str(_config_dir))
    try:
        load_dotenv(_config_dir/'.env', override=False)
        importlib.import_module('config')
    except Exception as e:
        _log_exc(e, 'config')
        # The panel is the answer to "did my save load?", as a task so the loop still runs and the
        # watcher's reload still works. The log already has the traceback, so a display failure
        # (e.g. Imp missing) must not take down the process that waits for the fix.
        async def _show(e):
            try: await show(f'macmage: config.py failed to load at {time.strftime("%T")}', ''.join(traceback.format_exception(e)))
            except Exception: pass
        loop.create_task(_show(e))


def _run():
    print(f'--- {time.strftime("%F %T")} macmage {importlib.metadata.version(_name)} started, watching {_config_dir} ---', file=sys.stderr, flush=True)
    threading.excepthook = lambda a: _log_exc(a.exc_value, f'thread {a.thread.name}')
    sys.excepthook = lambda t,v,tb: _log_exc(v, 'main thread')
    _config_dir.mkdir(parents=True, exist_ok=True)
    run_loop(_load_config)  # config registrations deliver via the main-thread loop (see DEV.md)
    stop_keys()  # execv skips atexit, and a Carbon loop dying mid-run shadows layout queries system-wide (see DEV.md)
    os.execv(_run_args[0], _run_args)

def _st_imp():
    "Whether Imp is installed and granted what the agent needs, asked of Imp so a terminal's own grants cannot answer"
    if not launcher.exists(): return False, f'Imp is not installed: {install_msg}'
    if not imp_check('accessibility'): return False, 'Imp lacks accessibility: run Imp --grant accessibility'
    return True, 'installed, with accessibility granted'


def _st_agent(p, loaded, txt):
    "Whether launchd has the agent loaded"
    if not p.exists(): return False, f'no plist at {p}: run macmage --install'
    if not loaded: return False, f'{_label} is not loaded: run macmage --install'
    pid = re.search(r'pid = (\d+)', txt)
    return True, f'{_label} loaded' + (f', pid {pid[1]}' if pid else '')


def _st_paths(p):
    "Whether the programs the plist names still exist, which a moved virtual environment breaks silently"
    if not p.exists(): return False, 'no plist to read' 
    args = plistlib.loads(p.read_bytes())['ProgramArguments']
    gone = [o for o in args if o.startswith('/') and not Path(o).exists()]
    if gone: return False, f'the plist names missing programs ({", ".join(gone)}): run macmage --install'
    return True, 'every program the plist names exists'


def _st_config():
    "Whether config.py exists, and whether it has raised since it was last edited"
    cfg, log = _config_dir/'config.py', _state_dir/'stderr.log'
    if not cfg.exists(): return False, f'no {cfg}'
    markers = [line[:19] for line in log.read_text().splitlines() if line.endswith(' macmage: unhandled exception in config')] if log.exists() else []
    if markers and time.mktime(time.strptime(markers[-1], '%Y-%m-%d %H:%M:%S')) > cfg.stat().st_mtime:
        return False, f'config.py raised at {markers[-1]}, since its last edit: see {log}'
    return True, f'{cfg}, with no error logged since its last edit' 


def _st_layout():
    "Whether a keyboard layout map is cached, since querying one can fail for seconds at a time"
    if not _layout_cache.exists(): return False, f'nothing cached at {_layout_cache}: run macmage --install'
    n = len(json.loads(_layout_cache.read_text()))
    return n>40, f'{n} keys cached at {_layout_cache}'


def _status():
    "Report on everything the agent needs, exiting 1 if any of it is missing"
    p,loaded,txt = agent_state(_label)
    res = dict(imp=_st_imp(), agent=_st_agent(p, loaded, txt), paths=_st_paths(p), config=_st_config(), layout=_st_layout())
    for k,(ok,msg) in res.items(): print(f'{"ok  " if ok else "FAIL"} {k}: {msg}')
    sys.exit(0 if all(ok for ok,_ in res.values()) else 1)


def _install():
    for o in (_config_dir, _state_dir): o.mkdir(parents=True, exist_ok=True)
    char2vk()  # seed the layout cache: the agent's first query can hit a system-wide flake window lasting longer than its retry budget, with nothing yet to fall back on
    env = dict(XDG_CONFIG_HOME=_config_home, XDG_STATE_HOME=_state_home)
    p = agent(_label, _run_args, workdir=_config_dir, env=env, stdout=_state_dir/'stdout.log', stderr=_state_dir/'stderr.log')
    print(f'Installed {p}')


def _uninstall():
    unagent(_label)
    print(f'Uninstalled {_label}. Imp.app and its permission grants are shared, so they stay.')


@call_parse
def main(
    install:bool=False, # Install and start the LaunchAgent
    uninstall:bool=False, # Stop the LaunchAgent and remove its plist
    status:bool=False, # Report on the agent, its permissions, and its configuration
)->None:
    "Run MacMage in the foreground or manage its LaunchAgent (`--install`, `--uninstall`, `--status`)."
    (_install if install else _uninstall if uninstall else _status if status else _run)()
