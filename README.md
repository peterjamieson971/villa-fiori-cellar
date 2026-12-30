# Villa Fiori Cellar

A Home Assistant add-on for the Villa Fiori wine cellar: depots and shelf barcodes, stock in and out with a barcode scanner, wine details read from a label photo by Claude, a guest wine menu for the bar, and tablets that switch roles from the kitchen tablet.

## Install

1. In Home Assistant, go to **Settings → Add-ons → Add-on Store → ⋮ → Repositories** and add `https://github.com/peterjamieson971/villa-fiori-cellar`.
2. Install **Villa Fiori Cellar**.
3. On its **Configuration** tab set:
   - `admin_pin`: the PIN for admin screens (depots, displays, settings).
   - `ha_url`: Home Assistant's address on the home network, e.g. `http://192.168.1.95:8123`.
   - `app_url`: the same host on port 8765, e.g. `http://192.168.1.95:8765`. Displays open this.
   - `ai_task_entity`: the Claude AI task entity used to read labels.
   - `notify_service`: where offline alerts go, e.g. `notify.mobile_app_peters_iphone_14`.
4. Start it. **Cellar** appears in the sidebar for admins.

## Concepts

- **Depot**: a place bottles live, either **fridge** storage or **dry** storage (a rack or stand).
- **Shelf**: a location inside a depot. Each shelf has its own Code 128 barcode (`VFC-S0001`, …). Scanning a shelf tells you which depot and shelf it is and what's on it.
- **Wine**: a product (producer, wine, vintage) with an optional EAN barcode, price and tier (House, Good, Special, Private).
- **Bottle**: one physical bottle of a wine, sitting on a shelf.
- **Display**: a screen (kitchen tablet, bar iPad, bar handheld, guest room tablet) that follows a **role**.

## Roles

| Role | Shows |
| --- | --- |
| Kitchen | The Kitchen dashboard in Home Assistant |
| Bar – guest menu | The guest wine list, filtered by the guest level; no prices |
| Bar – service | Stock in, take out and move, with the scanner |
| Guest room | The guest room dashboard (set its address under Settings) |
| Standby | Clock on a dark screen |
| Off | Screen off on Fully Kiosk tablets; black on others |

Closing the bar (the switch in the header) puts every bar-role display on Standby until it reopens.

## Adding a display

1. On the device, open `app_url/d` (e.g. `http://192.168.1.95:8765/d`). It shows a four-letter code.
2. On the kitchen tablet: **Cellar → Displays → Set up**, name it, choose its type and usual role.
   - **Android with Fully Kiosk**: choose the matching Fully Kiosk tablet so Home Assistant can wake, sleep and reload it. Set Fully's start URL to the launcher address.
   - **iPad**: open the launcher in Safari, **Share → Add to Home Screen**, open it from there, then lock it with **Guided Access**. Set Auto-Lock to Never while it's on charge.
3. For displays that take dashboard roles (Kitchen, Guest room), sign in to Home Assistant once on that device with its own non-admin user.

### Coming back from a dashboard role

Add `app_url/role-watcher.js` as a Lovelace resource (**Settings → Dashboards → ⋮ → Resources**, type *JavaScript module*). On a display, it notices when its role changes and returns to the launcher. Browsers that were never a display ignore it.

## Development

```
pip install fastapi uvicorn httpx python-multipart
cd villa_fiori_cellar
CELLAR_DATA_DIR=/tmp/cdata CELLAR_MEDIA_DIR=/tmp/cmedia CELLAR_HA_MOCK=1 \
  python -m uvicorn app.main:app --port 8099
```

`CELLAR_HA_MOCK=1` logs Home Assistant calls instead of sending them and returns a sample wine for label reads. Put an `options.json` with `admin_pin` in the data folder to test the PIN.

## Villa Fiori Heating

Room-by-room heating on top of the Hive: choose the thermometer that runs the heating, set a weekly schedule, and let it drive the boiler (or just watch first). See `villa_fiori_heating/CHANGELOG.md`.

## Villa Fiori House Tools

Read-only tools for a Claude assistant in Home Assistant: what the house is doing, history, why something happened, heating and gas, automations and problems. Home Assistant's built-in Model Context Protocol Client connects to it over the add-on network at a private address; no port is published.
