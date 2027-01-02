# Changelog

## 0.7.6
- Before treating a radiator valve as shut, the app now asks the valve itself. A valve's "open" message can get lost, which left an open valve looking shut for hours and its room not counting. It asks after 3 minutes and every 5 minutes until the valve opens or the room is warm.
- Radiator valves are kept opening 0.4° below their target. A firmware update or re-pairing resets a valve to a full degree, which is later than the boiler's own rule; the app now puts it right within a minute and logs it. Setting: valve_opens_at.
- The safety net temperature shows its half degree in Settings (17.5° was shown as 18°).

## 0.7.5
- The boiler no longer runs for a room whose radiator valve is shut. A cold room's valve gets 15 minutes to open; after that the room stops counting, and Home and Rooms say which valve to check and why. Heat carries on as soon as the valve opens.
- A room whose valve has closed just short of its target now counts as warm enough, instead of holding the boiler on for the last fraction of a degree.
- New room type, "Only when very cold": the room never counts as one of the smaller rooms, and only turns the boiler on below the minimum (14° by day, 10° at night). It still warms up whenever the boiler is on for other rooms.

## 0.7.4
- Fix: a room temperature changed by hand is kept when the app restarts. Before, a restart put the room back on the plan.
- Floor plan: shows each TV itself instead of its HDMI matrix output, so a TV that's on shows as on. Adds the TV in Alison's office.

## 0.7.3
- Fix: a room at a steady temperature stopped counting after 90 minutes, because Home Assistant ignores repeated Zigbee readings. The app now looks at everything the thermostat and valve report, and a room only stops counting after 4 hours with no change at all (setting: room_stale_minutes).

## 0.7.2
- Rooms: lock or unlock the dial on each radiator valve (the SONOFF child lock), plus Lock all / Unlock all at the top of the screen. A locked valve ignores its own dial and buttons; the app and screens can still change it.

## 0.7.1
- Reviews use their own Home Assistant AI task (ai_task.claude_heating_review, Claude Sonnet 5.6) with room for a full answer. The task can be changed in settings (review_entity).

## 0.7.0
- New Claude tab. Claude reviews the heating at 07:05, 13:05, 18:05 and 22:05 (and on request), through Home Assistant's Claude AI task.
- Each review shows what Claude looked at, what it noticed (with the numbers), and what it decided.
- Suggestions can be applied with one tap (only plan settings and room switches, within safe limits) or dismissed with a reason. Jobs for Peter can be acknowledged, marked done or dismissed with a reason.
- Claude sees open items and every earlier answer, with reasons, at the next review, so it doesn't repeat itself. It never changes anything on its own.
- Ask Claude a question about the heating from the same screen.
- Home shows a Claude card with the latest headline and how many things are waiting.

## 0.6.2
- Rooms: a 'Hold manually' button on each room. A held room keeps whatever it's set to through plan changes until 'Back to plan' is pressed. A change made without holding still lasts until the next plan change, as before.

## 0.6.1
- Energy: days before the gas meter or boiler started reporting show as no data rather than zero; the week-on-week comparison waits for two full weeks.

## 0.6.0
- New screens built around the rooms: Home, Rooms, Plan, Energy, Settings.
- Home: whether the boiler is wanted and by which rooms, every room at a glance, gas and boiler hours today, guest room switches.
- Rooms: each room can be switched off (held at 16°, never turns the boiler on), has an occupied switch if it is a guest room, and a choice of which thermometer judges it.
- Plan: day and night times and temperatures, the empty guest room and heating-off temperatures, and the frost floors.
- Energy: gas per day against outside temperature, boiler hours, and gas per cold degree so weeks can be compared fairly.
- The one-thermometer mode and the weekly schedule move to Settings as the backup.

## 0.5.4

- Borrowed room sensors (`room_sensors`) can now be set through the settings API. The snug now uses the dining room thermostat until it has its own.

## 0.5.3

- **Each guest room has its own occupied switch** (input_boolean.guest_room_1_occupied and input_boolean.guest_room_2_occupied). An empty guest room holds the set-back temperature even while other guests are staying.
- The set-back for empty guest rooms is now 16° (was 14°).

## 0.5.2

- **Night frost floor for smaller rooms** (10° by default, 21:30–06:00). The utility no longer turns the boiler on overnight unless it drops below 10°. The 14° floor still applies by day. Both are in Settings.

## 0.5.1

- Fixed the floor plan's Back button showing where it can't work (the kitchen Nest Hub). The hub's own Back button takes you back instead.

## 0.5.0

- **Live floor plan** at /floorplan: the house in 3D (or flat), ground and first floor. Each room is coloured by heat, lights, or TV and music.
  - Tap a room to see its temperature, its plan, and what's on. Change its target if it has a valve, and switch its lights.
  - TVs, Velux windows and the garage door are shown but not controlled from the plan.
- **Smaller room frost floor** (14° by default): a smaller room colder than this turns the boiler on by itself, so the utility can't get too cold.
- Plainer wording for how main and smaller rooms decide when the boiler runs.

## 0.4.1

