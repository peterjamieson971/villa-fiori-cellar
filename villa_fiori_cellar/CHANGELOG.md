## 0.1.120

- New Rate & reorder button on the bar home, made for the kitchen tablet, with two tabs.
- Recently opened: every wine opened or finished in the last 60 days, the ones still to rate first. Give it one to five stars and say whether you would buy it again. Tap a star or an answer a second time to clear it. Bottles taken off as corrections don't count.
- What to buy: wines you'd buy again once there isn't an unopened one left, anything below its level, a keg when it's needed, and whatever you add by hand, grouped by the shop it came from. The shop, date and price come from the latest receipt; where there's no receipt you can set the shop. Change how many, tick things off as you buy them, or leave one off this time. An item leaves the list when a bottle of it goes into stock.
- Wines that have run out without an answer are listed underneath: would you buy it again?
- Our rating also shows on the wine's own page, in searches and in Wine reports (with a sort, and in the spreadsheet). Guests don't see it.
- The reorder list in the night's journal leaves out anything you've said you wouldn't buy again.

## 0.1.119

- New Tom's Picks: the wines we have that are on Tom Gilbey's list, with his rating (Class with Bells On, Class, Pass or Arse). It's a button on the Stock list and a filter and sort in Wine reports. His rating also shows beside the wine in every search, on its own page (with his review and a link) and on the handheld.
- New page to upload an export of his list (#/toms-list), made for the Mac. It cleans the file and removes duplicates, then shows what's new, what changed and what that does to our wines before anything is saved. An upload can be undone.
- Matching is careful: the maker, the telling words in the name, the type and roughly the vintage must all agree. Anything close is asked about, and the answer is remembered. A wine added later is rated straight away.
- Guests get a Tom's Picks filter with his best two ratings only. The guest menu is never told about a Pass or an Arse, or shown his reviews.
- Replaces "Match Tom's list" in Wine reports, where his emails were pasted in.

## 0.1.118

- New Stock check on the handheld's Scan screen. Scan a shelf label, choose that shelf or its whole depot, and scan every bottle. A large number counts down what's left, and a button lists the items still to scan. Scan one and set the number for a case, tap an item that has no barcode, or find it by photo. Scan the shelf's label again to finish it.
- The review shows only what doesn't match. A bottle found on the wrong shelf becomes a move, an extra one is added (or moved from where the records had it), and each missing bottle is asked about: drunk, a correction, or leave it. A new barcode can be photographed there and then.
- Nothing changes in stock until you tap Apply, and a whole check can be undone afterwards. The count is saved as you go: Pause, serve an order, and Resume from the Scan screen.
- If stock changes on a shelf after you counted it, the review asks you to count that item again.
- Bottles marked as drunk in a stock check don't appear in the night's journal, as nobody knows when they went.
- Past checks are listed, each location shows when it was last checked, and its history says which changes came from a stock check.

## 0.1.117

- Handheld Scan: every job now finishes with a big green Finish button at the bottom (with the count, e.g. "Finish · 3 moved") instead of a small End link at the top. Cancel buttons sit in the same place.
- New Enquire job: scan a location to see what's on it and its history (added, moved in or out, finished, taken off, newest first), or scan an item to see all about it. A barcode we don't have says "Stock not found" with "Add it to stock", which goes into Add stock and identifies it once you've scanned where it's going. Scanning on the Scan home screen does an Enquire.
- New "No item barcode" menu: Add, Move and Remove using a photo of the item instead of its barcode (you still scan the location labels).
- Stock history is now recorded for every bottle change, wherever it happens (handheld, admin counts, pours that finish a bottle, the level reader). History before today is rebuilt from what we know: when each bottle went in and came out.
- Undo last on the handheld now takes the bottle off as if it was never added, so it leaves nothing in the history.
- Scan screens tidied: the job buttons line up, buttons in a row are the same size, and the bottom buttons stay put with nothing scrolling underneath.

## 0.1.116

- Handheld Scan now opens with three jobs: Add stock, Move and Remove. No keyboard on any scan screen.
- Add stock: scan a location and tap OK; every bottle scanned after that adds one there, with a running count, the last few listed and Undo last. A new barcode goes through the category list and label photo, then a simple "Is this right?" list with OK, and you're straight back to scanning. Scan the same location again, or End location scan, to finish. Scanning a different location asks before switching.
- Move: scan where it is, the bottle, and where it's going, then OK on a From / To page. Remove: scan the location and the bottle, then Confirm removal (an opened bottle is marked finished). Both stay on the same location, ready for the next bottle.
- A bottle that isn't on the scanned location says where it actually is; a barcode we don't stock says so; nothing changes on a wrong scan.
- "Won't scan? Find it by photo": Claude reads the label and you pick the match.
- Scanning on the Scan home screen just shows what something is (it no longer adds stock to a remembered shelf).

## 0.1.115

- Receipt matching understands supermarket shorthand: Claude now sees each item's type, grape, region and style (not just producer and name), so a generic line such as Aldi's "WINE WHT ALBARINO" matches the one Albariño we keep, and items with no price yet (likely just bought) are preferred.
- Past receipts open again from the receipt screen: change a match or a price and Save; newly matched items get their price.

## 0.1.114

- Receipt import, from Stock in & out ("Import a receipt"): photograph a shop receipt (up to four photos for a long one). Claude lists every line, works out the price per bottle after any multi-buy discount, and matches each drink to the stock list. Check the matches and prices, choose "Not one of ours" for anything that isn't, then Save: each matched item's price paid per bottle is updated (in the change log, so it can be undone). Tick "Make it Good/House/Special" to let the guest level follow the price (under £15 House, £15–40 Good, over £40 Special); Private is never changed.
- Each item's page shows where and when it was last bought and what it cost; past receipts are listed on the receipt screen.
- Uses the Anthropic API key when one is set (all photos in one go), otherwise Home Assistant's AI task.

## 0.1.113

- Tablet mode "Take an order": the till on the kitchen tablet now sits under the tablet's header (Back to the bar home, "Take an order", the bar switch) in the house design: categories on the left, drinks in the middle (scrolling on their own), the order on the right, navy cards and blue for the button to press. Drink details and serve choices open as navy sheets. Same menu, same orders and everything else unchanged.
- The till everywhere else, guests' phones (QR code) and a tablet set to "Bar – guest menu" keep the Stagger Inn look exactly as before.

## 0.1.112

- Tablet mode: the bar home fits the kitchen tablet's screen without scrolling (a tighter status card with its two buttons side by side, slightly shorter tiles).

## 0.1.111

- Tablet mode for behind the bar: opened as `/cellar/?tablet=<tablet page>`, the app drops its own top bar, big title and background, and draws the kitchen tablet's header instead (Back tile, title and subtitle card, bar switch tile), with the tablet's spacing and a see-through background. Back on the bar home returns to the tablet page; on other screens it goes back to the bar home. Opened any other way, the app is unchanged.

## 0.1.110

- Behind the bar home, bar closed: the status card no longer shows "null" under the message, and it keeps the new card style (the guest "bar closed" screen's centred serif style was leaking onto it).

## 0.1.109

- Behind the bar (the kitchen admin app) now uses the house design: the navy background, cards, type and plain coloured icons of the kitchen tablet and Kitchen Hub. Home tiles show the icon on its own (no coloured square), the numbers are an "at a glance" panel, and the bar status keeps the photo, dimmed under the navy. Every screen and every control is unchanged.
- Selected tabs and main buttons (Queue, Add stock, Served, Open the bar…) are highlighted again: their style was being overridden by the plain button style.
- Tick boxes (e.g. "Special: one of ours") sit beside their words instead of showing as a large grey square on a line of their own.
- The till ("Take an order") and every guest screen keep the Stagger Inn look.

## 0.1.108

- Kitchen Hub Wine page: the frame is see-through again (it was painted black), "Just added" becomes "Added this month" with a true count, and the last tab reads "Bottles in the cellar".

## 0.1.107

- New touch-only Wine page for the kitchen Nest Hub Max (/cellar/hub), which has no keyboard: Open next on the left, and five tabs: Open now (oldest-opened first), Drink soon, At its peak, Just added (newest bottles first, with when) and In the cellar (every bottle, with type chips to narrow it down). No search boxes; refreshes every 5 minutes. Takes its display key after `#` like the board.
- The wines report now says when a bottle of each wine was last added (`last_added`).

## 0.1.106

- The Wine board no longer saves a `#key=…` to the browser. Saving it made any browser that opened the page count as that screen, so the role watcher began steering its Home Assistant tabs to the screen's role.

## 0.1.105

- The Wine board (/cellar/board) can run inside a Home Assistant dashboard on a Nest Hub: a paired screen can pass its display key as `#key=…` in the address (the part after # never reaches the server or its logs), and the board no longer stops if the browser blocks storage inside the frame.


## 0.1.104

- Fix label scanning and all Claude lookups failing with "Schema is too complex": Home Assistant 2026.12 sends the field list to Claude as structured output, which rejects that many optional fields. Every field is now marked required (each already accepts an empty string).

## 0.1.103

- Match Tom's list: every word of a wine's name now has to appear, so "Veuve Clicquot Rosé" no longer also matches our Brut, Demi-Sec and Rich Rosé. A dated entry against a non-vintage bottle of ours is shown to check, not pre-ticked.

## 0.1.102

- Tom Gilbey verdicts: each wine can carry his Wine Club verdict (CLASS, PASS or ARSE) and a link to his page. It shows on the wine page and in the wine report (with a filter), and stays off the guest menu.
- "Match Tom's list" in the wine report: paste a page of his Wine Club or one of his emails, and the Cellar finds the bottles we have in stock, reads his verdict next to each and lets you tick which to save. Exact matches are pre-ticked; a different vintage or a partial name match is shown for you to check. Nothing else from the pasted text is kept.

## 0.1.6
- The whole bar: beer (bottled and draught), spirits, mixers and soft drinks alongside wine.
- New guest menu for the bar iPad: tabs, search, filters, pictures, serve options, basket, order tracking.
- Guests order from the iPad; orders arrive on the bar handheld with a chime.
- Handheld order queue with recipe cards showing each bottle and where it is, Made per line, Done.
- Cocktails written by Claude from what's in stock; only makeable ones appear.
- Draught tap with keg tracking; spirit and mixer levels tracked by measure.

## 0.1.7
- The bar is now The Stagger Inn.
- Guest menu redesigned in Apple's style: large title that folds into a frosted bar, segmented tabs, centred form sheets, checkmark lists, order progress. Follows the iPad's light or dark setting.

## 0.1.8
- Adding stock starts with "What are you adding?": wine, beer & cider, PerfectDraft keg, spirit or liqueur, mixer/juice/syrup, soft drink. Each gets its own form, sizes and wording.
- Claude is told what kind of thing the label is on, so it fills in brand, style and age properly.
- Photograph the label or choose a photo from the gallery.
- PerfectDraft: 6-litre kegs, a keg store, "Put on tap" takes a keg out of stock, copy the litres from the machine's screen, and a phone alert at about two pints left saying how many spares there are.

## 0.1.9
- A double tap on Save no longer gives "Request failed (500)". Save works once per tap, and if the barcode is already saved it adds to that item.
- A duplicate barcode says what it is already saved as.
- The handheld can add pictures and tasting notes after saving.
- Tablets always load the latest screens after an update (no stale cache).

## 0.1.10
- Fixed "Request failed (500)" when adding a second item without a barcode (blank barcodes are now stored as none).
- "Find a clean picture online" knows what it's looking for: PerfectDraft kegs on perfectdraft.com, spirits at the distillery or Master of Malt, beer at the brewery, and so on.
- Version number at the bottom of every screen. A screen older than the server reloads itself.

## 0.1.11
- Change an item's picture after it's been added: find one online, use a photo, or remove it, from the item's page in the Stock list.

## 0.1.12
- The guest's order tracker updates live: Received → Being made → Ready shows on the iPad the moment the bar taps Made or Done. Live messages from the handheld weren't waking the iPad's connection.
- Backup check every few seconds while an order is on its way. "Your Orders" also updates live.

## 0.1.13
- Stock levels per location. For each item in each depot set "top up below" and "fill back up to" (e.g. Punk IPA in the bar fridge: 6–12).
- New Levels screen (handheld and admin): every depot with its counts and level bars, plus a restock list. "Move 7 × Punk IPA, Garage store → Bar fridge" is done with one tap. "Buy" appears when there's none spare anywhere.
- Phone alert when a location drops below its level, once until it's restocked. It can be turned off on the Levels screen.
- Depots can be marked "guest orders come from here first", so bottles for orders come out of the bar fridge before the store.
- An item's page shows how many are in each location and its levels there.
- The handheld's top buttons fit narrow screens.

## 0.1.14
- When adding stock, split the quantity across locations: "12 in the garage store, 6 in the bar fridge", with "+ Another location". Scanning a shelf label fills the last location.
- Works both for new items and for adding more of something already in stock.

## 0.1.15
- Guests order from their own phones on the Stagger Inn Wi-Fi. A second, guest-only door (port 8766) serves just the menu and ordering. No admin, stock or settings, and no admin login is accepted there.
- Each phone gets its own session, so "Your orders" and the live Ready tracker work on the guest's phone. Orders show on the handheld with 📱.
- Order limits per phone: one order every 15 seconds, at most 12 an hour. New sessions are limited per phone.
- QR codes: one joins the Wi-Fi, one opens the menu. "📱 Use Your Phone" on the bar iPad shows both. A printable A5 card is at /card.
- Opening or closing the bar switches the UniFi "Stagger Inn closed" firewall rule through Home Assistant: no internet for Stagger Inn while the bar is shut, and no disturbance to the house Wi-Fi.
- New add-on options: guest_ssid, guest_wifi_password, guest_menu_url, guest_closed_switch.

## 0.1.16
- The guest door is on port 80, and the local name stagger.inn (UniFi DNS) points at it. Guests can type stagger.inn instead of an address with a port.
- The card and the iPad's "Use Your Phone" sheet show "or type stagger.inn". The menu QR code keeps the IP address, so it still works on phones using private DNS.
- New option guest_menu_name.

## 0.1.17
- New bar handheld app (Bar – service role), from the approved mockup: Orders · Pour · Scan · Levels · Bar. Dark, one-handed, bottom tab bar, sheets, and a flash, buzz and tick on every scan.
- Scan to serve: on Orders, scanning a bottle's barcode or the PerfectDraft's label marks the oldest waiting drink of that kind as made and takes it off stock. Cocktails keep a Made button.
- The PerfectDraft has a standing barcode (VFC-T0001). Print it from the kitchen tablet's Bar screen.
- Pour: drinks without an order (friends, or one for yourself). Choose who it's for, scan or pick, and it comes off stock and is logged. Works with the bar closed. A "Poured tonight" list.
- The handheld can open and close the bar, and keeps working while the bar is closed.
- Scan tab: item card with stock per location and Add / Take out / Move / Levels. A scanned shelf label puts what you scan next onto that shelf, with Undo.
- Add stock wizard: type → photo → details → how many and where.

## 0.1.18
- Printing labels no longer gives "401 Unauthorized" on the iPad or the kitchen tablet. Labels open in a print preview on the same screen (Close · A4 sheet or 50 × 30 mm · Print) instead of a new tab, which Home Assistant wasn't letting in.

## 0.1.19
- Label printing: a clear "A4 sheet | Label printer" choice that shows which one you're on, with a line explaining each. A4 is now the default everywhere, the PerfectDraft label included.
- The A4 layout is three across, built so iPad Safari prints it reliably (no CSS grid).
- Label-printer mode no longer adds blank pages.

## 0.1.20
- The Guest Door app has a new "Hearth glass" design: the bar illustration, blurred, behind frosted glass cards, sheets and a floating order bar. Same app on guests' phones and the bar iPad (sidebar, menu and order panel side by side).
- "On draught today" turns into "On draught tonight" after 5pm.
- "Off the grape": wine that's already open is shown first, with roughly how many glasses are left. Wine that would open a new bottle says so and suggests the open ones (it can still be ordered).
- Guests' phones ask for a first name once and remember it; it's kept against that phone so the bar knows whose drinks are whose.
- Live order tracker redesigned; a note for the bar can go with an order.
- Handheld Bar tab lists open wine, with Finished to take a bottle off.

## 0.1.21
- Cider is its own kind of drink: added like beer (500 ml by default), with its own section on the guest menu. Beer is now just Beer.
- The Ninja SLUSHi slushy machine works like the PerfectDraft: its own standing label (VFC-T0002) to scan to serve or pour, a card on the handheld and kitchen Bar screens showing what's in it and glasses left, New batch and It's empty.
- A batch can be a cocktail from the menu (its spirits come off stock, scaled up to the batch) or anything you name, with a line for the menu. Glasses are 260 ml; Peter's phone gets a heads-up at two glasses left.
- Slushies appear on the guest menu under Slushies, tagged Frozen, and on the draught banner ("Also tonight: … slushy").

## 0.1.22
- Bar sessions: opening the bar starts a session, and every order and handheld pour belongs to it. Closing the bar saves a journal (what was drunk, who had what, bottles opened and finished) and a reorder list (below your levels, ran out tonight, PerfectDraft low with no spare keg), and sends Peter a summary.
- Orders (handheld and kitchen) now has Queue, Guests and Tonight (plus Past sessions on the kitchen screen). Guests lists phones with the Guest Door app open (here now, or when last seen) and everyone who's had a drink, with what they've had and where it came from: Phone, Bar iPad or Handheld.
- Levels starts with Open now: the PerfectDraft and slushy machine, then every open bottle with servings left, how long it's been open, when it was last poured, where it is, and a nudge when wine's been open a while, fizz may have gone flat, or it's nearly empty.
- Guest menu: a Specials row under the draught banner with the slushy and the house-special cocktails.

## 0.1.23
- Guest menu: the Specials row is gone. The draught banner says "Alternatively, try the …" for whatever is in the slushy machine, and the slushy stays in its own Slushies section.

## 0.1.24
- Pictures for cocktails and the slushy machine. Claude searches the web for a photo of the drink when a slushy batch goes on (unless its cocktail already has one) and for each new cocktail it writes, in the background. Find a picture and Upload buttons on the kitchen Bar screen (each cocktail and the slushy card); Find a picture on the handheld slushy card.
- Drink photos fill their card on the guest menu.

## 0.1.25
- The kitchen admin app now uses the Hearth glass design: the bar illustration blurred behind frosted-glass cards, a floating header with the bar switch, large serif titles, amber buttons, grouped lists and Apple-style controls.
- New home screen: the bar (open or closed, what is on draught and in the slushy machine, open/close button), live counts (orders to make, guests here, drinks this session, open bottles to check) and coloured tiles for each area.
- Back button on every page (wine and depot pages go back to their lists).

## 0.1.26
- Picture search tries harder: Claude gives several pictures from different websites and each is tried in turn (with the page as referrer, then the site), so one site blocking downloads no longer ends the search. Cocktails and slushies fall back to the Wikipedia photo of the drink (Frozen Strawberry Daiquiri finds Daiquiri). Clearer messages when nothing works.

## 0.1.27
- Guest menu: the close button on a drink is dark frosted glass, so it shows over light photos too.

## 0.1.28
- Levels: Recently finished lists every bottle poured from and marked finished in the last week, showing when, and whether that drink has now run out. Not empty puts it back in stock as an open bottle with what is really left (glasses for wine; a splash to nearly full for the rest), and back on the guest menu. On the kitchen tablet and the handheld.

## 0.1.29
- Levels, Open now: every open bottle has Adjust (set what is really left) and Finished (take it off stock); the PerfectDraft has Keg finished and the slushy machine Empty. On the kitchen tablet and the handheld. A bottle finished here shows under Recently finished, so it can be put back if it was a mistake.

## 0.1.30
- Kitchen tablet: Stock in & out (and choosing a shelf) has Scan with the camera. Take a photo of a barcode or shelf label and it is read on the tablet (ZXing, Apache 2.0, loaded only when needed), then works exactly like a scan on the handheld. The handheld keeps its side-button scanner.

## 0.1.31
- Live camera scanning: where the page is allowed the camera (https, or the Chrome flag for this address), Scan with the camera opens a viewfinder that spots the barcode by itself, beeps and carries on. Torch button where the camera has one. Elsewhere it falls back to taking a photo.

## 0.1.32
- If the live camera is refused (for example Fully Kiosk without webcam access), Scan with the camera falls straight back to taking a photo.

## 0.1.33
- Labels print straight to the office printer (the Canon) from the A4 sheet: "Office printer" sends a small vector PDF over the network (IPP), no print dialog. JPEG pages if a printer won't take PDF. Printer address is the `printer_url` option (defaults to the Canon at 192.168.1.225).
- Printing from the admin screen no longer drags the blurred bar photo and glass effects into the print job, which made sheets of barcodes huge and slow.
- "Print every shelf label" opens the in-app print sheet rather than a new tab.

## 0.1.34
- Live label camera for new bottles: hold the bottle up and it takes the picture itself once the label is steady and in focus (a ring fills, then a beep), then Claude reads it. Shutter button for a quick manual shot, light button where the camera has one, "too dark" hint.
- It reads the bottle's own barcode from the same picture, so something added "without a barcode" still gets one if it's on the label.
- Admin: "Photograph the label" and the picture editor's "Take one". Handheld: the camera runs inside the label frame. Falls back to the camera app where the page isn't https.

## 0.1.35
- Label crops are tighter: Claude is asked for a box that touches the label's edges, and the extra margin around it is mostly gone.
- "Crop it myself": drag a box over the label on the full photo (move it, pull its corners or edges, or draw a new one). On the add form (admin and handheld) and "Crop" in an item's picture editor, as long as the original photo is still there.

## 0.1.36
- Screens are sent to Home Assistant dashboards on the https address (new option `display_ha_url`, default https://home.apj.me), so the kitchen tablet stays on https and the live camera keeps working after a restart. Before, a restart of the add-on sent the tablet back to the plain http address, where browsers don't allow live camera video.
- role-watcher.js works when loaded through the https proxy (/cellar/role-watcher.js).

## 0.1.37
- A Scan button beside every shelf list (where bottles are going, which shelf to take out from, moving from): tap it, point the camera at the shelf label, and it picks that shelf.
- Fewer wrong barcode numbers: the live camera only accepts a barcode read the same way on two frames in a row, and product barcodes (EAN/UPC) must pass their check digit, on the live camera and in photos.
- "Wrong number? Scan again" above whatever a bottle scan brings up, and "Wrong? Scan again" / "Scan its barcode" on the new-item card.

## 0.1.38
- "Adjust quantities & locations" on an item's page: set how many are at each place as counted. Change a number, change a row's shelf (or scan its label) to move them, add a location, or set one to 0. Bottles already in stock are moved rather than replaced, so opened bottles keep their level; extras are taken off as a correction, not as drunk.

## 0.1.39
- Handheld: "Count: set what's at each place" on a scanned item. Scan a shelf label to jump to its row (or add it), set the numbers, save. Same rules as the kitchen screen: bottles move rather than being replaced, extras come off as a correction.
- Handheld: "Print this label" and "Print the whole depot" on a scanned shelf, straight to the office printer.
- Screens open the app on the https address (new option `display_app_url`, default https://home.apj.me/cellar), so the handheld gets the hands-free label camera. A screen started on the old http address moves itself across, but only after checking the https address answers.

## 0.1.40
- Opening the bar asks what guests can order tonight: House only, House and Good, or Everything except Private. Kitchen screen (switch and Open the bar) and the handheld. Change it while open from the home banner ("Guests: … ›") or the handheld's Bar tab.
- Guests (guest door, phones, bar iPad) only see and can only order up to tonight's level; an order above it is refused. The handheld always sees everything, Private included, and can pour or order anything.

## 0.1.41
- Picture search is far more dependable for bottled and canned drinks: it looks the barcode up on Open Food Facts first (an exact match, in a second or two), then Claude's web search, then Open Food Facts by brand and name, then Wikipedia for cocktails, slushies and plain things like water or tonic. If Claude's search fails or is switched off, the open sources still run.

## 0.1.42
- Picture search fixes after "Water" found nothing: Wikipedia was refusing us (it now gets a proper User-Agent with a contact address), Open Food Facts' old search was switched off (now its new search service, then the product record for the photo), and a last resort of Wikimedia Commons' freely licensed photos ("Water bottle", "Mojito"). An unbranded water or tonic gets a generic picture rather than someone's branded bottle.

## 0.1.43
- Choose the picture: a search now brings back up to five pictures (barcode match, Claude's web search, Open Food Facts, Wikipedia, Wikimedia Commons) and you tap the best, or "None of these". For bottles (add form, handheld, picture editor), cocktails and the slushy machine. The open sources run while Claude searches. The automatic search when a slushy batch starts still picks one by itself.

## 0.1.44
- Opening or closing the bar no longer reloads the kitchen tablet (which blanked it until tapped). Only screens whose role actually changes with the bar (the bar iPad going to standby and back) are moved; the kitchen tablet and the handheld are left alone.

## 0.1.45
- Offline alerts are now per screen: Displays → edit → "Alert my phone if it's offline for 10 minutes". On for the kitchen tablet, off for everything else (the bar iPad included). No alerts in the first 10 minutes after the add-on starts, when every screen looks gone, which is what was sending a burst after each update.

## 0.1.46
- Drinks with choices: one menu item, and guests pick (Water: Still or Sparkling; Coffee: Black, With milk or Latte; Tea: English breakfast or Peppermint). Set on a soft drink or mixer as "Choices guests pick from". The choice shows on the order, the handheld and the journal; the handheld's Pour asks which.
- "Always available: don't count stock" for coffee, tea and tap water: on the menu with no bottles, and serving one takes nothing off stock.
- Once: the separate sparkling and still waters merge into one Water item (keeping a picture if either had one), Coffee gets its three choices, and Tea is added.

## 0.1.47
- Coca-Cola Original, Diet Coke and Irn-Bru added as soft drinks (330 ml cans), with pictures found online after start-up. They appear on the menu once there's stock.
- "Also a mixer" on a soft drink: the two Cokes are offered with spirits ("With Coca-Cola", "With Diet Coke") as well as on their own; Irn-Bru is soft drink only. A mixer pour takes 200 ml off the can or bottle.
- Scanning a new barcode offers "Or is it one of these?": items saved without a barcode (like the colas). One tap gives that item the barcode, so the next scan finds it. Kitchen screen and handheld.

## 0.1.48
- Coca-Cola Original, Diet Coke and Irn-Bru are always available (bought in multipacks, no barcodes on the cans): on the menu now and not counted. The Cokes as mixers take nothing off stock either.

## 0.1.49
- Always-available drinks (colas, coffee, tea, water) show in the stock list with "In stock only" on, marked "Always" instead of a count, and in the handheld's Pour search.

## 0.1.50
- "Take an order" on the kitchen screen's home: the guest menu with everything on it, Private included, for orders given out loud. Pick drinks and choices as guests do, say who it's for, and it goes to the bar's queue marked "Kitchen". Works with the bar closed too. "Back to the kitchen app" returns home.

## 0.1.51
- Take an order scrolls again on the kitchen tablet (the menu was pinned to the screen, so longer sections couldn't be reached).

## 0.1.52
- No more false "offline" alerts for the kitchen tablet: when its screen goes off it stops checking in with the app, but if Fully Kiosk still answers Home Assistant it's asleep, not offline. Alerts only when Fully stops answering too.

## 0.1.53
- Label camera asks for a standard picture size (1280 x 720 on the handheld, 1920 x 1080 on the tablet). Asking for 2560 x 1440 made the handheld's camera send garbled frames, a grey striped band down the right-hand third.

## 0.1.54
- Label camera: if the camera refuses the standard size it tries again letting the camera choose, then with no preferences at all; if it still can't start, the message says why.

## 0.1.55
- Label camera picks the rear camera by name ("facing back") rather than by asking for the camera facing the room, which this handheld wouldn't open, so the last fallback was giving the front camera.

## 0.1.56
- Label camera: "Starting the camera…" straight away, a time limit on each attempt to open the camera (some never answered, so Take photo seemed to do nothing), a pause after the brief camera check, and the rear camera remembered once found.

## 0.1.57
- The label camera reports which cameras the device has and how each attempt to open one went (to the add-on log), so camera problems on a handheld can be diagnosed. Shorter time limit per attempt.

## 0.1.58
- Handheld: Take photo opens the handheld's own camera app again. Its built-in barcode scanner keeps the camera system busy, so the web page can't open any of its three cameras ("Could not start video source"), while the camera app always works. The kitchen tablet keeps the hands-free camera.

## 0.1.59
- Handheld camera test (link under Take photo): tries every camera at several picture sizes, one at a time with a pause between, shows a thumbnail of each and whether it came out clean or striped, and sends the results to the add-on log.

## 0.1.60
- Camera choice: the main rear camera is the lowest-numbered one facing back ("camera2 0"); the handheld's other back-facing camera never answers and left the camera system stuck. Camera test now tries the main rear camera first and stops on a camera that doesn't answer.

## 0.1.61
- Handheld hands-free label camera back on, using what its camera test found: the main rear camera ("camera2 0") at 1920 x 1080 (clean; only 2560 x 1440 is striped), never the second back camera, which jams the camera system.

## 0.1.62
- Live camera no longer sits on "Starting the camera…" for ever when the handheld's camera system is jammed: asking for the camera list gives up after 3 seconds, reports what happened and goes to the camera app.
- Camera test leaves out the handheld's second back camera, which jams the main one until a restart.

## 0.1.63
- Every camera the app opens is closed when the page goes away (app closed or reloaded, sent to the background, screen off). A camera left open by a page that had gone kept the handheld's camera system busy until a restart. Same for the camera test.

## 0.1.64
- Handheld is always ready for the scanner: an invisible box stays focused whenever no real box is, so a scan works straight away without tapping a box first, and no keyboard pops up. Works whether the scanner sends keys or pastes the text, with or without an Enter at the end. Tapping a real box still works as before.

## 0.1.65
- For two minutes after the handheld app opens it logs what arrives from the scanner (keys, text, which box has focus), to trace scans that go nowhere.

## 0.1.66
- Grander "new order" sound on the kitchen screen and the handheld: a rising C–E–G fanfare landing on a ringing bell chord with a light echo, about two seconds.

## 0.1.67
- One live camera at a time: Take photo is greyed out ("Camera on…") while the camera is open, and an extra tap is ignored. A second tap used to open the camera again over the first and leave a black frame.
- Anything left open is closed before the camera starts, and if the camera opens but sends no picture within 4.5 seconds it's reopened once, then falls back to the camera app.

## 0.1.68
- Auto-capture tuned for a hand-held device: allows a little more hand movement (7.5, was 4.5) and focus drift (70% of the sharpest seen, was 82%), needs a shorter steady spell (about 0.65 s), and a brief wobble no longer starts the count again from zero.
- Each go logs what auto-capture saw (movement, sharpness, brightness and what held it back), to tune it further from real use.

## 0.1.69
- Your own new-order sound: Settings → New order sound → Upload a sound (MP3, WAV, OGG or M4A, under 3 MB). It's kept with the add-on's data, not in the app's code, and reaches the kitchen screen and the handheld straight away. "Use the built-in chime" goes back.
- A new order wakes the handheld if its screen is locked or asleep (Fully's screen switch through Home Assistant), then tells it about the order again so it chimes.

## 0.1.70
- A new order always sends "screen on" to the handheld, instead of only when Home Assistant last saw its screen off: Home Assistant only checks every 30 seconds or so, so a screen locked just before the order was missed.

## 0.1.71
- Waking the handheld for a new order also stops Fully's screensaver, which started as the screen came on and covered the Cellar with a blank, lit screen.

## 0.1.72
- Fixed: looking up a Fully device's "screen" switch picked the screensaver switch (and "battery" could pick the battery temperature). The order wake-up was starting the handheld's screensaver, so the screen lit up blank for a moment; the kitchen tablet's screen on/off by role did the same. Entities now have to end with the name asked for. Screen brightness is looked up as "screen_brightness".
- The screensaver switch-off after a wake-up (0.1.71) is no longer needed and is gone.

## 0.1.73
- Waking the handheld for a new order first brings Fully to the front, then turns the screen on: on the handheld "screen on" alone doesn't wake a screen the power button turned off.

## 0.1.74
- Faster wake-up for a new order: "bring to front" and "screen on" go together, and the handheld's entity names are remembered instead of looked up each time. The log notes how long each wake-up took.

## 0.1.75
- Handheld: a thin status bar across the top (Android's own is hidden in kiosk mode) with the time, whether the bar is open and at which guest level, and the battery level (with a charging bolt, red at 20% or below when not charging).

## 0.1.76
- Fixed: with the bar closed, the handheld's buttons stopped working. The new status bar's "Bar closed" label used a style name ("closed") that the main stylesheet uses for a full-screen notice, so it became an invisible layer over the whole screen. Renamed.
- Tonight's summary after closing the bar has a Done button, and every pop-up sheet on the handheld has a close (✕) in the corner. The status bar updates as soon as the bar is opened or closed.

## 0.1.77
- Handheld: tonight's summary no longer squashes its cards (the totals' labels and list rows were cut off) and scrolls as a whole; it had its own inner scroll area that shrank everything to fit instead of scrolling.
- The ✕ on pop-up sheets is a proper circle and only appears on sheets with a title, so it no longer sits on top of questions like "Close the bar?".

## 0.1.78
- Handheld: the "Bar open" pill on the Orders screens is gone (the status bar shows it), and the status bar's bar state is red when the bar is closed.

## 0.1.79
- Guests' order progress is now Received → Made → Served. "Made" ticks when every drink in the order is made (a bigger order shows "Made 1/2" on the way), "Served" ticks when you tap Served. Before, the steps were Received → Being made → Ready, so tapping Made on a one-drink order jumped two steps, and nothing changed when it was served.
- The guest's screen keeps checking until the order is served, so the last tick appears.
- The handheld and kitchen screen call a fully made order "Made" instead of "Ready".

## 0.1.80
- Guests' order steps restyled: a finished step is a solid green circle with a tick, the next step an empty green ring that pulses gently, later steps a faint ring; the line between steps turns green only when both ends are done. Before, the next step was filled in like a finished one (so a new order looked "Made" already) and the connecting line was drawn over the circles, cutting through the ticks.

## 0.1.81
- static/find-me.mp3: a 30-second alarm that Home Assistant's "Find handheld" plays on the handheld at full volume.

## 0.1.82
- Handheld "find me" mode: opened with ?find (Home Assistant's "Find the handheld"), the page flashes red and blue with "Here I am! Tap anywhere to stop the alarm", plays the alarm on a loop and vibrates, and stops on a tap (or after two minutes). Before, the alarm was played by Fully outside the page and its message stayed on screen.

## 0.1.83
- Handheld "Photograph the label" step: just the frame and Take photo. Gone: "Choose a photo" (nothing is kept on the handheld to choose from), "Type it in" (a label that can't be read still goes straight to filling in by hand), and the Camera test link.

## 0.1.84
- "Or type a barcode" (handheld and kitchen) and the barcode box when adding a bottle bring up a number pad instead of the full keyboard. Vintage and ABV boxes on the handheld use a number pad with a decimal point.

## 0.1.85
- Home Assistant can now choose what each tablet does. A drop-down named input_select.display_role_<display name> (for example input_select.display_role_guest_room_tablet) with the role names as options moves that display to the chosen role, and a change made in the Cellar moves the drop-down to match. On restart the Cellar's own setting always wins, so no screen changes by itself.

## 0.1.86
- Handheld Pour: tap a drink under "Poured tonight" to take it back. It goes back on stock (the slushy or PerfectDraft gets its glass back, a bottle goes back on the shelf, a glass goes back in its bottle) and off tonight's list.
- Scanning no longer leaves the keyboard up: the scan box is focused read-only first, and Fully Kiosk is asked to put the keyboard away after each scan.
- Quieter log: the Home Assistant checks every 3 seconds are no longer written to it.

## 0.1.87
- The slushy machine pours a glass, not a pint: "Glass of Frozen Strawberry Daiquiri" on the handheld's pour messages, Poured tonight list and take-back sheet; "A glass" in the guest basket; "Glass" in the night's journal.

## 0.1.88
- Handheld order cards say "Glass · Ninja SLUSHi" rather than adding "Frozen": the drink's own name says what it is.

## 0.1.89
- "Write cocktails" works again with a well-stocked bar: Claude is asked for three at a time (with shorter methods) instead of eight at once, which ran past its reply length so nothing came back.

## 0.1.90
- "In the kitchen" on the handheld Bar tab: tick the fruit, juice, eggs and so on that you have (limes, lemons, oranges, mint, cream, egg white, orange and pineapple juice start ticked; grenadine, sugar syrup, bitters and more to pick from, or add your own). They are not counted as stock, but Claude can use them in cocktails and cocktails needing them show as makeable.

## 0.1.91 — wine types, grapes and alcohol-free (release 1 of the wine redesign)
- Every wine has a type: Champagne, Sparkling, White, Rosé, Orange, Red, Dessert or Fortified. Label reading fills it in; the admin and handheld forms have a Type list instead of Colour.
- Grapes are tidied to standard spellings (about 130 grapes): a main grape, plus the blend in order. Where only the place is known (Chablis, Sancerre), Claude fills the grapes in and marks them "from the region".
- Alcohol-free is a flag on any drink, set from an ABV of 0.5% or less or from the label. Guests get an "Alcohol-free" filter and a 0.0% tag.
- Guest menu wine is split into Champagne & fizz, White, Rosé, Red, and Dessert & fortified, with open bottles first in each.
- Pours by type: a 125 ml flute of fizz; 125, 175 or 250 ml of still wine; 75 ml of dessert wine; 50 ml of port or sherry; or the bottle. Stock comes off by the right amount, and taking a pour back puts the right amount back.
- Open bottles use each type's "keeps for" days (fizz 2, still 4, dessert 14, fortified 28) and warn on the last good day.
- Wines already in the cellar are classified once at start-up: by rule straight away, then Claude for the ones the rule isn't sure about.

## 0.1.92 — the guest wine card (release 2)
- Tapping a wine on the guest menu opens a full card: type, grapes, region and country; whether it's at its best (from its drinking window); critic scores and awards once researched; tasting notes; a "How it tastes" profile (body, sweetness, acidity, tannin, bubbles); food pairing; a short "About this wine"; ABV and alcohol-free.
- Label reading now also writes the taste profile and the "About" paragraph. Both can be edited on the admin screen, which also has a "Special: one of ours" tick.
- Open wine on the handheld shows how long each bottle has been open, amber on its last good day and red after (fizz: "probably flat").

## 0.1.93 — researched drinking windows and the nightly curation job (release 3)
- Claude researches each wine on the web: drinking window and peak years, how confident it is and the pages it used, critic scores, awards and producer standing, plus the type, grapes, tasting notes, taste profile, food and "About" text.
- The nightly job (02:00, 25 wines a night) works through new or edited wines first, then wines with gaps, then shaky research, then anything not checked for a year.
- Guard rails: empty fields are filled straight away; a change to anything already there becomes a suggestion (Use this / Keep mine). Anything you type on the admin screen is never overwritten, and your own drinking window always wins. Every change is logged with its source and can be undone; undoing it also tells the job to leave that field alone.
- The admin wine page has a "Drinking window & research" card with the status, sources, acclaim and badges (Special, Critically acclaimed at 92+ points, Award winner, Notable producer), a Research now button, suggestions and the change history.

## 0.1.94 — reports, the kitchen Wine board and your decisions (release 4)
- Your choices from the design: one 175 ml glass for still wine and a generous 175 ml flute for fizz (dessert 75 ml and port 50 ml stay); Alcohol-free is first on the guest menu as its own section; research changes are applied straight away (no suggestions to approve) and every one is shown on the report with Undo; the morning summary is on the admin screen only.
- Wine research can go straight to Claude through the Anthropic API: add your key in the add-on's Configuration (anthropic_api_key). Each run's searches, tokens and estimated cost are recorded. Without a key it still works through Home Assistant, without costs.
- Wine reports (admin home → Wine reports): counters; All wines with search, filters (type, grape, country, window, marks, alcohol-free, open, price, research confidence, vintage range), sorting, saved views and spreadsheet download; Drink now; Overnight research (morning summary, Run now for any number of wines, schedule and limit, runs and costs, everything changed with Undo); Stock by type, grape, country and depot with open bottles and the last week's additions; Needs a look.
- Kitchen tablet Wine board (/cellar/board): what to open next and why, Drink soon / Past best / At peak / Open counters, "Do we have a…?" search with the shelf, and "What's for dinner?" pairing from your own wine.

## 0.1.95 — tidier wine reports
- Wine reports: compact filter bar (the main six filters in a grid, the rest under "More filters"), rows on a fixed grid with the window pill and bar always in the same place, at most two badges plus the score, and value shown only when prices are set.
- Overnight research: summary figures, a proper settings form with an on/off switch, 30-day cost and cost per wine, and changes grouped by wine in plain words (taste profile and acclaim no longer shown as code), with a small Undo.
- Wine page: the header shows the type, grapes, region, ABV, drinking-window status and badges; the research card now sits directly under it.
- Guest card: at most two acclaim lines, without bracketed notes.
- Research: stricter rules for acclaim (scores from named critics, real medals, and "Notable producer" only for formal classifications such as Grand Cru Classé); more grape spellings matched (Garnatxa Negra, Grenache Noir, Piquepoul Blanc, Samsó…), applied to existing wines at start-up.
- The Wine board also opens for an admin, so it can be checked on the Mac.

## 0.1.96 — fairer scores
- Scores on other scales (Luca Maroni's 99-point "pleasantness index", Gambero Rosso glasses, stars, marks out of 20) no longer count as "pts" or make a wine "Critically acclaimed".
- Guests see the best critic score and the best medal, two lines at most.
- Wines with only a "drink by" year show "to 2026" in the reports.
- The Undo links in Overnight research are small text links rather than big buttons.

## 0.1.97 — Wine board fix
- Kitchen Wine board: the list under "Find or pair" showed "[object HTMLDivElement]" instead of the wines. Fixed for the drink-soon list, the filter tiles, search and pairing.

## 0.1.98 — wine types on the menu, inventory, smarter research
- Ordering screen: under Wine, a row of the types you have in stock (All wine · Champagne · Sparkling · White · Rosé · Red…), with counts. Types you have none of don't appear. On the iPad they also sit under Wine in the side bar.
- Reports → Inventory: bottles in by category, and by kind within it: wine by type, beer by style (IPA, lager, stout…), spirits by family (gin, rum, whisky…). Tap a wine type to see those wines. The type filter only lists types in stock, with bottle counts.
- Everyday wines (no strong critic score, under £30, not Special or Private) that nobody publishes a window for get their style's usual one, marked "Standard for its style", and no longer appear in Needs a look. Wines with no window get one straight away; research can still improve it.
- Research now sends the bottle's picture, so Claude reads the vintage, grapes and ABV off the label. A vintage read off the label is filled in when the wine has none.
- Second pass: after the nightly run, up to 5 wines it's still unsure of get a harder search (twice the searches, the barcode, shop and importer pages), with Sonnet 5.5 or Opus 5.5. It can also be run by hand. Needs a look now says why each wine is there.
- Costs use each model's own price (Sonnet 5.5 $2/$10, Opus 5.5 $4/$20 per million tokens); earlier runs, priced at $3/$15, are worked out again.
- Fixes: a wine whose type was worked out on adding (e.g. Prosecco) now gets its colour; choices like "Plain ,With cream" are tidied when an item is added; always-available colas are offered for barcode linking again. Several tests had silently stopped running; they all run now.

## 0.1.99 — style rule for wines already researched
- Wines whose window was Claude's own estimate (nothing published found) now take their style's rule too, so they leave Needs a look.
- Non-vintage Champagne, fizz, whites and rosés always use the style rule, however well reviewed: their window is about the style, not the score.

## 0.1.100 — style rule kept to wines it suits
- Vintage reds no longer get a style window (a 2010 Gran Reserva or a Châteauneuf is made to age): research or you decide. Vintage whites with Grand Cru, Premier Cru, Reserva, Spätlese and the like are left to research too.
- Windows the rule had set on those wines are put back as they were (shown as Undone in the change list), and they go back in the research queue.

## 0.1.101
- Vintage fizz (a sparkling Shiraz, a vintage Cava) is no longer given the everyday style window; research decides, and any window the rule set is put back.
