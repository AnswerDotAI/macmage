---
title: PIM, Media, and Imp
description: Contacts, calendars, reminders, photos, audio capture, transcription, and Imp permission management
order: 3
module: macmage
---

Contacts, calendars, reminders, photos, camera, microphone, and speech transcription all run through Apple's frameworks under Imp's permission grants (`Imp --grant contacts,calendars,reminders,photos,microphone,camera,speech`). All functions below are exported from `macmage` (except `aneed`, from `macmage.imp`).

## Contacts, calendars, and reminders

Store queries run blocking Cocoa APIs on a worker thread via `athreaded` so awaiting them never stalls hotkeys.

{{< doc contacts >}}

{{< doc contact >}}

{{< doc events >}}

{{< doc add_event >}}

{{< doc del_event >}}

{{< doc reminders >}}

{{< doc add_reminder >}}

{{< doc del_reminder >}}

## Photos, camera, and audio

`snap()`, `record()`, and `transcribe()` are natively async on the Cocoa run loop; outside the LaunchAgent, run them under `cfloop.run()`. `listen()` yields raw mono 16-bit PCM chunks synchronously until closed.

{{< doc photos >}}

{{< doc save_photo >}}

{{< doc snap >}}

{{< doc record >}}

{{< doc listen >}}

{{< doc transcribe >}}

## Imp and LaunchAgents

`Imp()` and its async twin `aimp()` invoke the signed Imp launcher, converting keyword arguments into CLI flags (underscores become hyphens). `agent()` and `unagent()` manage LaunchAgents running under Imp so background services inherit its macOS TCC grants.

{{< doc Imp >}}

{{< doc aimp >}}

{{< doc ImpError >}}

{{< doc as_imp >}}

{{< doc need >}}

{{< doc macmage.imp.aneed >}}

{{< doc imp_check >}}

{{< doc agent >}}

{{< doc unagent >}}

{{< doc agent_state >}}