- **The snug is a room,** using its Velux sensor as its thermostat until it has its own. As a main room, it fires the boiler on its own when it's below its plan.
- **Rooms with a thermometer but no valve yet** (the snug, office and bar) now ask for heat against their plan. Their radiators are always open.
- When the snug's valve is fitted ("Snug Radiator"), it joins the same room and keeps using the Velux sensor until a "Snug Thermostat" is added.

## 0.4.0

- **Comfort plan.** Rooms are comfortable all day and cool overnight. All times and temperatures can be changed on the Schedule screen.
  - Main rooms (Majlis, office, snug, dining room): 20.5° from 06:00, 17° from 21:30.
  - Other rooms: 19° by day, 16° overnight.
  - **Guest rooms** (and the Jack and Jill shower room): 14° unless "Guests staying" is on. When it is, they follow the normal plan. The switch is on the Schedule screen (input_boolean.guests_staying).
  - **Primary suite:** 19° warm-up from 06:00 to 08:30, then 17° for the rest of the day and 16° overnight.
  - Each room's tile shows its plan, and the plan can be changed per room.
- **In control:** the app sets each radiator to its room's plan. A change made by hand, for example a guest using the guest screen, holds until the next change in the plan.
- **Watching:** radiators are left alone, but each room is judged against the plan, so the log shows how the plan would behave.
- Main rooms (the ones that fire the boiler on their own) are now just the Majlis, office, snug and dining room.

## 0.3.0

- **Rooms decide.** There's no lead thermometer any more.
  - Each room with a valve asks for heat when it drops 0.3° below its target, and stops when it's 0.2° above.
  - The boiler runs when a main room asks, or when two or more smaller rooms ask (adjustable).
  - Main rooms are the Majlis, snug, dining room, kitchen, bar, office, primary suite and Alison's office. Others are smaller rooms. Each room's tile has a button to change this.
- Minimum run and rest times still apply.
- If no room is reporting, the old thermometer choice takes over as a backup, and the Hive's safety setting stays underneath.
- Now screen: shows how many rooms want heat, which main and smaller rooms are asking, and why the boiler would or wouldn't run.
- Rooms screen: each tile shows "Wants heat", "Valve open" or "Warm enough", plus the main/smaller setting.
- Settings: choose the rooms or one thermometer, how many smaller rooms are needed, and the rooms' on/off margins.
- Still in Watch mode until switched to In control. The schedule currently drives only the backup thermometer; per-room schedules come next.

## 0.2.0

- New Rooms screen. Each room with a radiator valve or a room thermostat has a tile showing:
  - its temperature, read from the room thermostat where it has one, otherwise at the radiator;
  - humidity, and whether the valve is heating or shut;
  - the radiator's target, with − and + buttons;
  - battery levels.
  New valves and thermostats appear by themselves when they're named "<Room> Radiator" and "<Room> Thermostat".
- Now screen: a Radiators card shows each room's temperature and target, and which radiators are calling for heat.
- The activity log records when a radiator starts or stops calling for heat, when a room's target is changed, and when a valve or thermostat battery runs low (20% or under). This is watching only: the boiler still follows the chosen thermometer.
- Thermometers no longer lists the radiator valves or their at-the-radiator readings, and room thermostats show as "Kitchen Thermostat" rather than "Kitchen Thermostat Temperature".

## 0.1.3

- Rooms in use (watching only): the Majlis, Snug, Bar and Kitchen count as in use while any of their lights or media is on (a TV on, music playing; paused doesn't count).
- In the evening (17:00–23:30), a room with nothing on for 40 minutes is logged as "would turn it down 2°", and logged again when it's back in use. Daytime is left to the schedule. Nothing is changed yet: this builds a record to check the rule against how the rooms are used.
- Now screen shows each room's in-use state.

## 0.1.2

- Screens restyled to match the rest of the kitchen tablet: 72px header tiles (Back, Heating, mode), section tiles with icons and a green tick on the one you're on, tile-style quick changes, and thermometers shown as tiles with big readings.
- Schedule shows each day as a labelled 24-hour bar with a marker for now, and the times underneath.
- The 24-hour chart scales to the data it has, so a new install isn't a flat line at the right-hand edge.
- A thermometer holding a steady reading no longer shows as "not reporting" (it now uses when the device last reported, not when the value last changed).

## 0.1.1

- Rooms list: hide a thermometer you don't want to see; new thermometers (the Zigbee ones as they arrive) show up by themselves.

## 0.1.0

- First version of the heating app.
- Choose which thermometer runs the heating (the Hive in the hall, the Snug's Velux sensor, or any new one), with a backup if it stops reporting.
- Weekly schedule: each day is a list of times and temperatures; copy a day to the weekdays, weekend or every day.
- Boost: warmer for an hour or two, or until the next change; Away mode uses its own temperature.
- Three modes: Off (Hive on its own schedule), Watch (works out what it would do and logs it, changes nothing) and In control.
- In control the Hive is held in manual heat at a safety-net temperature (15° by default); when the chosen room needs heat it's asked for a 30-minute boost at 25°, renewed every 10 minutes. If the app stops, the boost runs out and the house sits at the safety net. Leaving control puts the Hive back on its own schedule.
- Minimum run and rest times so the boiler doesn't short-cycle; a 24-hour chart and an activity log.
- Serves itself at https://home.apj.me/heating/ (writes its own NGINX proxy snippet) and opens on the kitchen tablet with a Back button.
