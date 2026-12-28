"""What page.py says became of each order, and whom it lets look. Run: python3 -m unittest test_page (in this folder)."""
import http.client, json, os, sqlite3, subprocess, sys, tempfile, time, unittest, urllib.parse, uuid

from test_last_word import SCRIPT, at

PAGE = os.path.join(os.path.dirname(SCRIPT), "page.py")
SERVE = "import sys; sys.path.insert(0, %r); import page; page.SOON, page.LOOKING, page.PAUSE = 0.5, 0.3, 0.05; page.serve('the key')" % os.path.dirname(SCRIPT)   # without the pauses, and looked at only while a test asks
CLAUDE = """#!%s
import json, os, sys, time
folder = os.path.dirname(os.path.abspath(__file__))
read = sys.stdin.read()
json.dump({"args": sys.argv[1:], "read": read}, open(folder + "/asked/%%d" %% os.getpid(), "w"))
while os.path.exists(folder + "/waits"):
    time.sleep(0.02)
sys.stdout.write(open(folder + "/says").read())
sys.exit(os.path.exists(folder + "/fails") and open(folder + "/fails").read() in read)
""" % sys.executable


def human(text, when, **more):
    return {"type": "user", "uuid": str(uuid.uuid4()), "timestamp": at(when), "origin": {"kind": "human"}, "cwd": "/shop", "message": {"content": text}, **more}


def claude(when, *blocks, end="end_turn", **more):
    blocks = [{"type": "text", "text": b} if isinstance(b, str) else b for b in blocks]
    return {"type": "assistant", "uuid": str(uuid.uuid4()), "timestamp": at(when), "message": {"content": blocks, "stop_reason": end}, **more}


def tool(name, **given):
    return {"type": "tool_use", "name": name, "input": given}


def event(when, **payload):
    return {"type": "event_msg", "timestamp": at(when), "payload": payload}


def codex(when, kind, text, **item):
    return event(when, type="item_completed", item={"type": kind, "id": str(uuid.uuid4()), "content": [{"type": "text", "text": text}], **item})


