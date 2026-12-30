# Changelog

## 0.3.1

- Approvals can be answered on this add-on's page. Tapping the phone message opens it; pressing and holding the message still works. Set `page_url` to the page's path.
- The page only answers the Home Assistant users listed in `page_users` (user ids). Approving on the page needs that to be set.
- Fix: asking for the same thing again now really sends a new message, with a new 5 minutes. Requests read in plain words.

## 0.3.0

- Recent chats: the assistant can look back at what was said and answered in the last two weeks, so opening a new chat doesn't start from nothing. Only its own chats, with anything that looks like a password or code left out. See them or delete them on this add-on's page.

## 0.2.3

- Memory: listing the notes no longer copies them into the activity log.

## 0.2.2

- Memory: looks at the live notes before saying what it does or doesn't remember.

## 0.2.1

- Memory. The assistant keeps short notes between chats, saved only when asked or corrected, and can look up the house notes.
- Everything it remembers is on this add-on's page, to change or delete. Passwords, PINs, codes and card numbers are refused, and notes never change what needs approval.
- Fewer needless approvals: a watchdog that reloads something when it goes offline no longer holds up ordinary use of that thing.

## 0.2.0

- The assistant can now control lights, lamps, blinds, TVs, music, heating, house mode, guest rooms, the shopping list and the house's own scripts and scenes.
- Every change goes through one gate. Opening a garage or door, anything that could blind a camera, restarts, deletions, appliances and announcements need approval on a phone (Approve or Deny, with Face ID, within 5 minutes). Locks, alarms, the network and passwords are never allowed.
- Scripts, scenes and automations are opened up and judged by what's inside them, including what they set off elsewhere. Anything that can't be read counts as needing approval.
- Set `approver_notify` to the phone's notify action, for example `notify.mobile_app_my_phone`.

## 0.1.2

- TVs: asks each TV itself, and labels HDMI matrix outputs and casting copies so they are not mistaken for TVs.

## 0.1.1

- Problems: names a connection that is down once, instead of listing every device behind it as broken; adds dates.

## 0.1.0

- First version. Read-only tools for the Claude assistant: what the house is doing, finding things, history, why something happened, heating and gas, automations, problems, weather and lists.
