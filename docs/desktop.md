---
title: Desktop, Clipboard, and UI
description: Control apps and clipboard, and show notifications, dialogs, badges, and web wisps through Imp
order: 2
module: macmage
---

Application launching, plain-text clipboard access, and transient UI panels ("wisps") are exported at top level from `macmage` (and from `macmage.app`, `macmage.clip`, and `macmage.ui`).

## Applications

`open_url()`, `open_app()`, and `frontmost()` need no permission. `tell()` runs AppleScript against a target app through Imp using its `automation:<bundle_id>` grant.

{{< doc open_url >}}

{{< doc open_app >}}

{{< doc frontmost >}}

{{< doc tell >}}

## Clipboard

All clipboard helpers work on plain text. `watch_clip()` skips entries marked concealed or transient (such as password-manager copies) and must be called while an event loop is running.

```python
map_clip(str.strip)
```

{{< doc get_clip >}}

{{< doc set_clip >}}

{{< doc map_clip >}}

{{< doc watch_clip >}}

{{< doc unwatch_clip >}}

## Notifications, wisps, and sound

Because macOS restricts Notification Center and windows to bundled apps, the UI coroutines delegate to Imp. `badge()` displays a non-focus-stealing corner lamp for an `async with` block; `keywisp()` opens a live web panel that receives keyboard input without unfocusing the current application. `tone()` plays a local system sound synchronously.

```python
await notify('macmage', 'build finished')
async with badge('0:00') as b:
    await b.set('0:05')
tone('Glass')
```

{{< doc notify >}}

{{< doc alert >}}

{{< doc pick >}}

{{< doc show >}}

{{< doc web >}}

{{< doc badge >}}

{{< doc keywisp >}}

{{< doc tone >}}