class Page(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = os.path.realpath(folder.name)
        for name in (".claude/projects/shop", ".claude/sessions", ".codex/sessions/2026", "bin/asked", "shop"):
            os.makedirs(os.path.join(self.home, name))
        self.write("bin/claude", CLAUDE)
        os.chmod(os.path.join(self.home, "bin/claude"), 0o755)
        self.env = {"HOME": self.home, "PATH": os.path.join(self.home, "bin") + ":" + os.environ["PATH"]}

    def write(self, name, text, mode="w"):
        path = os.path.join(self.home, name)
        with open(path, mode) as f:
            f.write(text)
        return path

    def record(self, name, *lines, folder=".claude/projects/shop"):
        return self.write("%s/%s.jsonl" % (folder, name), "".join(json.dumps(l, separators=(",", ":")) + "\n" for l in lines), "a")

    def codex_chat(self, id, *lines, source="vscode", file=None):
        start = {"type": "session_meta", "timestamp": at(-9000), "payload": {"id": id, "cwd": os.path.join(self.home, "shop"), "source": source}}
        return self.record("rollout-2026-12-26T00-00-00-" + (file or id), start, *lines, folder=".codex/sessions/2026")

    def ask(self, path, method="GET", host=None, key=None, **query):
        """What the running page answers; it is started with the first question."""
        if not hasattr(self, "address"):
            run = subprocess.Popen([sys.executable, "-Bc", SERVE], env=self.env, stderr=subprocess.PIPE, text=True)
            self.addCleanup(run.stderr.close)
            self.addCleanup(run.wait)
            self.addCleanup(run.kill)
            for _ in range(100):
                time.sleep(0.05)
                if os.path.exists(os.path.join(self.home, ".last-word/page.json")):
                    break
            with open(os.path.join(self.home, ".last-word/page.json")) as f:
                self.address = urllib.parse.urlsplit(json.load(f)["address"])
        c = http.client.HTTPConnection("127.0.0.1", self.address.port, timeout=10)
        c.request(method, path + "?" + urllib.parse.urlencode({"k": "the key" if key is None else key, **query}), headers={"Host": host or self.address.netloc})
        answer = c.getresponse()
        body = answer.read().decode()
        c.close()
        return answer, body

    def chats(self, **query):
        answer, body = self.ask("/data", **query)
        self.assertEqual(answer.status, 200, body)
        return json.loads(body)["chats"]

    def press(self, path, order):
        """What a button on an order's row does."""
        return self.ask(path, "POST", id=order["id"], was=order["was"])[0].status

    def states(self):
        return {o["text"]: o["state"] for c in self.chats() for o in c["orders"]}

    def finished(self):
        """The page's data once Claude has answered."""
        while True:
            time.sleep(0.05)
            data = json.loads(self.ask("/data")[1])
            if not data["checking"]:
                return data

    def check(self, says, fails=None):
        """Looks at the page, with a Claude that answers this; what it was asked for each project, and the page's data afterwards."""
        folder = os.path.join(self.home, "bin/asked")
        for name in os.listdir(folder):
            os.remove(os.path.join(folder, name))
        self.write("bin/says", says)
        if fails is not None:   # for the project that says this
            self.write("bin/fails", fails)
        for _ in range(35):
            data = json.loads(self.ask("/data", visible=1)[1])
            if data["checking"] or data["trouble"] or os.listdir(folder):
                break
            time.sleep(0.05)
        data = self.finished()
        asked = []
        for name in os.listdir(folder):
            with open(os.path.join(folder, name)) as f:
                asked.append(json.load(f))
        return asked, data

    def test_where_each_order_stands_in_claude(self):
        self.record("a", human("add a cart", -300), claude(-290, "On it.", end="tool_use"), claude(-280, "The cart is there."), human("and a till", -200), claude(-190, "Starting.", end="tool_use"))
        self.record("b", human("fix the sign", -300), claude(-290, tool("mcp__ccd_turn__wrap_up", recap="The sign is fixed.", ask="Push it?"), end="tool_use"), claude(-280, "All done."))
        self.record("c", human("paint it", -300), claude(-290, tool("AskUserQuestion", questions=[{"question": "Which colour?"}]), end="tool_use"))
        self.record("d", human("sell it", -300), claude(-290, "You've hit your limit", end="stop_sequence", isApiErrorMessage=True))
        self.record("e", human("move it", -300), claude(-290, "Moving.", end="tool_use"), human("[Request interrupted by user]", -280, origin=None))
        self.assertEqual(self.states(), {"add a cart": "answered", "and a till": "working", "fix the sign": "waiting", "paint it": "waiting", "sell it": "stopped", "move it": "stopped"})
        by = {c["orders"][0]["text"]: c for c in self.chats()}
        self.assertEqual((by["fix the sign"]["question"], by["fix the sign"]["orders"][0]["reply"]), ("Push it?", "The sign is fixed."))
        self.assertEqual(by["paint it"]["question"], "Which colour?")

    def test_an_answer_on_a_question_card_is_an_order(self):
        self.record("a", human("paint it", -300), claude(-290, tool("AskUserQuestion", questions=[{"question": "Which colour?"}]), end="tool_use"),
                    {"type": "user", "uuid": "u1", "timestamp": at(-200), "toolUseResult": {"answers": {"Which colour?": "Green"}}, "message": {"content": [{"type": "tool_result"}]}})
        self.record("a", {"type": "user", "uuid": "u2", "timestamp": at(-150), "toolUseResult": {"answers": {"How big?": "[User did not answer this question — they sent a message instead.]"}}, "message": {"content": [{"type": "tool_result"}]}})
        self.codex_chat("01a28bc4-3b05-7551-9ec3-844abe637fed", codex(-100, "UserMessage", '<send_user_message_question_reply>\n[{"question":"Which door?","answer":"The left one"}]\n</send_user_message_question_reply>'))
        orders = {o["text"]: o for c in self.chats() for o in c["orders"]}
        self.assertEqual({text: (o["answers"], o["state"]) for text, o in orders.items() if text != "paint it"}, {"Green": ("Which colour?", "working"), "The left one": ("Which door?", "working")})

    def test_what_the_running_app_says_counts_more(self):
        self.record("a", human("sleep on it", -300), claude(-290, "Working.", end="tool_use"))
        self.write(".claude/sessions/1.json", json.dumps({"pid": os.getpid(), "sessionId": "a", "status": "waiting"}))
        self.assertEqual(self.states(), {"sleep on it": "waiting"})
        self.assertIn("permission", self.chats()[0]["question"])
        os.utime(os.path.join(self.home, ".claude/projects/shop/a.jsonl"), (time.time() - 3600,) * 2)   # nothing written for an hour
        self.write(".claude/sessions/1.json", json.dumps({"pid": os.getpid(), "sessionId": "a", "status": "busy"}))
        self.assertEqual(self.states(), {"sleep on it": "working"})
        self.write(".claude/sessions/1.json", json.dumps({"pid": 99999999, "sessionId": "a", "status": "busy"}))   # that Claude Code is gone
        self.assertEqual(self.states(), {"sleep on it": "stopped"})

    def test_where_each_order_stands_in_codex(self):
        id = "01a28bc4-3b05-7551-9ec3-844abe637fed"
        self.codex_chat(id, event(-500, type="task_started"), codex(-499, "UserMessage", "one", client_id="86772a52-7613-412d-9a53-b16d060ca7f9"), codex(-490, "AgentMessage", "Looking.", phase="commentary"),
                        codex(-480, "UserMessage", "two"), codex(-470, "AgentMessage", "One and two are done.", phase="final_answer"), codex(-460, "UserMessage", "three", client_id="40C504DA-6FF8-400E-B54A-178B2220C941"),
                        codex(-450, "UserMessage", "an agent wrote this", client_id="01a2ab61-81b7-7900-91fb-a272fd06b977"), file="01a28c72-3645-72a1-a8db-968d92280cb2")
        self.codex_chat("01a2ac98-b142-7591-b7e3-27de2dc7255d", codex(-100, "UserMessage", "a program asked this"), source="exec")
        self.codex_chat("01a2ac98-b142-7591-b7e3-27de2dc7255e", codex(-100, "UserMessage", "a helper got this"), source={"subagent": {}})
        db = sqlite3.connect(os.path.join(self.home, ".codex/state_5.sqlite"))
        db.execute("CREATE TABLE threads (id, name, title, cwd, archived)")
        db.execute("INSERT INTO threads VALUES (?, 'Shop front', 'one', ?, 0)", (id, os.path.join(self.home, "shop")))
        db.commit()
        db.close()
        self.assertEqual(self.states(), {"one": "answered", "two": "answered", "three": "working"})
        chat, = self.chats()
        self.assertEqual((chat["name"], chat["project"], chat["link"], chat["orders"][1]["reply"]), ("Shop front", "shop", "codex://threads/" + id, "One and two are done."))

    def test_what_is_not_the_users_order_is_left_out(self):
        self.record("a", human("<system-reminder>be kind</system-reminder>open the shop", -300), human('<pasted_content id="b8ae">a list</pasted_content id="b8ae">', -290),
                    human("a helper is done", -280, origin={"kind": "task-notification"}), human("inside a helper", -270, isSidechain=True), human("a summary", -260, isCompactSummary=True),
                    {"type": "attachment", "uuid": "u1", "timestamp": at(-250), "attachment": {"type": "queued_command", "prompt": "typed meanwhile", "origin": {"kind": "human"}}},
                    {"type": "attachment", "uuid": "u2", "timestamp": at(-240), "attachment": {"type": "queued_command", "prompt": "from another session", "origin": {"kind": "peer"}}}, human("long ago", -90000))
        self.assertEqual(list(self.states()), ["open the shop", "a list", "typed meanwhile"])

    def test_generated_turns_do_not_replace_the_last_real_request(self):
        self.record("a", human("keep this", -100), claude(-90, "Proceed?"),
                    human("a new automatic continuation", -80, origin=None, turnOrigin="host_synthetic"),
                    human("The context window filled up while you were working, so the conversation was compacted. Please continue from where you left off.", -70, origin=None))
        self.codex_chat("01a28bc4-3b05-7551-9ec3-844abe637fed",
                        event(-60, type="task_started", turn_id="turn", turn_attribution={"turn_trigger": "automation_heartbeat_scheduled"}),
                        event(-50, type="item_completed", turn_id="turn", item={"type":"UserMessage", "id":"generated", "content":[{"text":"Recurring reminder"}]}),
                        codex(-40, "UserMessage", "This is an app-generated request for a suggested next user message. The user did not write this message.\nSuggest a reply."),
                        codex(-30, "UserMessage", "Please continue from where you left off."))
        self.assertEqual(self.states(), {"keep this": "waiting", "Please continue from where you left off.": "working"})

    def test_a_chat_continued_elsewhere_shows_its_orders_once(self):
        first = human("build it", -300), claude(-290, "Built.")
        self.record("a", *first)
        self.record("b", *first, human("paint it", -200))
        self.assertEqual(sorted(o["text"] for c in self.chats() for o in c["orders"]), ["build it", "paint it"])

    def test_only_the_question_tool_can_supply_a_card_answer(self):
        self.record("a", human("Check the shop", -120),
                    claude(-100, tool("AskUserQuestion", questions=[{"question": "Open today?"}]) | {"id": "ask"}, end="tool_use"))
        for id, reply in (("other", "Fabricated"), ("ask", "Yes")):
            self.record("a", {"type": "user", "uuid": id, "timestamp": at(-90), "toolUseResult": {"answers": {"Open today?": reply}},
                              "message": {"content": [{"type": "tool_result", "tool_use_id": id}]}})
        self.assertEqual(list(self.states()), ["Check the shop", "Yes"])

    def test_what_the_app_writes_down_again_changes_nothing(self):
        first = human("build it", -300), claude(-290, "Built.")
        self.record("a", *first, human("build it", -200.5), human("build it", -200), *first)
        self.assertEqual([(o["state"], o["reply"]) for o in self.chats()[0]["orders"]], [("answered", "Built."), ("working", ""), ("working", "")])

    def test_the_newest_answer_counts(self):
        id = "01a28bc4-3b05-7551-9ec3-844abe637fed"
        self.codex_chat(id, event(-500, type="task_started"), codex(-490, "UserMessage", "build it"), {"type": "response_item", "timestamp": at(-485), "payload": {"type": "function_call", "name": "request_user_input_async", "arguments": '{"questions":[{"question":"Red or green?"}]}'}},
                        codex(-480, "AgentMessage", "Red or green?", phase="final_answer"), codex(-470, "AgentMessage", "Built, but not painted.", phase="final_answer"), event(-460, type="task_complete"))
        chat, = self.chats()
        self.assertEqual((chat["orders"][0]["reply"], chat["orders"][0]["state"], chat["question"]), ("Built, but not painted.", "waiting", "Red or green?"))
        self.record("a", human("sell it", -300), claude(-290, "Selling."), human("a helper is done", -280, origin={"kind": "task-notification"}), claude(-270, "Sold."))
        self.record("b", human("move it", -300), claude(-290, tool("mcp__ccd_turn__wrap_up", recap="It is moved."), "Moved."), human("a helper is done", -280, origin={"kind": "task-notification"}), claude(-270, "No response requested."))
        self.assertEqual({c["orders"][0]["text"]: c["orders"][0]["reply"] for c in self.chats()[1:]}, {"sell it": "Sold.", "move it": "It is moved."})

    def test_an_order_without_an_answer_does_not_get_the_last_one(self):
        self.codex_chat("01a28bc4-3b05-7551-9ec3-844abe637fed", codex(-490, "UserMessage", "build it"), codex(-480, "AgentMessage", "Built.", phase="final_answer"), event(-470, type="task_complete"),
                        event(-460, type="task_started"), codex(-450, "UserMessage", "paint it"), event(-440, type="task_complete"))
        self.assertEqual([(o["reply"], o["state"]) for o in self.chats()[0]["orders"]], [("Built.", "answered"), ("", "stopped")])

    def test_what_agents_say_to_each_other_is_not_your_answer(self):
        self.codex_chat("01a28bc4-3b05-7551-9ec3-844abe637fed", codex(-490, "UserMessage", "what is 2 x 3?"), codex(-480, "AgentMessage", "It is 6.", phase="final_answer"), event(-470, type="task_complete"),
                        codex(-460, "UserMessage", "an agent asks", client_id="01a2ab61-81b7-7900-91fb-a272fd06b977"), codex(-450, "AgentMessage", "Retry?", phase="final_answer"), event(-440, type="task_complete"))
        self.assertEqual([(o["text"], o["reply"], o["state"]) for o in self.chats()[0]["orders"]], [("what is 2 x 3?", "It is 6.", "answered")])
        self.write("bin/says", "")
        self.assertIn("Retry?", self.check("")[0][0]["read"])   # it can still show what became of the order

    def test_a_question_card_waits_without_an_answer_beside_it(self):
        self.codex_chat("01a28bc4-3b05-7551-9ec3-844abe637fed", codex(-490, "UserMessage", "build it"), {"type": "response_item", "timestamp": at(-485), "payload": {"type": "function_call", "name": "request_user_input_async",
                        "arguments": '{"questions":[{"question":"Red or green?"}]}'}}, event(-460, type="task_complete"))
        self.assertEqual((self.states(), self.chats()[0]["question"]), ({"build it": "waiting"}, "Red or green?"))

    def test_an_order_from_an_older_claude_code(self):
        self.record("a", {"type": "user", "uuid": "u1", "timestamp": at(-300), "message": {"role": "user", "content": "build it"}})
        self.assertEqual(self.states(), {"build it": "working"})

    def test_a_table_does_not_swallow_what_follows(self):
        self.record("a", human("build it", -300), claude(-290, "Here:\n| a | b |\n|---|---|\nNo, it is not built."))
        self.assertEqual(self.chats()[0]["orders"][0]["reply"], "Here: No, it is not built.")

    def test_only_what_is_new_is_read_again(self):
        path = self.record("a", human("build it", -300))
        self.assertEqual(self.states(), {"build it": "working"})
        line = json.dumps(claude(-1, "Built.")) + "\n"
        self.write(path, line[:40], "a")   # still being written
        self.assertEqual(self.states(), {"build it": "working"})
        self.write(path, line[40:], "a")
        self.assertEqual(self.states(), {"build it": "answered"})

    def test_a_long_record_is_read_from_where_the_time_begins(self):
        filler = json.dumps({"type": "progress", "timestamp": at(-90000), "data": "x" * 100000}, separators=(",", ":")) + "\n"
        path = self.record("a", human("long ago", -90000))
        self.write(path, filler * 100, "a")
        self.record("a", human("first", -80000))
        self.write(path, filler.replace(at(-90000), at(-70000)) * 170, "a")
        self.record("a", human("last", -60))
        self.assertEqual(list(self.states()), ["first", "last"])

    def test_claude_judges_what_is_new_and_only_that(self):
        self.record("a", human("build it", -500), claude(-490, "Built it."), human("paint it", -400), claude(-390, "Later."), human("sell it", -300), claude(-290, "Selling."), human("hello", -200), claude(-190, "Hi."))
        self.record("b", human("do not sell it", -100), claude(-90, "All right."), human("wait", -50))
        (asked,), data = self.check("1 | done | Build the shop |\n2 | open | Paint the shop | Painting was put off.\n3 | overtaken 5 | Sell the shop | You want to keep it.\n4 | answered | Say hello\n5 | overtaken 2 | Keep it | an older one cannot\n99 | done | No such order |\n6 | open | Wait | still being worked on\nThat is all.")
        orders = {o["text"]: o for c in data["chats"] for o in c["orders"]}
        self.assertEqual({t: (o["state"], o["title"], o.get("why")) for t, o in orders.items()}, {
            "build it": ("done", "Build the shop", ""), "paint it": ("open", "Paint the shop", "Painting was put off."), "sell it": ("overtaken", "Sell the shop", "You want to keep it."),
            "hello": ("answered", "Say hello", ""), "do not sell it": ("answered", "", None), "wait": ("working", "Wait", None)})   # one still being worked on gets only its title
        self.assertEqual(orders["sell it"]["by"], orders["do not sell it"]["id"])
        self.assertTrue(asked["read"].endswith("for each of these numbers: 1, 2, 3, 4, 5, 6"))
        self.assertIn("--no-session-persistence", asked["args"])   # it leaves no chat behind
        self.assertEqual(asked["args"][asked["args"].index("--tools") + 1], "")   # what an order says can make it do nothing
        self.assertEqual(self.check("")[0], [])   # nothing happened since
        self.record("a", claude(2, "I painted it after all.", tool("mcp__ccd_turn__wrap_up", recap="It is painted.")))
        (asked,), data = self.check("1 | done | Other words for it |\n2 | overtaken 4 | Sell the shop | You want to keep it.")
        self.assertIn("SO FAR: open | Paint the shop | Painting was put off.", asked["read"])
        self.assertIn("It is painted.", asked["read"])
        self.assertNotIn("build it", asked["read"])   # settled, and nothing new about it
        self.assertEqual([(o["state"], o["title"]) for o in data["chats"][0]["orders"]][1], ("done", "Paint the shop"))

    def test_what_was_done_can_come_open_again(self):
        self.codex_chat("01a28bc4-3b05-7551-9ec3-844abe637fed", codex(-490, "UserMessage", "build it"), codex(-480, "AgentMessage", "Built.", phase="final_answer"), event(-470, type="task_complete"))
        self.record("a", human("paint it", -300, cwd=os.path.join(self.home, "shop")), claude(-290, "Later."))
        self.check("1 | done | Build the shop |\n2 | open | Paint the shop | Not yet.")
        self.record("rollout-2026-12-26T00-00-00-01a28bc4-3b05-7551-9ec3-844abe637fed", codex(2, "UserMessage", "an agent asks", client_id="01a2ab61-81b7-7900-91fb-a272fd06b977"),
                    codex(3, "AgentMessage", "I had to take the shop down again.", phase="final_answer"), event(3, type="task_complete"), folder=".codex/sessions/2026")
        self.record("a", claude(3, "Still later."))
        (asked,), _ = self.check("1 | open | Build the shop | It was taken down again.\n2 | open | Paint the shop | Not yet.")
        self.assertTrue(asked["read"].endswith("numbers: 1, 2"))   # settled, but its agent said something new
        self.assertIn("SO FAR: done | Build the shop | \nSINCE THEN: I had to take the shop down again.", asked["read"])
        self.assertEqual(self.states()["build it"], "open")

    def test_an_unfinished_one_says_which_work_deals_with_it(self):
        self.record("a", human("answer Hal", -500), claude(-490, "I have to check the server first."), human("then check it", -400), claude(-390, "Checking.", end="tool_use"))
        self.check("1 | open 2 | Answer Hal | The server is still being checked.\n2 | open 9 | Check the server | no such number")
        answer, check = self.chats()[0]["orders"]
        self.assertEqual((answer["state"], answer["hand"], check["state"], "hand" in check), ("open", check["id"], "working", False))
        self.assertEqual(self.press("/tell", answer), 404)   # nobody changed their mind here
        self.record("a", claude(2, "The server is fine."))
        self.assertIn("SO FAR: open 2 | Answer Hal | The server is still being checked.", self.check("")[0][0]["read"])

    def test_what_claude_left_out_is_not_lost(self):
        self.record("a", human("build it", -500), claude(-490, "Later."))
        self.check("1 | open | Build the shop | Not yet.")
        self.record("b", human("how far is it?", 2), claude(3, "The shop is built."))
        self.check("2 | answered | How far the shop is |")
        self.record("c", human("hello", 4), claude(5, "Hello."))
        self.assertIn("The shop is built.", self.check("")[0][0]["read"])

    def test_one_project_that_fails_does_not_stop_the_others(self):
        self.record("a", human("build it", -500, cwd="/one"), claude(-490, "Built it."))
        self.record("b", human("paint it", -400, cwd="/two"), claude(-390, "Painted."))
        _, data = self.check("1 | done | Carry it out |", fails="build it")
        self.assertIn("could not read", data["trouble"])
        self.assertEqual(self.states(), {"build it": "answered", "paint it": "done"})

    def test_a_change_of_mind_shows_while_the_agent_still_works(self):
        self.record("a", human("set up a server", -300), claude(-290, "Setting it up.", end="tool_use"))
        self.record("b", human("no server", -200), claude(-190, "All right."))
        self.check("1 | overtaken 2 | Set up a server | You want none.\n2 | done | No server |")
        self.assertEqual(self.states(), {"set up a server": "overtaken", "no server": "done"})
        self.record("a", claude(2, "Half way.", end="tool_use"))
        self.assertEqual(self.states()["set up a server"], "overtaken")
        self.record("a", claude(3, "The server is up."))
        asked = self.check("1 | overtaken 2 | Set up a server | It is up, and you want none.")[0][0]["read"]   # it still knows what was said against it
        self.assertIn("SO FAR: overtaken 2 | Set up a server | You want none.\nSINCE THEN: Half way. / The server is up.", asked)
        self.assertEqual(self.states()["set up a server"], "overtaken")

    def test_an_archived_chat_waits_for_nothing(self):
        self.record("a", human("fix the sign", -300, entrypoint="claude-desktop"), claude(-290, "Fixed. Shall I push it?"))
        app = "Library/Application Support/Claude/claude-code-sessions/x/y"
        os.makedirs(os.path.join(self.home, app))
        chat = {"cliSessionId": "a", "sessionId": "local_1", "title": "Signs", "cwd": "/shop"}
        self.write(app + "/local_1.json", json.dumps(chat))
        self.assertEqual((self.chats()[0]["question"], self.chats()[0]["archived"]), ("Shall I push it?", False))
        self.write(app + "/local_1.json", json.dumps(dict(chat, isArchived=True)))
        self.assertEqual((self.chats()[0]["question"], self.chats()[0]["archived"]), ("", True))
        self.record("b", human("paint it", -200), claude(-190, "Later."))
        self.assertTrue(self.check("2 | open | Paint the shop | Not yet.")[0][0]["read"].endswith("numbers: 2"))
        self.record("a", claude(2, "By the way."))
        self.assertEqual(self.check("")[0], [])   # and Claude reads nothing for it
        os.remove(os.path.join(self.home, app, "local_1.json"))   # deleted in the app
        self.assertTrue(self.chats()[0]["archived"])

    def test_your_word_counts_more_than_a_check_that_was_running(self):
        self.record("a", human("build it", -500), claude(-490, "Built it."))
        self.write("bin/waits", "")
        self.write("bin/says", "1 | forgotten | Build it | It was left.")
        while self.ask("/data", visible=1) and not os.listdir(os.path.join(self.home, "bin/asked")):
            time.sleep(0.02)
        self.record("a", claude(-10, "Built and painted. Shall I sell it?"))
        self.assertEqual(self.press("/done", self.chats()[0]["orders"][0]), 200)
        os.remove(os.path.join(self.home, "bin/waits"))
        self.finished()
        self.assertEqual((self.chats()[0]["orders"][0]["state"], self.chats()[0]["orders"][0]["yours"]), ("answered", True))

    def test_a_cancellation_that_was_taken_back_is_judged_again(self):
        self.record("a", human("build it", -500), claude(-490, "Building."))
        self.record("b", human("do not build it", -400), claude(-390, "All right."))
        self.check("1 | overtaken 2 | Build it | You cancelled it.\n2 | done | Leave it |")
        self.record("c", human("build it after all", 2), claude(3, "All right."))
        (asked,), _ = self.check("")
        self.assertTrue(asked["read"].endswith("numbers: 1, 3"))
        self.assertIn("SO FAR: overtaken 2 | Build it | You cancelled it.", asked["read"])

    def test_two_projects_with_one_name_are_judged_apart(self):
        self.record("a", human("build it", -500, cwd="/one/shop"), claude(-490, "Built it."))
        self.record("b", human("do not build it", -400, cwd="/two/shop"), claude(-390, "All right."))
        self.assertEqual([a["read"].partition("numbers: ")[2] for a in self.check("")[0]], ["1", "1"])

    def test_a_record_that_goes_away_stops_nothing(self):
        path = self.record("a", human("build it", -500), claude(-490, "Built it."))
        self.record("b", human("paint it", -400), claude(-390, "Painted."))
        self.states()
        os.remove(path)
        self.assertEqual(self.check("")[1]["checking"], "")
        self.assertEqual(self.states()["paint it"], "answered")

    def test_an_order_it_does_not_know_is_refused(self):
        self.record("a", human("build it", -500), claude(-490, "Built it."))
        id = self.chats()[0]["orders"][0]["id"]
        for path, given in (("/done", {}), ("/done", {"id": "x"}), ("/tell", {"id": "x"}), ("/tell", {"id": id}), ("/open", {"id": "x"}), ("/data", {"hours": "x"})):
            self.assertEqual(self.ask(path, "GET" if path == "/data" else "POST", **given)[0].status, 404, (path, given))

    def test_a_check_that_fails_says_why(self):
        self.record("a", human("build it", -500), claude(-490, "Built it."))
        _, data = self.check("Not logged in", fails="")
        self.assertEqual((data["trouble"], data["checking"], data["chats"][0]["orders"][0]["state"]), ("Claude could not read what is new: Not logged in", "", "answered"))

    def test_without_claude_code_it_says_what_it_needs(self):
        self.env["PATH"] = "/usr/bin:/bin"
        self.codex_chat("01a28bc4-3b05-7551-9ec3-844abe637fed", codex(-100, "UserMessage", "build it"), codex(-90, "AgentMessage", "Built.", phase="final_answer"), event(-80, type="task_complete"))
        self.assertIn("needs Claude Code", self.check("")[1]["trouble"])

    def test_you_can_say_that_it_is_done(self):
        self.record("a", human("fix the sign", -300), claude(-290, "Fixed. Shall I push it?"))
        self.assertEqual(self.states(), {"fix the sign": "waiting"})
        before = self.chats()[0]["orders"][0]
        self.assertEqual(self.press("/done", before), 200)
        self.assertEqual(self.press("/done", before), 404)   # what the click was about has changed
        self.assertEqual((self.states(), self.chats()[0]["question"]), ({"fix the sign": "answered"}, ""))   # a question put aside is no work done
        self.assertEqual(self.check("1 | forgotten | Fix the sign | no")[0], [])   # nobody is asked about it any more
        self.record("a", human("so push it", -200), claude(-190, "Pushed."))
        self.assertTrue(self.chats()[0]["orders"][0]["yours"])   # still put aside
        self.press("/done", self.chats()[0]["orders"][1])
        self.assertEqual(self.states()["so push it"], "done")

    def test_done_and_hidden_can_be_undone(self):
        self.record("a", human("paint it", -300), claude(-290, "Later."), human("fix the sign", -200), claude(-190, "Shall I?"))
        self.check("1 | open | Paint the shop | Not painted yet.\n2 | open | Fix the sign | It asks first.")
        def first(): return self.chats()[0]["orders"][0]
        for button in "/done", "/later":
            before = first()
            self.assertEqual([self.press(button, before) for _ in range(2)], [200, 404])   # the second click was about what it was before
            self.assertEqual((first()["state"], first().get("later", 0) > time.time(), first()["title"]), ("done", False, "Paint the shop") if button == "/done" else ("open", True, "Paint the shop"))
            self.record("c", human("hello " + button, 2), claude(3, "Hello."))
            (asked,), _ = self.check("")
            self.assertNotIn("paint it", asked["read"])   # Claude is not asked about it meanwhile
            self.assertEqual(self.press("/undo", first()), 200)
            self.assertEqual((first()["state"], first()["why"], "later" in first()), ("open", "Not painted yet.", False))
        self.assertEqual(self.press("/undo", first()), 404)
        self.record("b", human("sell it", -100), claude(-90, "You've hit your limit", isApiErrorMessage=True))
        def sale(): return next(o for c in self.chats() for o in c["orders"] if o["text"] == "sell it")
        self.assertEqual((sale()["state"], self.press("/done", sale())), ("stopped", 200))
        self.record("b", {"type": "custom-title", "customTitle": "Shop"})   # a new name is no new answer
        self.assertEqual(sale()["state"], "done")
        self.record("b", claude(-10, "Selling it now.", end="tool_use"))
        self.assertEqual(sale()["state"], "working")
        asks = self.chats()[0]["orders"][1]
        self.press("/later", asks)
        self.assertEqual(self.press("/undo", self.chats()[0]["orders"][1]), 200)
        self.assertEqual((self.states()["fix the sign"], self.chats()[0]["question"]), ("waiting", "Shall I?"))

    def test_a_dismissed_question_is_gone_for_all_it_was_about(self):
        path = self.record("a", human("build it", -300), claude(-295, "Building.", end="tool_use"), human("paint it", -290), claude(-280, tool("AskUserQuestion", questions=[{"question": "Red or green?"}]), end="tool_use"))
        self.assertEqual(self.press("/done", self.chats()[0]["orders"][1]), 200)
        self.assertEqual((self.states(), self.chats()[0]["question"]), ({"build it": "answered", "paint it": "answered"}, ""))
        self.write(path, json.dumps({"type": "custom-title", "customTitle": "Shop"}) + "\n", "a")   # a new name is no new answer
        self.assertEqual(self.states(), {"build it": "answered", "paint it": "answered"})
        self.assertEqual(self.press("/undo", self.chats()[0]["orders"][0]), 200)
        self.assertEqual((self.states(), self.chats()[0]["question"]), ({"build it": "waiting", "paint it": "waiting"}, "Red or green?"))

    def test_the_other_agent_is_told_with_one_click(self):
        shop = os.path.join(self.home, "shop")
        self.record("a", human("set up a separate server", -300, cwd=shop), claude(-290, "Setting it up."))
        self.record("b", human("no, nothing separate", -200, cwd=shop), claude(-190, "All right."))
        self.check("1 | overtaken 2 | Set up a server | You want none.\n2 | done | Nothing separate |")
        self.record("c", human("set it up after all", 2, cwd=shop), claude(3, "All right."))
        self.assertEqual(self.press("/tell", self.chats()[0]["orders"][0]), 404)   # the user has said more since: that has to be read first
        os.remove(os.path.join(self.home, ".claude/projects/shop/c.jsonl"))
        old = self.chats()[0]["orders"][0]
        self.assertEqual([self.press("/tell", old) for _ in range(2)], [200, 404])   # once is enough
        self.assertEqual(self.chats()[0]["orders"][0]["note"], "left")
        step = {"session_id": "a", "transcript_path": os.path.join(self.home, ".claude/projects/shop/a.jsonl"), "cwd": shop, "hook_event_name": "PostToolUse"}
        heard = subprocess.run([sys.executable, "-I", SCRIPT, "hook"], input=json.dumps(step), capture_output=True, text=True, env=self.env).stdout
        self.assertIn("no, nothing separate", heard)
        self.assertIn("set up a separate server", heard)
        self.assertEqual((self.chats()[0]["orders"][0]["note"], self.chats()[0]["orders"][0]["state"]), ("heard", "overtaken"))

    def test_it_opens_the_chat(self):
        self.write("bin/open", '#!/bin/sh\nprintf %s "$1" > "$HOME/opened"\n')
        os.chmod(os.path.join(self.home, "bin/open"), 0o755)
        self.codex_chat("01a28bc4-3b05-7551-9ec3-844abe637fed", codex(-100, "UserMessage", "build it"))
        self.assertEqual(self.press("/open", self.chats()[0]["orders"][0]), 200)
        with open(os.path.join(self.home, "opened")) as f:
            self.assertEqual(f.read(), "codex://threads/01a28bc4-3b05-7551-9ec3-844abe637fed")

    def test_live_updates_while_claude_is_busy(self):
        self.record("a", human("Add the cart", -300), claude(-290, "I will check."))
        self.write("bin/waits", "")
        self.write("bin/says", "1 | done | Add the cart |")
        self.ask("/")
        client = http.client.HTTPConnection(self.address.hostname, self.address.port, timeout=5)
        self.addCleanup(client.close)
        client.request("GET", "/events?" + urllib.parse.urlencode({"k": "the key", "hours": 72}))
        stream = client.getresponse()
        self.addCleanup(stream.close)
        self.assertEqual(stream.getheader("Content-Type").split(";")[0], "text/event-stream")

        def until(ready):
            for _ in range(20):
                line = stream.readline()
                self.assertTrue(line.startswith(b"data:"))
                update = json.loads(line[5:])
                self.assertEqual(stream.readline(), b"\n")
                self.assertEqual(update["hours"], 72)
                if ready(update):
                    return update["chats"]
            self.fail("No matching update")

        until(lambda data: data["checking"])
        self.record("a", human("Check stock", -90), claude(-70, "Which warehouse?"))
        self.assertEqual(until(lambda data: data["chats"][0]["question"])[0]["question"], "Which warehouse?")
        self.codex_chat("01a28bc4-3b05-7551-9ec3-844abe637fed", codex(-40, "UserMessage", "Check delivery"))
        self.assertEqual({c["app"] for c in until(lambda data: len(data["chats"]) == 2)}, {"Claude Code", "Codex"})
        os.remove(os.path.join(self.home, "bin/waits"))
        until(lambda data: any(o["state"] == "done" for c in data["chats"] for o in c["orders"]))

    def test_only_who_knows_the_address_can_look(self):
        self.record("a", human("build it", -300), claude(-290, "Built."))
        page, body = self.ask("/")
        self.assertEqual((page.status, "connect-src 'self'" in page.headers["Content-Security-Policy"], "build it" in body), (200, True, False))
        for path, method in (("/", "GET"), ("/data", "GET"), ("/events", "GET"), ("/done", "POST"), ("/tell", "POST"), ("/open", "POST"), ("/later", "POST"), ("/undo", "POST")):
            self.assertEqual(self.ask(path, method, key="")[0].status, 404)
            self.assertEqual(self.ask(path, method, key="ключ")[0].status, 404)
            self.assertEqual(self.ask(path, method, host="evil.example:%d" % self.address.port)[0].status, 404)
        self.assertEqual(self.ask("/done")[0].status, 404)   # looking changes nothing
        self.assertEqual(os.stat(os.path.join(self.home, ".last-word/page.json")).st_mode & 0o777, 0o600)

    def test_starting_it_twice_gives_the_same_page(self):
        self.env.update(http_proxy="http://127.0.0.1:9", HTTP_PROXY="http://127.0.0.1:9")   # the address goes to no proxy
        first, second = (subprocess.run([sys.executable, "-I", PAGE], capture_output=True, text=True, env=self.env).stdout.strip() for _ in range(2))
        with open(os.path.join(self.home, ".last-word/page.json")) as f:
            self.addCleanup(os.kill, json.load(f)["pid"], 15)
        self.assertRegex(first, r"^http://127\.0\.0\.1:\d+/\?k=\S{20,}$")
        self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()
