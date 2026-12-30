"""Recent chats. Run: python3 tests/test_chats.py"""
import asyncio, os, sys, tempfile, time
from datetime import datetime, timezone
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
tmp = tempfile.mkdtemp()
os.environ.update(TOOLS_DB=os.path.join(tmp, "t.db"), TOOLS_OPTIONS=os.path.join(tmp, "o.json"), TOOLS_NO_LISTEN="1", TOOLS_SIDEBAR="testclient")
from fastapi.testclient import TestClient
from app import chats, ha, main, store, tools
fails = 0
def check(c, m):
    global fails
    if not c: fails += 1; print("FAIL", m)
RUNS = {"mine": {}, "other": {}}
def iso(ago): return datetime.fromtimestamp(time.time() - ago, timezone.utc).isoformat()
def turn(rid, ago, chat, said, answer, pipe="mine"):
    RUNS[pipe][rid] = (iso(ago), [{"type": "run-start"}, {"type": "intent-start", "data": {"intent_input": said, "conversation_id": chat}},
        {"type": "intent-end", "data": {"intent_output": {"conversation_id": chat, "response": {"speech": {"plain": {"speech": answer}}}}}}, {"type": "run-end"}])
down = False
def fake(kind, *a):
    if kind == "config": return {"time_zone": "Europe/London"}
    if down: raise ha.HAError("down")
    cmd, f = a
    if cmd == "assist_pipeline/pipeline/list": return {"pipelines": [{"id": "mine", "conversation_engine": "conversation.claude_peter"}, {"id": "other", "conversation_engine": "conversation.claude"}]}
    if cmd == "assist_pipeline/pipeline_debug/list": return {"pipeline_runs": [{"pipeline_run_id": k, "timestamp": v[0]} for k, v in RUNS[f["pipeline_id"]].items()]}
    if cmd == "assist_pipeline/pipeline_debug/get": return {"events": RUNS[f["pipeline_id"]][f["pipeline_run_id"]][1]}
    raise AssertionError(cmd)
ha.fake = fake
def look(**k): return asyncio.run(tools.run("recent_chats", k))[1]
check(look() == "Nothing kept from then.", "empty")
turn("a", 300, "c1", "can you stop the kitchen from playing", "The kitchen music has stopped.")
turn("z", 200, "x", "something Alison asked", "private to the other assistant", "other")
RUNS["mine"]["v"] = (iso(100), [{"type": "run-start"}, {"type": "stt-start"}, {"type": "error", "data": {"code": "stt-no-text-recognized"}}, {"type": "run-end"}])
RUNS["mine"]["going"] = (iso(1), [{"type": "run-start"}, {"type": "intent-start", "data": {"intent_input": "what did i just ask", "conversation_id": "c2"}}])
t = look()
check("Peter: can you stop the kitchen from playing | You: The kitchen music has stopped." in t, f"the last chat is there: {t}")
check("wasn't picked up" in t, "so is a voice message that wasn't heard")
check("Alison" not in t, "only this assistant's chats")
check("what did i just ask" not in t, "not the one still being answered")
turn("going", 1, "c2", "what did i just ask", "You asked me to stop the music.")
check("what did i just ask" in look(), "picked up once it's finished")
turn("s", 50, "c2", "the shed code is 5521", "I don't keep codes.")
check("5521" not in look() and "hidden" in look() and "5521" not in str(chats.latest()), "codes are never kept")
RUNS["mine"].clear()
check("kitchen" in look(), "kept after Home Assistant has forgotten")
turn("old", 5 * 86400, "c0", "how much gas did we use", "About 100 kWh.")
check("gas" not in look() and "gas" in look(days=7) and "gas" in look(about="the gas"), "older ones by asking or searching")
turn("ancient", 20 * 86400, "c0", "ancient question", "x"); look()
check("ancient" not in str(chats.latest()), "gone after two weeks")
down = True
check("kitchen" in look(), "still works if Home Assistant is busy")
down = False
c = TestClient(main.app)
check(c.get("/api/overview").json()["chats_total"] == chats.count() > 0, "on the page")
check(c.post("/api/memory", json={"do": "clear_chats"}).status_code == 404 and chats.count() > 0, "not deletable from another site")
turn("late", 60, "c9", "before clearing", "x")
c.post("/api/memory", json={"do": "clear_chats"}, headers={"X-House-Tools": "page"})
check(look() == "Nothing kept from then.", "deleted, and not brought back from Home Assistant's own copy")
turn("new", -1, "c10", "after clearing", "y")
check("after clearing" in look(), "carries on afterwards")
print(f"{fails} failures"); sys.exit(bool(fails))
