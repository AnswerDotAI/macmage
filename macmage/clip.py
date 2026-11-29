r"""Read, replace, transform, and watch the macOS clipboard as plain text.

```python
map_clip(str.strip)
```

None of these functions require macOS permissions. `set_clip` drops rich formats so styled text pastes plain. `watch_clip` polls `NSPasteboard.changeCount()` every 0.5 seconds, skips entries marked concealed or transient (such as password-manager copies), and requires a running `asyncio` event loop (the agent's loop or `cfloop.run`). `unwatch_clip` raises `ValueError` if `fn` is not currently registered.
"""
# - order: 4
# - title: Clipboard

import asyncio


from AppKit import NSPasteboard, NSPasteboardTypeString

from .keys import _dispatch

__all__ = ['get_clip', 'set_clip', 'map_clip', 'watch_clip', 'unwatch_clip']

# The convention password managers use to mark copies that must not be recorded
_SKIP = {'org.nspasteboard.ConcealedType', 'org.nspasteboard.TransientType'}


def get_clip()->str|None: # Plain text currently on the clipboard, or `None` when none is present
    "Return the clipboard's plain text, or `None` when it holds no string."
    return NSPasteboard.generalPasteboard().stringForType_(NSPasteboardTypeString)


def set_clip(
    s:str, # Text to place on the clipboard
)->None:
    "Replace the clipboard with `s`, clearing other representations so styled text pastes plain."
    pb = NSPasteboard.generalPasteboard()
    pb.clearContents()
    pb.setString_forType_(s, NSPasteboardTypeString)


def map_clip(
    f:callable, # Function called with the clipboard text; its return value replaces the clipboard
)->None:
    "Replace the clipboard with `f` applied to its text, doing nothing when it holds no string."
    if (s := get_clip()) is not None: set_clip(f(s))


_clip_watchers = []


async def _clip_poll(
    last:int # The pasteboard's changeCount when watching began, read before this task starts so no change can hide in the gap
):
    # There is no clipboard-change notification on macOS; polling `changeCount` is the
    # sanctioned mechanism, and the check is microseconds.
    pb = NSPasteboard.generalPasteboard()
    while _clip_watchers:
        await asyncio.sleep(0.5)
        c = pb.changeCount()
        if c == last: continue
        last = c
        if _SKIP & set(pb.types() or ()): continue
        if (s := get_clip()) is None: continue
        for f in list(_clip_watchers): _dispatch(f, s)


def watch_clip(
    fn:callable, # Handler called with new clipboard text on each change; may be `async def`
): # Returns `fn` unchanged for use as a decorator
    "Report clipboard changes to `fn`, skipping copies marked concealed or transient."
    loop = asyncio.get_running_loop()
    _clip_watchers.append(fn)
    if len(_clip_watchers) == 1: loop.create_task(_clip_poll(NSPasteboard.generalPasteboard().changeCount()))
    return fn


def unwatch_clip(
    fn:callable, # Handler previously passed to `watch_clip`
)->None:
    "Stop reporting clipboard changes to `fn`; the poll task exits once no watchers remain."
    _clip_watchers.remove(fn)
