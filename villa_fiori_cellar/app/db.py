"""SQLite storage for the Villa Fiori Cellar add-on.

One file at DATA_DIR/cellar.db. Everything the app knows lives here:
depots and their shelves, wines and bottles, displays and their roles,
admin sessions and simple key/value settings.
"""
from __future__ import annotations

import json
import os
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager
from typing import Any, Iterator

DATA_DIR = os.environ.get("CELLAR_DATA_DIR", "/data")
DB_PATH = os.path.join(DATA_DIR, "cellar.db")

_lock = threading.RLock()

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- A depot is a place bottles are kept: a fridge, or dry storage such as a rack.
CREATE TABLE IF NOT EXISTS depots (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL,
    kind       TEXT NOT NULL CHECK (kind IN ('fridge', 'dry')),
    room       TEXT NOT NULL DEFAULT '',
    notes      TEXT NOT NULL DEFAULT '',
    sort       INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL
);

-- A shelf is the location a bottle sits on. Each shelf has its own barcode.
CREATE TABLE IF NOT EXISTS shelves (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    depot_id   INTEGER NOT NULL REFERENCES depots(id) ON DELETE CASCADE,
    name       TEXT NOT NULL,
    position   INTEGER NOT NULL DEFAULT 0,
    capacity   INTEGER,
    code       TEXT NOT NULL UNIQUE,
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS wines (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    barcode        TEXT UNIQUE,
    producer       TEXT NOT NULL DEFAULT '',
    name           TEXT NOT NULL DEFAULT '',
    vintage        TEXT NOT NULL DEFAULT '',
    colour         TEXT NOT NULL DEFAULT '',
    country        TEXT NOT NULL DEFAULT '',
    region         TEXT NOT NULL DEFAULT '',
    grapes         TEXT NOT NULL DEFAULT '',
    abv            TEXT NOT NULL DEFAULT '',
    tasting_notes  TEXT NOT NULL DEFAULT '',
    food_pairing   TEXT NOT NULL DEFAULT '',
    drink_from     TEXT NOT NULL DEFAULT '',
    drink_to       TEXT NOT NULL DEFAULT '',
    price          REAL,
    tier           TEXT NOT NULL DEFAULT 'house'
                   CHECK (tier IN ('house', 'good', 'special', 'private')),
    label_image    TEXT NOT NULL DEFAULT '',
    created_at     REAL NOT NULL,
    updated_at     REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS bottles (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    wine_id     INTEGER NOT NULL REFERENCES wines(id) ON DELETE CASCADE,
    shelf_id    INTEGER REFERENCES shelves(id) ON DELETE SET NULL,
    status      TEXT NOT NULL DEFAULT 'in' CHECK (status IN ('in', 'consumed', 'removed')),
    added_at    REAL NOT NULL,
    removed_at  REAL
);
CREATE INDEX IF NOT EXISTS bottles_wine ON bottles(wine_id, status);
CREATE INDEX IF NOT EXISTS bottles_shelf ON bottles(shelf_id, status);

-- A display is a screen (tablet, iPad, handheld) that follows a role.
CREATE TABLE IF NOT EXISTS displays (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    key            TEXT NOT NULL UNIQUE,
    pair_code      TEXT NOT NULL,
    name           TEXT NOT NULL DEFAULT '',
    kind           TEXT NOT NULL DEFAULT 'browser' CHECK (kind IN ('fully', 'browser')),
    role           TEXT NOT NULL DEFAULT 'standby',
    home_role      TEXT NOT NULL DEFAULT 'standby',
    fully_device   TEXT NOT NULL DEFAULT '',
    claimed        INTEGER NOT NULL DEFAULT 0,
    last_seen      REAL,
    user_agent     TEXT NOT NULL DEFAULT '',
    created_at     REAL NOT NULL
);

-- Roles a display can take. Internal roles are pages of this app;
-- dashboard roles open a Home Assistant dashboard at `url`.
CREATE TABLE IF NOT EXISTS roles (
    key     TEXT PRIMARY KEY,
    name    TEXT NOT NULL,
    kind    TEXT NOT NULL CHECK (kind IN ('internal', 'dashboard', 'off')),
    url     TEXT NOT NULL DEFAULT '',
    is_bar  INTEGER NOT NULL DEFAULT 0,
    sort    INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS admin_sessions (
    token      TEXT PRIMARY KEY,
    expires_at REAL NOT NULL
);

-- The draught machine. Each tap has the item on it (a beer) and its keg.
-- Stock levels: keep between min and target of an item in a depot (e.g. 6–12 Punk IPA in the bar fridge).
CREATE TABLE IF NOT EXISTS pars (
    wine_id    INTEGER NOT NULL REFERENCES wines(id) ON DELETE CASCADE,
    depot_id   INTEGER NOT NULL REFERENCES depots(id) ON DELETE CASCADE,
    min_qty    INTEGER NOT NULL DEFAULT 0,
    target_qty INTEGER NOT NULL DEFAULT 0,
    alerted    INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (wine_id, depot_id)
);

-- A bar session: from opening the bar to closing it. journal is written on closing.
CREATE TABLE IF NOT EXISTS bar_sessions (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    opened_at  REAL NOT NULL,
    closed_at  REAL,
    journal    TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS taps (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL,
    item_id    INTEGER REFERENCES wines(id) ON DELETE SET NULL,
    keg_ml     REAL NOT NULL DEFAULT 6000,
    poured_ml  REAL NOT NULL DEFAULT 0,
    changed_at REAL
);

-- Cocktail recipes, written by Claude from what's in stock (or by hand).
-- ingredients: JSON list of {"type": "london dry gin", "ml": 50} or {"type": "lime", "amount": "1 wedge"}
CREATE TABLE IF NOT EXISTS cocktails (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    glass       TEXT NOT NULL DEFAULT '',
    method      TEXT NOT NULL DEFAULT '',
    garnish     TEXT NOT NULL DEFAULT '',
    ingredients TEXT NOT NULL DEFAULT '[]',
    special     INTEGER NOT NULL DEFAULT 0,
    active      INTEGER NOT NULL DEFAULT 1,
    created_at  REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS orders (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    guest       TEXT NOT NULL DEFAULT '',
    note        TEXT NOT NULL DEFAULT '',
    status      TEXT NOT NULL DEFAULT 'new' CHECK (status IN ('new', 'making', 'ready', 'done', 'cancelled')),
    display_id  INTEGER,
    created_at  REAL NOT NULL,
    updated_at  REAL NOT NULL
);

-- kind: item (a bottle, glass or measure of something in stock), tap, cocktail
CREATE TABLE IF NOT EXISTS order_lines (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id  INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    kind      TEXT NOT NULL CHECK (kind IN ('item', 'tap', 'cocktail')),
    ref_id    INTEGER NOT NULL,
    name      TEXT NOT NULL,
    serve     TEXT NOT NULL DEFAULT '',
    mixer_id  INTEGER,
    qty       INTEGER NOT NULL DEFAULT 1,
    made      INTEGER NOT NULL DEFAULT 0
);

-- Every change the curation job (or "Research now") makes to a wine, so any of them can be undone.
CREATE TABLE IF NOT EXISTS wine_changes (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    wine_id  INTEGER NOT NULL REFERENCES wines(id) ON DELETE CASCADE,
    field    TEXT NOT NULL,
    old      TEXT NOT NULL DEFAULT '',
    new      TEXT NOT NULL DEFAULT '',
    source   TEXT NOT NULL DEFAULT '',
    at       REAL NOT NULL,
    undone   INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS wine_changes_wine ON wine_changes(wine_id, at);

-- Changes to something already filled in wait here for a yes or no on the admin screen.
CREATE TABLE IF NOT EXISTS wine_suggestions (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    wine_id   INTEGER NOT NULL REFERENCES wines(id) ON DELETE CASCADE,
    field     TEXT NOT NULL,
    current   TEXT NOT NULL DEFAULT '',
    proposed  TEXT NOT NULL DEFAULT '',
    reason    TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    status    TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'accepted', 'rejected'))
);

-- A stock check counts a shelf (or a depot, shelf by shelf) and trues stock up to what was found.
-- Nothing but these tables changes until it's applied; undo holds what Apply did to each bottle.
CREATE TABLE IF NOT EXISTS stock_checks (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    scope       TEXT NOT NULL CHECK (scope IN ('shelf', 'depot')),
    depot_id    INTEGER,
    status      TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'applied', 'undone', 'discarded')),
    started_at  REAL NOT NULL,
    finished_at REAL,
    answers     TEXT NOT NULL DEFAULT '{}',
    result      TEXT NOT NULL DEFAULT '',
    undo        TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS stock_check_shelves (
    check_id   INTEGER NOT NULL REFERENCES stock_checks(id) ON DELETE CASCADE,
    shelf_id   INTEGER NOT NULL REFERENCES shelves(id) ON DELETE CASCADE,
    status     TEXT NOT NULL CHECK (status IN ('counting', 'done')),
    snapshot   TEXT NOT NULL,          -- JSON {item id: how many were on record when counting began}
    started_at REAL NOT NULL,
    done_at    REAL,
    PRIMARY KEY (check_id, shelf_id)
);
CREATE TABLE IF NOT EXISTS stock_check_scans (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    check_id INTEGER NOT NULL REFERENCES stock_checks(id) ON DELETE CASCADE,
    shelf_id INTEGER NOT NULL REFERENCES shelves(id) ON DELETE CASCADE,
    wine_id  INTEGER REFERENCES wines(id) ON DELETE CASCADE,   -- NULL: a barcode we don't know yet
    code     TEXT NOT NULL DEFAULT '',
    n        INTEGER NOT NULL,         -- 1 for a scan; a correction when a quantity is set
    ts       REAL NOT NULL
);

-- Tom Gilbey's list, from the exports Peter uploads. A wine on it is known by its link, never its name.
CREATE TABLE IF NOT EXISTS tom_wines (
    url        TEXT PRIMARY KEY,
    name       TEXT NOT NULL,
    rating     TEXT NOT NULL,              -- CLASS WITH BELLS ON, CLASS, PASS or ARSE
    kind       TEXT NOT NULL DEFAULT '',
    price      TEXT NOT NULL DEFAULT '',
    vintage    TEXT NOT NULL DEFAULT '',   -- a year, NV, or not given
    region     TEXT NOT NULL DEFAULT '',
    country    TEXT NOT NULL DEFAULT '',
    shop       TEXT NOT NULL DEFAULT '',
    review     TEXT NOT NULL DEFAULT '',   -- for our own screens only
    listed     INTEGER NOT NULL DEFAULT 1, -- 0: not in the latest export, rating kept
    added_at   REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS tom_uploads (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    at       REAL NOT NULL,
    filename TEXT NOT NULL,
    wines    INTEGER NOT NULL,
    prev     BLOB                          -- the list before this upload, for Undo (latest upload only)
);
-- What we said about a match: yes, it's that wine; or no, it isn't.
CREATE TABLE IF NOT EXISTS tom_choices (
    wine_id INTEGER NOT NULL REFERENCES wines(id) ON DELETE CASCADE,
    url     TEXT NOT NULL,
    yes     INTEGER NOT NULL,
    at      REAL NOT NULL,
    PRIMARY KEY (wine_id, url)
);
CREATE TABLE IF NOT EXISTS tom_checks (
    wine_id INTEGER PRIMARY KEY REFERENCES wines(id) ON DELETE CASCADE,
    url     TEXT NOT NULL,
    why     TEXT NOT NULL
);

-- What we thought of it ourselves, and where we said we buy it (a newer receipt beats that).
CREATE TABLE IF NOT EXISTS opinions (
    wine_id INTEGER PRIMARY KEY REFERENCES wines(id) ON DELETE CASCADE,
    stars   INTEGER,                       -- 1 to 5
    again   INTEGER,                       -- would buy again: 1 yes, 0 no, NULL not said
    shop    TEXT NOT NULL DEFAULT '',
    shop_at REAL,
    at      REAL
);
-- Changes made by hand on the buy list. Each lasts until a bottle of it next goes into stock.
CREATE TABLE IF NOT EXISTS buy_marks (
    wine_id INTEGER PRIMARY KEY REFERENCES wines(id) ON DELETE CASCADE,
    state   TEXT NOT NULL DEFAULT '',      -- got, off or nothing
    by_hand INTEGER NOT NULL DEFAULT 0,    -- put on the list by us, not worked out
    qty     INTEGER,
    at      REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS stock_check_scans_shelf ON stock_check_scans(check_id, shelf_id);
"""

# Columns added after the first release. SQLite has no ADD COLUMN IF NOT EXISTS.
MIGRATIONS = [
    ("wines", "category", "TEXT NOT NULL DEFAULT 'wine'"),   # wine, beer, spirit, mixer, soft
    ("wines", "style", "TEXT NOT NULL DEFAULT ''"),          # e.g. London dry gin, IPA, tonic water, Prosecco
    ("wines", "size_ml", "INTEGER"),
    ("wines", "description", "TEXT NOT NULL DEFAULT ''"),
    ("bottles", "level_ml", "REAL"),                          # NULL = unopened; else what's left
    ("depots", "serve_first", "INTEGER NOT NULL DEFAULT 0"),
    ("displays", "phone", "INTEGER NOT NULL DEFAULT 0"),
    ("taps", "code", "TEXT NOT NULL DEFAULT ''"),
    ("orders", "source", "TEXT NOT NULL DEFAULT 'guest'"),
    ("taps", "kind", "TEXT NOT NULL DEFAULT 'draught'"),     # draught (PerfectDraft) or slushy (Ninja SLUSHi)
    ("taps", "label", "TEXT NOT NULL DEFAULT ''"),           # slushy: what's in it, e.g. Frozen Margarita
    ("taps", "notes", "TEXT NOT NULL DEFAULT ''"),           # slushy: a line for the guest menu
    ("taps", "cocktail_id", "INTEGER"),                      # slushy: made from this cocktail's recipe
    ("orders", "session_id", "INTEGER"),                     # the bar session it belongs to
    ("displays", "ip", "TEXT NOT NULL DEFAULT ''"),          # a guest phone's address on the Stagger Inn Wi-Fi
    ("bottles", "opened_at", "REAL"),                        # when the first pour came out of it
    ("bottles", "last_poured_at", "REAL"),
    ("bottles", "check_id", "INTEGER"),                       # taken off by this stock check: nobody knows when it went
    ("displays", "offline_alert", "INTEGER NOT NULL DEFAULT 0"),
    ("wines", "options", "TEXT NOT NULL DEFAULT ''"),        # choices guests pick from, e.g. "Still, Sparkling"
    ("wines", "untracked", "INTEGER NOT NULL DEFAULT 0"),    # always available, not counted (coffee, tea, water)
    ("wines", "also_mixer", "INTEGER NOT NULL DEFAULT 0"),   # a soft drink that's also offered as a mixer (cola)   # phone alert if it's gone 10 minutes
    ("cocktails", "image", "TEXT NOT NULL DEFAULT ''"),      # a picture of the drink, found online or uploaded
    ("taps", "image", "TEXT NOT NULL DEFAULT ''"),
    ("wines", "wine_type", "TEXT NOT NULL DEFAULT ''"),      # champagne, sparkling, white, rose, orange, red, dessert, fortified
    ("wines", "main_grape", "TEXT NOT NULL DEFAULT ''"),     # standard spelling, e.g. Sauvignon Blanc
    ("wines", "blend", "TEXT NOT NULL DEFAULT ''"),          # a blend's grapes in order, comma separated
    ("wines", "grape_source", "TEXT NOT NULL DEFAULT ''"),   # label, region (worked out from the appellation) or you
    ("wines", "alcohol_free", "INTEGER NOT NULL DEFAULT 0"), # 0.5% ABV or less: any category
    ("wines", "type_checked", "INTEGER NOT NULL DEFAULT 0"), # 1 once the type is sure (rule, Claude or you); 0 = needs a look
    ("wines", "curated_at", "REAL"),                         # when Claude last went over this wine
    ("wines", "profile", "TEXT NOT NULL DEFAULT ''"),        # JSON: body, sweetness, acidity, tannin, bubbles (1-5)
    ("wines", "about", "TEXT NOT NULL DEFAULT ''"),          # a short paragraph on the producer, place and making
    ("wines", "peak_from", "TEXT NOT NULL DEFAULT ''"),
    ("wines", "peak_to", "TEXT NOT NULL DEFAULT ''"),
    ("wines", "window_basis", "TEXT NOT NULL DEFAULT ''"),   # researched, estimated, label, you
    ("wines", "window_confidence", "TEXT NOT NULL DEFAULT ''"),  # high, medium, low
    ("wines", "window_sources", "TEXT NOT NULL DEFAULT ''"), # JSON list of {title, url}
    ("wines", "researched_at", "REAL"),
    ("wines", "acclaim", "TEXT NOT NULL DEFAULT ''"),        # JSON list of {kind: score|award|producer, text, source, url, points}
    ("wines", "starred", "INTEGER NOT NULL DEFAULT 0"),      # your own "Special" mark
    ("wines", "locked", "TEXT NOT NULL DEFAULT ''"),         # fields you typed yourself: the nightly job never overwrites them           # slushy: a picture of what's in it       # guest (iPad or phone) or bar (poured on the handheld)               # standing barcode on the PerfectDraft (VFC-T0001)       # a guest's own phone (Stagger Inn Wi-Fi)  # guest orders come from here first (the bar fridge)
    ("wines", "deep_at", "REAL"),
    ("wines", "tom_verdict", "TEXT NOT NULL DEFAULT ''"),    # his rating, set by tomlist.refresh(); guests only ever learn of CLASS and CLASS WITH BELLS ON
    ("wines", "tom_url", "TEXT NOT NULL DEFAULT ''"),        # link to his page for the wine                            # when the second, harder research pass last tried this wine
]

CATEGORIES = ["wine", "beer", "cider", "keg", "spirit", "mixer", "soft"]
DEFAULT_SIZE = {"wine": 750, "beer": 330, "cider": 500, "keg": 6000, "spirit": 700, "mixer": 1000, "soft": 330}
SLUSHY_ML = 1890   # Ninja SLUSHi: 1.9 litres maximum fill (the XL takes 2.8, the MAX 3.3)
KEG_ML = 6000   # PerfectDraft kegs are 6 litres

DEFAULT_ROLES = [
    # key, name, kind, url, is_bar, sort
    ("kitchen", "Kitchen", "dashboard", "/kitchen-tablet/home", 0, 10),
    ("bar_guest", "Bar – guest menu", "internal", "", 1, 20),
    ("bar_service", "Bar – service", "internal", "", 1, 30),
    ("guest_room", "Guest room", "dashboard", "/guest-room/home", 0, 40),
    ("standby", "Standby", "internal", "", 0, 50),
    ("off", "Off", "off", "", 0, 60),
]

DEFAULT_SETTINGS = {
    "bar_open": "1",
    "guest_level": "good",
    "curate_enabled": "1",       # the nightly wine research job
    "curate_limit": "25",        # wines per night
    "curate_hour": "2",          # when it runs (local time)
    "curate_deep": "1",          # after the nightly run, try harder on wines it was unsure of
    "curate_deep_limit": "5",    # how many of those a night
    "research_model_deep": "",   # model for that second pass ("" = same as the nightly one)
    "curate_notify": "0",        # morning summary to the phone as well as the admin screen
    # Kitchen things cocktails can use that aren't counted as stock (fruit, juice, eggs...). Set on the handheld.
    "pantry": '["lime", "lemon", "orange", "mint", "cream", "egg white", "orange juice", "pineapple juice"]',
}


def now() -> float:
    return time.time()


def _connect() -> sqlite3.Connection:
    os.makedirs(DATA_DIR, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


_conn: sqlite3.Connection | None = None


def conn() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        _conn = _connect()
    return _conn


@contextmanager
def tx() -> Iterator[sqlite3.Connection]:
    with _lock:
        c = conn()
        try:
            yield c
            c.commit()
        except Exception:
            c.rollback()
            raise


def init() -> None:
    with tx() as c:
        c.executescript(SCHEMA)
        for key, name, kind, url, is_bar, sort in DEFAULT_ROLES:
            c.execute(
                "INSERT OR IGNORE INTO roles(key, name, kind, url, is_bar, sort) VALUES (?,?,?,?,?,?)",
                (key, name, kind, url, is_bar, sort),
            )
        for k, v in DEFAULT_SETTINGS.items():
            c.execute("INSERT OR IGNORE INTO settings(key, value) VALUES (?,?)", (k, v))
        for table, col, decl in MIGRATIONS:
            have = {r[1] for r in c.execute(f"PRAGMA table_info({table})").fetchall()}
            if col not in have:
                c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
                if (table, col) == ("displays", "offline_alert"):
                    # Offline alerts only for the kitchen tablet to start with; turn others on in Displays.
                    c.execute("UPDATE displays SET offline_alert=1 WHERE home_role='kitchen' OR role='kitchen'")
        if not c.execute("SELECT 1 FROM taps").fetchone():
            c.execute("INSERT INTO taps(name, keg_ml) VALUES ('PerfectDraft', 6000)")
        # The bar's draught machine is a PerfectDraft: 6-litre kegs only.
        c.execute("UPDATE taps SET name='PerfectDraft' WHERE name='Tap'")
        c.execute("UPDATE wines SET barcode=NULL WHERE trim(barcode)=''")
        # The bar is open but no session is running (first start after the upgrade): start one now.
        bo = c.execute("SELECT value FROM settings WHERE key='bar_open'").fetchone()
        if (bo is None or bo[0] == "1") \
                and not c.execute("SELECT 1 FROM bar_sessions WHERE closed_at IS NULL").fetchone():
            c.execute("INSERT INTO bar_sessions(opened_at) VALUES (?)", (time.time(),))
        if not c.execute("SELECT 1 FROM taps WHERE kind='slushy'").fetchone():
            c.execute("INSERT INTO taps(name, keg_ml, kind) VALUES ('Ninja SLUSHi', ?, 'slushy')", (SLUSHY_ML,))
        c.execute("UPDATE taps SET code = printf('VFC-T%04d', id) WHERE code = ''")   # blank barcodes collided
        c.execute("UPDATE taps SET keg_ml=6000 WHERE keg_ml=30000 AND item_id IS NULL")
        _stock_log_v1(c)
        _tidy_soft_v1(c)
        _seed_colas_v1(c)
        if not c.execute("SELECT 1 FROM settings WHERE key='colas_always_v1'").fetchone():
            # Bought in multipacks with no barcode on the cans: always on the menu, not counted.
            for producer, name, _, _ in SEEDED_COLAS:
                c.execute("UPDATE wines SET untracked=1 WHERE producer=? AND name=? AND category='soft'", (producer, name))
            c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES ('colas_always_v1', '1')")


# Stock history: one row per bottle per event, written by triggers so every path that changes a bottle
# (handheld, admin counts, pours finishing a bottle, the level reader) is recorded the same way.
# kind: added | moved (shelf_id = where it went, from_shelf = where it was) | finished | removed.
# Undoing something takes its row away rather than adding a counter-row: an Add undone (the bottle is
# deleted) or a finished bottle put back ('in' again) disappears from the history.
_NOW = "((julianday('now') - 2440587.5) * 86400.0)"
STOCK_LOG = f"""
CREATE TABLE IF NOT EXISTS stock_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          REAL NOT NULL,
    kind        TEXT NOT NULL,
    bottle_id   INTEGER,
    wine_id     INTEGER,
    shelf_id    INTEGER,
    from_shelf  INTEGER,
    backfilled  INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS stock_log_shelf ON stock_log(shelf_id, ts);
CREATE INDEX IF NOT EXISTS stock_log_from ON stock_log(from_shelf, ts);
CREATE INDEX IF NOT EXISTS stock_log_wine ON stock_log(wine_id, ts);
CREATE TRIGGER IF NOT EXISTS stock_log_add AFTER INSERT ON bottles WHEN NEW.status = 'in' BEGIN
    INSERT INTO stock_log(ts, kind, bottle_id, wine_id, shelf_id) VALUES (COALESCE(NEW.added_at, {_NOW}), 'added', NEW.id, NEW.wine_id, NEW.shelf_id);
END;
CREATE TRIGGER IF NOT EXISTS stock_log_move AFTER UPDATE OF shelf_id ON bottles
    WHEN NEW.status = 'in' AND NEW.shelf_id IS NOT OLD.shelf_id BEGIN
    INSERT INTO stock_log(ts, kind, bottle_id, wine_id, shelf_id, from_shelf) VALUES ({_NOW}, 'moved', NEW.id, NEW.wine_id, NEW.shelf_id, OLD.shelf_id);
END;
CREATE TRIGGER IF NOT EXISTS stock_log_out AFTER UPDATE OF status ON bottles
    WHEN OLD.status = 'in' AND NEW.status IN ('consumed', 'removed') BEGIN
    INSERT INTO stock_log(ts, kind, bottle_id, wine_id, shelf_id)
    VALUES (COALESCE(NEW.removed_at, {_NOW}), CASE NEW.status WHEN 'consumed' THEN 'finished' ELSE 'removed' END, NEW.id, NEW.wine_id, NEW.shelf_id);
END;
CREATE TRIGGER IF NOT EXISTS stock_log_back AFTER UPDATE OF status ON bottles
    WHEN OLD.status IN ('consumed', 'removed') AND NEW.status = 'in' BEGIN
    DELETE FROM stock_log WHERE id = (SELECT id FROM stock_log WHERE bottle_id = NEW.id AND kind IN ('finished', 'removed') ORDER BY ts DESC, id DESC LIMIT 1);
END;
CREATE TRIGGER IF NOT EXISTS bottle_back AFTER UPDATE OF status ON bottles
    WHEN NEW.status = 'in' AND NEW.check_id IS NOT NULL BEGIN
    UPDATE bottles SET check_id = NULL WHERE id = NEW.id;
END;
CREATE TRIGGER IF NOT EXISTS stock_log_gone AFTER DELETE ON bottles BEGIN
    DELETE FROM stock_log WHERE bottle_id = OLD.id;
END;
"""


def _stock_log_v1(c) -> None:
    fresh = not c.execute("SELECT 1 FROM sqlite_master WHERE name='stock_log'").fetchone()
    c.executescript(STOCK_LOG)
    if "check_id" not in {r[1] for r in c.execute("PRAGMA table_info(stock_log)").fetchall()}:
        c.execute("ALTER TABLE stock_log ADD COLUMN check_id INTEGER")      # which stock check made the change
    if fresh:
        # What we can rebuild from the bottles themselves: when each went in, and when each came out.
        # Moves before today weren't recorded, so a moved bottle shows as added where it is now.
        c.execute("INSERT INTO stock_log(ts, kind, bottle_id, wine_id, shelf_id, backfilled) "
                  "SELECT added_at, 'added', id, wine_id, shelf_id, 1 FROM bottles")
        c.execute("INSERT INTO stock_log(ts, kind, bottle_id, wine_id, shelf_id, backfilled) "
                  "SELECT removed_at, CASE status WHEN 'consumed' THEN 'finished' ELSE 'removed' END, id, wine_id, shelf_id, 1 "
                  "FROM bottles WHERE status IN ('consumed', 'removed') AND removed_at IS NOT NULL")


SEEDED_COLAS = [
    # producer, name, style, also a mixer
    ("Coca-Cola", "Original", "cola", 1),
    ("Diet Coke", "Diet Coke", "diet cola", 1),
    ("Irn-Bru", "Irn-Bru", "Irn-Bru", 0),
]


def _seed_colas_v1(c) -> None:
    """Once: Coca-Cola Original, Diet Coke and Irn-Bru as soft drinks; both Cokes also offered as mixers.
    Skipped for any that's already there. Their pictures are found online after start-up."""
    if c.execute("SELECT 1 FROM settings WHERE key='seed_colas_v1'").fetchone():
        return
    t = time.time()
    have = " | ".join(f"{r[0]} {r[1]}".lower() for r in c.execute("SELECT producer, name FROM wines WHERE category IN ('soft','mixer')"))
    probes = {"Original": ("coca-cola", "coca cola", "coke original"), "Diet Coke": ("diet coke",),
              "Irn-Bru": ("irn-bru", "irn bru", "iron brew")}
    for producer, name, style, mixer in SEEDED_COLAS:
        if any(p in have for p in probes[name]):
            continue
        c.execute("INSERT INTO wines(producer, name, category, style, size_ml, tier, also_mixer, created_at, updated_at) "
                  "VALUES (?, ?, 'soft', ?, 330, 'house', ?, ?, ?)", (producer, name, style, mixer, t, t))
    c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES ('seed_colas_v1', '1')")


def _tidy_soft_v1(c) -> None:
    """Once: water, coffee and tea become one menu item each with choices, always available.
    Sparkling and still water (added as two items) merge into "Water: Still or Sparkling";
    coffee becomes "Black, With milk, Latte"; tea is added as "English breakfast, Peppermint"."""
    if c.execute("SELECT 1 FROM settings WHERE key='tidy_soft_v1'").fetchone():
        return
    t = time.time()
    rows = [dict(zip([d[0] for d in c.execute("SELECT * FROM wines LIMIT 0").description], r))
            for r in c.execute("SELECT * FROM wines WHERE category='soft' ORDER BY id").fetchall()]
    import re as _re
    text = lambda w: f"{w['producer']} {w['name']} {w['style']}".lower()   # noqa: E731

    def merge(match, name, options, add_if_missing):
        hits = [w for w in rows if match(w)]
        if not hits:
            if add_if_missing:
                c.execute("INSERT INTO wines(producer, name, category, style, tier, options, untracked, created_at, updated_at) "
                          "VALUES ('', ?, 'soft', '', 'house', ?, 1, ?, ?)", (name, options, t, t))
            return
        keep = hits[0]
        pic = keep["label_image"] or next((w["label_image"] for w in hits if w["label_image"]), "")
        c.execute("UPDATE wines SET producer='', name=?, style='', options=?, untracked=1, tier='house', "
                  "label_image=?, updated_at=? WHERE id=?", (name, options, pic, t, keep["id"]))
        for w in hits[1:]:
            c.execute("DELETE FROM wines WHERE id=?", (w["id"],))

    merge(lambda w: (("water" in text(w) and not _re.search(r"tonic|soda", text(w)))
                     or w["name"].strip().lower() in ("still", "sparkling")), "Water", "Still, Sparkling", False)
    merge(lambda w: bool(_re.search(r"coffee|latte|espresso|americano", text(w))), "Coffee", "Black, With milk, Latte", False)
    merge(lambda w: bool(_re.search(r"\btea\b|peppermint", text(w))), "Tea", "English breakfast, Peppermint", True)
    c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES ('tidy_soft_v1', '1')")


def rows(sql: str, args: tuple = ()) -> list[dict[str, Any]]:
    with _lock:
        return [dict(r) for r in conn().execute(sql, args).fetchall()]


def row(sql: str, args: tuple = ()) -> dict[str, Any] | None:
    with _lock:
        r = conn().execute(sql, args).fetchone()
        return dict(r) if r else None


def get_setting(key: str, default: str = "") -> str:
    r = row("SELECT value FROM settings WHERE key=?", (key,))
    return r["value"] if r else default


def set_setting(key: str, value: str) -> None:
    with tx() as c:
        c.execute(
            "INSERT INTO settings(key, value) VALUES (?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )


def new_token(nbytes: int = 24) -> str:
    return secrets.token_urlsafe(nbytes)


def new_pair_code() -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ"  # no I or O, easy to read aloud
    return "".join(secrets.choice(alphabet) for _ in range(4))


def next_shelf_code() -> str:
    """Shelf barcodes look like VFC-S0001: short, Code 128 friendly, never reused."""
    r = row("SELECT MAX(id) AS m FROM shelves")
    n = (r["m"] or 0) + 1
    while True:
        code = f"VFC-S{n:04d}"
        if not row("SELECT 1 FROM shelves WHERE code=?", (code,)):
            return code
        n += 1


def dumps(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False)
