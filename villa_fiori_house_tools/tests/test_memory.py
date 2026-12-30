"""The assistant's memory. Run: python3 tests/test_memory.py"""
import asyncio, os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
tmp = tempfile.mkdtemp()
os.environ.update(TOOLS_DB=os.path.join(tmp, "t.db"), TOOLS_OPTIONS=os.path.join(tmp, "o.json"), TOOLS_NO_LISTEN="1", TOOLS_SIDEBAR="testclient")
from fastapi.testclient import TestClient
from app import gate, main, mcp, memory, store
fails = 0
def check(c, m):
    global fails
    if not c: fails += 1; print("FAIL", m)
def rpc(method, **p): return asyncio.run(mcp.handle({"jsonrpc": "2.0", "id": 1, "method": method, "params": p}, "t"))["result"]
def call(tool, /, **a):
    r = rpc("tools/call", name=tool, arguments=a); return not r["isError"], r["content"][0]["text"]
def about(n): return next(t["description"] for t in rpc("tools/list")["tools"] if t["name"] == n)
check("none in this copy" in about("remember") and call("remember", do="list")[1] == "Nothing has been remembered yet.", "starts empty")
ok, t = call("remember", do="add", note="Someone likes the snug at 21 in the evening")
check(ok and "note 1" in t and "Up to date now" in t and "snug at 21" in t, f"saved and told at once: {t}")
t = call("remember", do="list")[1]
check(t == "1. Someone likes the snug at 21 in the evening", f"the live list: {t}")
check("snug at 21" in about("remember"), "in the tool list, so every chat has it")
check("Up to date" not in call("house_notes")[1], "not repeated once the list has it")
check(call("remember", do="add", note="someone likes the snug at 21 in the evening")[1].startswith("Saved as note 1"), "no duplicates")
for bad in ("The alarm code is 4821", "wifi password is bluebell", "Peter's PIN: 1234", "safe combination 12 34 56", "card 4111 1111 1111 1111", "token = abcdefgh", "The garage door code is 9-9-1-2", "key safe code 5521", "Remember the shed code is 5521", "bike lock code: 1 2 3 4", "x" * 301, "  "):
    ok, t = call("remember", do="add", note=bad)
    check(not ok, f"refused: {bad[:40]}")
log = str(store.activity())
check("4821" not in log and "bluebell" not in log and "snug at 21" not in log, "the log never holds what a note said")
for fine in ("The dinner reservation at the pub is usually 7pm", "Milk comes Monday and Thursday at about 02:00", "Call the living room the Majlis", "The guest room valve shows F5 when it can't find the pin", "Peter prefers short answers", "The boiler was serviced in November 2026"):
    ok, t = call("remember", do="add", note=fine); check(ok, f"allowed: {fine} -> {t}")
check(call("remember", do="change", number=1, note="Someone likes the snug at 20.5")[0] and "20.5" in about("remember"), "changed")
check(call("remember", do="remove", number=1)[0] and "20.5" not in about("remember"), "removed")
check(not call("remember", do="remove", number=99)[0] and not call("remember", do="remove")[0], "a missing note is an error")
memory.set_house_notes("# House\nBig house.\n## Rooms\nMajlis is the living room.\n## Heating\nRooms lead.\n### Bar\nWine and beer.")
check(list(memory.sections()) == ["Overview", "Rooms", "Heating", "Bar"] and "Rooms; Heating" in about("house_notes"), "house notes in sections")
check("Rooms lead" in call("house_notes", topic="how is heating set up")[1] and "Majlis" in call("house_notes", topic="living")[1], "finds the right section")
check("house_notes" in [t["name"] for t in rpc("tools/list")["tools"]], "listed")
# notes can't loosen anything: the gate has no way to read them
src = open(gate.__file__).read() + open(os.path.join(os.path.dirname(gate.__file__), "approvals.py")).read()
check("memory" not in src and "notes" not in src, "the gate and approvals never look at the notes")
c = TestClient(main.app); H = {"X-House-Tools": "page"}
check(c.post("/api/memory", json={"do": "add", "text": "sneaky"}).status_code == 404, "another site can't write notes")
check(c.post("/api/memory", json={"do": "add", "text": "From the page"}, headers=H).status_code == 200, "the page can")
i = memory.notes()[-1]["id"]
check(c.post("/api/memory", json={"do": "change", "id": i, "text": "Changed"}, headers=H).status_code == 200 and memory.notes()[-1]["text"] == "Changed", "page change")
check(c.post("/api/memory", json={"do": "remove", "id": i}, headers=H).status_code == 200, "page delete")
check(c.post("/api/memory", json={"do": "house", "text": "password: hunter22"}, headers=H).status_code == 400, "no secrets in the house notes")
check(c.get("/api/house-notes").json()["text"].startswith("# House"), "page reads the house notes")
main.SIDEBAR = {"nobody"}
check(c.get("/api/house-notes").status_code == 404 and c.post("/api/memory", json={"do": "add", "text": "x"}, headers=H).status_code == 404 and c.get("/api/overview").status_code == 404, "only the sidebar")
for n in range(200):
    try: memory.add(f"note number {n} " + "y" * 200, "t")
    except memory.ToolError: break
check(len(memory.notes()) == memory.MOST and len(about("remember")) < 8000, "bounded")
print(f"{fails} failures"); sys.exit(bool(fails))
