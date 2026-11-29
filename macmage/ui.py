r"""Notifications, dialogs, floating wisps, and local system sounds.

Because macOS restricts Notification Center and windows to bundled apps, all UI coroutines delegate to Imp. `badge` shows a non-focus-stealing corner lamp for an `async with` block; `keywisp` opens a live web panel that receives keyboard input without unfocusing the active app. `tone` plays a sound locally without Imp.

```python
await notify('macmage', 'build finished')
async with badge('0:00') as b:
    await b.set('0:05')
tone('Glass')
```

Panel functions accept an optional Imp `--frame` spec (`tr`, `tl`, `br`, `bl`, `400x300`, or `400x300@tr`). Wisps raise `ImpError` if Imp is missing or exits abnormally, and `pick` / `KeyWisp.eval` raise `ValueError` for invalid inputs (more than 36 items or multi-line JavaScript).
"""
# - order: 5
# - title: Notifications and wisps

import asyncio, json
from contextlib import asynccontextmanager, suppress

from AppKit import NSSound

from .imp import ImpError, aimp as _imp, _argv

__all__ = ['notify', 'alert', 'pick', 'show', 'web', 'tone', 'badge', 'Badge', 'keywisp', 'KeyWisp']


def _frame(frame): return dict(frame=frame) if frame else {}


"""## Notifications, dialogs, and sound"""



async def notify(
    title:str, # Bold heading line
    body:str='', # Notification body text
)->bool: # `True` if Notification Center accepted the notification
    "Post a macOS notification using Imp's `notifications` grant."
    return (await _imp(notify=(title, body))).returncode == 0


async def alert(
    title:str, # Bold heading line
    body:str='', # Message body text
    *buttons:str, # Button titles left to right (defaults to a single `OK` button)
)->int: # Zero-based index of the pressed button
    "Show a modal alert box and return the pressed button's index."
    return (await _imp(alert=(title, body, *buttons))).returncode


def _pick_keys(items):
    "Labels and key chars from `_` markers: `('_edit',)` -> `['edit'], 'e'`; the unmarked get spare digits, then letters"
    labels, keys, used = [], [], set()
    for o in items:
        i = str(o).find('_')
        k = str(o)[i+1].lower() if 0 <= i < len(str(o))-1 else None
        labels.append(str(o)[:i] + str(o)[i+1:] if k else str(o))
        keys.append(k if k and k not in used else None)
        used.update(keys[-1] or ())
    spares = (d for d in '0123456789abcdefghijklmnopqrstuvwxyz' if d not in used)
    keys = [k or next(spares, None) for k in keys]
    if None in keys: raise ValueError('more than 36 items need `_` keys; only digits and letters exist')
    return labels, ''.join(keys)


async def pick(
    title:str, # Panel title
    items:list, # Choices; an item's first `_` claims the next character as its key, and unmarked items get spare digits then letters (at most 36)
    frame:str=None, # Imp `--frame` spec
)->int|None: # Zero-based index of the chosen item, or `None` when dismissed
    "Show a key-driven menu and return the chosen index, or `None` when dismissed."
    labels, keys = _pick_keys(items)
    r = await _imp(pick=(title, '--keys', keys, *labels), **_frame(frame))
    return int(r.stdout) if r.returncode == 0 else None


async def show(
    title:str, # Panel title
    text:str, # Monospaced, selectable text to display
    frame:str=None, # Imp `--frame` spec
)->None:
    "Show text in a scrollable panel until dismissed."
    await _imp(show=title, input=text, **_frame(frame))

def tone(
    name:str='Glass', # System sound name from `/System/Library/Sounds`
)->None:
    "Play a short local system sound synchronously; unknown names do nothing."
    if (s := NSSound.soundNamed_(name)): s.play()


async def web(
    target:str, # URL or local HTML file path to display
    title:str='macmage', # Panel title
    frame:str=None, # Imp `--frame` spec (`tr|tl|br|bl`, `WxH`, or `WxH@corner`)
)->None:
    "Show a web page or local HTML file in a wisp panel until dismissed."
    await _imp(web=(title, str(target)), **_frame(frame))

"""## Live wisps"""

