---
title: Hotkeys and Input
description: Global hotkeys, leader modes, hold modifiers, key watching, and synthetic typing
order: 1
module: macmage
---

`macmage` dispatches global hotkeys on an `asyncio` loop over `cfloop`. All symbols below are exported at top level from `macmage` (as well as `macmage.keys` and `macmage.util`).

## Hotkeys and cantrips

Use `@mage` in `config.py` to wrap a handler with exception logging and optionally register it as a hotkey. Carbon hotkeys (`hotkey`) require no macOS permission and suppress the bound keystroke system-wide. Pass `hold=True` on an async generator to run code before `yield` on key-down and after `yield` on key-up.

```python
@mage(keys='ctrl-alt-cmd-r', hold=True)
async def dictate():
    yield
    await type_text(await transcribe(await record(5)))
```

{{< doc mage >}}

{{< doc hotkey >}}

{{< doc unhotkey >}}

## Leader modes and hold modifiers

`leader()` binds one trigger combination to capture the next keystroke from a keymap, exiting on `escape` or timeout. `holdmod()` watches bare modifier keys (`'ropt'`, `'lshift'`, `'rcmd'`, `'fn'`) via an event tap; it requires Accessibility permission and does not suppress the key.

{{< doc leader >}}

{{< doc unleader >}}

{{< doc holdmod >}}

{{< doc unholdmod >}}

## Synthetic typing and key watching

Sending synthetic keystrokes (`press`, `type_text`) and observing all system keystrokes (`watch`) require Accessibility permission.

{{< doc press >}}

{{< doc type_text >}}

{{< doc watch >}}

{{< doc unwatch >}}

## Helpers

Standalone scripts running outside the LaunchAgent wrap setup in `run_loop()`. Call `stop_keys()` before `os.exec*`, which bypasses `atexit`.

{{< doc run_loop >}}

{{< doc stop_keys >}}

{{< doc parse_combo >}}

{{< doc char2vk >}}

{{< doc mods_clear >}}

{{< doc wait_until >}}