@asynccontextmanager
async def badge(
    text:str='', # Initial badge text
    title:str='macmage', # Panel title
    frame:str='tr', # Imp `--frame` spec for badge placement
): # Yields a `Badge` handle for the `async with` block
    "Display a floating, non-focus-stealing corner lamp for the duration of an `async with` block."
    p = await asyncio.create_subprocess_exec(*_argv(show=title, live=True, frame=frame), stdin=asyncio.subprocess.PIPE)
    b = Badge(p)
    try:
        if text: await b.set(text)
        yield b
    except BaseException:
        with suppress(BrokenPipeError, ConnectionResetError): p.stdin.close()
        await p.wait()
        raise
    else:
        with suppress(BrokenPipeError, ConnectionResetError): p.stdin.close()
        await _wisp_done(b)

class Badge:
    "Live corner-lamp handle yielded by `badge`: `set` replaces its text and `dismissed` turns `True` if closed by the user."
    def __init__(self,
        p, # Running `asyncio.subprocess.Process` for the Imp live panel
    ): self.p, self.dismissed = p, False
    async def set(self,
        text:str, # Replacement text for the badge
    )->None:
        "Replace the badge text; becomes a no-op once the user dismisses the panel."
        if self.dismissed: return
        try:
            self.p.stdin.write(f'{text}\n'.encode())
            await self.p.stdin.drain()
        except (BrokenPipeError, ConnectionResetError): await _wisp_done(self)


async def _wisp_done(w):
    "Record a person's dismissal, and expose every other abnormal Imp exit"
    await w.p.wait()
    w.dismissed = w.p.returncode == 2
    if w.p.returncode not in (0, 2): raise ImpError(f'Imp {type(w).__name__} exited with status {w.p.returncode}')



@asynccontextmanager
async def keywisp(
    target:str, # URL or local HTML file path to display
    title:str='macmage', # Panel title
    frame:str=None, # Imp `--frame` spec (`tr|tl|br|bl`, `WxH`, or `WxH@corner`)
): # Yields a ready `KeyWisp` handle for the `async with` block
    "Open a live web wisp that receives keyboard input without unfocusing the current application."
    p = await asyncio.create_subprocess_exec(*_argv(web=(title, str(target)), live=True, key=True, **_frame(frame)),
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE)
    w = KeyWisp(p)
    try:
        await w._ready()
        yield w
    except BaseException:
        with suppress(BrokenPipeError, ConnectionResetError): p.stdin.close()
        await p.wait()
        raise
    else: await w.close()

class KeyWisp:
    "Live web panel handle yielded by `keywisp`: call `eval` or `call` to drive the page, iterate `messages` for posted values, and inspect `dismissed`."
    def __init__(self,
        p, # Running `asyncio.subprocess.Process` for the Imp web wisp
    ): self.p, self.dismissed = p, False
    async def _ready(self):
        "Wait until the page is loaded and its functions are safe to call"
        line = await self.p.stdout.readline()
        if not line:
            await self.p.wait()
            raise ImpError(f'Imp exited before the key wisp was ready (status {self.p.returncode}); update Imp')
        try: event = json.loads(line)
        except json.JSONDecodeError as e: raise ImpError('Imp does not support the key wisp protocol; update Imp') from e
        if event != {'kind': 'ready'}: raise ImpError(f'Imp sent {event!r} before the key wisp was ready')
    async def eval(self,
        js:str # One line of JavaScript to evaluate in the page
    ):
        "Evaluate one line of JavaScript; a dismissed panel makes later calls no-ops"
        if '\n' in js or '\r' in js: raise ValueError('keywisp.eval needs one line of JavaScript')
        if self.dismissed: return
        try:
            self.p.stdin.write((js+'\n').encode())
            await self.p.stdin.drain()
        except (BrokenPipeError, ConnectionResetError): await _wisp_done(self)
    async def call(self,
        fn:str, # Name of a global page function
        *args # Its JSON-serializable arguments
    ):
        "Call the global page function `fn` with JSON-serializable `args`"
        await self.eval(f"globalThis[{json.dumps(fn)}]({', '.join(json.dumps(a) for a in args)})")
    async def messages(self):
        "Values posted with webkit.messageHandlers.imp.postMessage, until the wisp closes"
        while line := await self.p.stdout.readline():
            event = json.loads(line)
            if event.get('kind') != 'message': raise ImpError(f'unknown Imp key wisp event: {event!r}')
            yield event.get('value')
        await _wisp_done(self)
    async def close(self):
        "Close the panel and wait for Imp to finish"
        with suppress(BrokenPipeError, ConnectionResetError): self.p.stdin.close()
        await _wisp_done(self)


