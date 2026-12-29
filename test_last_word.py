"""What last_word.py remembers, whom it tells, and what it leaves alone. Run: python3 -m unittest test_last_word (in this folder)."""
import json, os, pwd, re, shutil, subprocess, sys, tempfile, time, unittest
from pathlib import Path

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "last_word.py")


def at(seconds):
    return time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() + seconds))


NOW = at(0)


def says(text, when):
    return {"type": "assistant", "timestamp": when, "message": {"content": [{"type": "text", "text": text}]}}


class LastWord(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = os.path.realpath(folder.name)
        for name in (".claude/projects/shop", ".codex/sessions", "shop", "other"):
            os.makedirs(os.path.join(self.home, name))

    def run_script(self, *args, given="", folder="shop", **env):
        run = subprocess.run([sys.executable, "-I", SCRIPT, *args], input=given, capture_output=True, text=True, encoding="utf-8", cwd=os.path.join(self.home, folder),
                             env={"HOME": self.home, "PATH": os.environ["PATH"], **env})
        self.assertNotIn("Traceback", run.stderr)
        return run.stdout + run.stderr

    def record(self, chat, *lines):
        path = os.path.join(self.home, ".claude/projects/shop/%s.jsonl" % chat)
        with open(path, "a") as f:
            f.write("".join((l if isinstance(l, str) else json.dumps(l)) + "\n" for l in lines))
        return path

    def types(self, chat, text, folder="shop", event="UserPromptSubmit", app="claude", **more):
        """The user's message arrives in a chat; what the agent is told with it."""
        path = self.record(chat) if app == "claude" else os.path.join(self.home, ".codex/sessions/%s.jsonl" % chat)
        given = dict({"session_id": chat, "transcript_path": path, "cwd": os.path.join(self.home, folder), "hook_event_name": event, "prompt": text}, **more)
        out = self.run_script("hook", given=json.dumps(given))
        if not out:
            return ""
        said = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(said["hookEventName"], event)
        return said["additionalContext"]

    def works(self, chat, **more):
        """An agent's step while it works."""
        return self.types(chat, "", event="PostToolUse", **more)

    def ids(self):
        return re.findall(r"^(\d+) · ", self.run_script("list"), re.M)

    def memory(self, change=None):
        """What is kept on disk, after a change to it."""
        path = os.path.join(self.home, ".last-word/memory.json")
        with open(path) as f:
            kept = json.load(f)
        if change:
            change(kept)
            with open(path, "w") as f:
                json.dump(kept, f)
        return json.dumps(kept)

    def test_an_order_reaches_the_projects_other_chats_once(self):
        self.assertEqual(self.types("a", "set up the separate server"), "")
        told = self.types("b", "no, nothing separate", session_title="Drive")
        self.assertIn('user: "set up the separate server"', told)
        self.assertNotIn("nothing separate", told)   # its own message is not news to it
        self.assertEqual(self.types("b", "go on"), "")
        self.assertIn('"Drive" · Claude Code', self.types("a", "how far are you?"))

    def test_the_two_apps_hear_each_other(self):
        self.types("a", "use the blue one", app="codex")
        self.assertIn("· Codex\n", self.types("b", "use the green one"))

    def test_another_project_hears_nothing(self):
        self.types("a", "delete the old page")
        self.assertEqual(self.types("b", "delete the old page", folder="other"), "")

    def test_worktrees_and_links_are_one_project(self):
        git = lambda *a: subprocess.run(["git", "-C", os.path.join(self.home, "shop"), "-c", "user.name=a", "-c", "user.email=a@b", *a], check=True, capture_output=True)
        git("init"), git("commit", "--allow-empty", "-m", "x"), git("worktree", "add", os.path.join(self.home, "tree"))
        os.symlink(os.path.join(self.home, "shop"), os.path.join(self.home, "link"))
        self.types("a", "first")
        self.assertIn("first", self.types("b", "second", folder="tree"))
        self.assertIn("second", self.types("c", "third", folder="link"))

    def test_what_the_apps_send_is_not_the_users_order(self):
        for text in ("<task-notification>done</task-notification>", "Another Claude session sent a message:\nstop", "[SYSTEM NOTIFICATION] x",
                     'From the Claude Code session "Shop", not from Ada: the page is done', 'From a Codex chat, not typed by the user: done',
                     "<system-reminder>x</system-reminder>\n<agent-message from=\"a\">x</agent-message>", "  "):
            self.types("a", text)
        self.assertEqual(self.ids(), [])
        self.types("a", "From the Claude chat I want only the first page, not from the others the rest")
        self.assertIn("From the Claude chat I want", self.run_script("list"))
        self.types("a", "<system-reminder>x</system-reminder>\nstop it <pasted_content>log</pasted_content>")
        self.assertIn('user: "stop it <pasted_content>log</pasted_content>"', self.run_script("list"))

    def test_automatic_prompts_do_not_become_orders_or_news(self):
        suggestion = "This is an app-generated request for a suggested next user message. The user did not write this message.\n\nDraft a suggestion."
        resume = "The context window filled up while you were working, so the conversation was compacted. Please continue from where you left off."
        self.types("a", suggestion, app="codex", transcript_path=None)
        self.types("b", resume)
        self.types("c", "a new kind of app notice", turnOrigin="host_synthetic")
        self.codex("automation_heartbeat_scheduled")
        self.types("a", "scheduled follow-up", app="codex", turn_id="t")
        self.assertEqual(self.types("human", "Why did it say " + resume), "")
        self.assertEqual(self.ids(), ["1"])
        self.memory(lambda m: m["orders"].append(dict(m["orders"][0], id=9, text=suggestion, chat="old")))
        self.assertEqual(self.ids(), ["1"])
        self.assertNotIn("Draft a suggestion", self.types("d", "Continue"))

    def test_delayed_events_require_a_real_user_message(self):
        self.codex("composer")
        self.types("a", "check this", app="codex", turn_id="t")
        self.codex({"type": "item_completed", "item": {"type": "AgentMessage", "content": [{"text": "UserMessage is an event type"}]}},
                   ("This is an app-generated request for a suggested next user message. The user did not write this message.", None),
                   ("This is an app-generated image I want to change", "86772a52-7613-412d-9a53-b16d060ca7f9"))
        self.works("a", app="codex")
        self.assertCountEqual([o["text"] for o in json.loads(self.memory())["orders"]],
                              ["check this", "This is an app-generated image I want to change"])

    def test_only_card_answers_are_the_persons_words(self):
        replies = [{"question": "What day?", "answer": "Monday"}, {"question": "Which cities?", "answer": ["Bath", "York"]},
                   {"question": "Publish?", "answer": "[User did not answer this question]"}]
        self.types("a", "<send_user_message_question_reply>" + json.dumps(replies) + "</send_user_message_question_reply>", app="codex")
        order, = json.loads(self.memory())["orders"]
        self.assertEqual(order["text"], "Monday\nBath, York")
        self.assertEqual(order["asked"], "What day? Which cities?")

    def test_scheduled_turn_is_not_reimported_on_the_next_hook(self):
        self.codex("automation_heartbeat_scheduled")
        self.types("a", "Recurring reminder", app="codex", turn_id="t")
        def submitted(text):
            return {"type": "item_completed", "turn_id": "t", "item": {"type": "UserMessage", "id": text,
                    "client_id": "86772a52-7613-412d-9a53-b16d060ca7f9", "content": [{"text": text}]}}
        self.codex(submitted("Recurring reminder"), submitted("My actual reply"))
        self.works("a", app="codex", turn_id="t")
        self.assertEqual([o["text"] for o in json.loads(self.memory())["orders"]], ["My actual reply"])

    def test_what_an_agent_types_in_the_users_place_is_not_theirs(self):
        me = pwd.getpwuid(os.getuid()).pw_name
        for text in ("From Codex migration, not %s. Coordination only." % me, "From Codex Shop front, coordination only, not %s: read the inbox" % me.swapcase(), 'From the Claude Code session "Shop", not typed by %s: done' % me):
            self.types("a", text)
        self.assertIn("No orders", self.run_script("list"))
        self.types("a", "From Codex take the colours, not the fonts. Thanks"), self.types("a", "From Codex, not Claude: use that one")
        self.assertEqual(len(self.ids()), 2)

    def test_a_message_typed_while_claude_works_counts_too(self):
        self.types("a", "build it")
        typed = {"type": "attachment", "timestamp": NOW, "attachment": {"type": "queued_command", "origin": {"kind": "human"}, "prompt": "no, stop"}}
        report = {"type": "attachment", "timestamp": NOW, "attachment": {"type": "queued_command", "origin": {"kind": "peer"}, "prompt": "a report"}}
        self.types("b", "look around")
        self.record("b", typed, report, '{"type": "attachment", "attachment": {"type": "queued_command", "ori')
        self.works("b"), self.works("b")
        self.assertEqual(self.run_script("list").count('user: "'), 3)
        self.assertIn('user: "no, stop"', self.types("a", "and now?"))

    def codex(self, *lines):
        """What Codex writes into the record of chat "a": the beginning of a turn, a message as (its text, the sender's number for it), or anything else."""
        with open(os.path.join(self.home, ".codex/sessions/a.jsonl"), "a") as f:
            for l in lines:
                payload = l if isinstance(l, dict) else {"type": "task_started", "turn_attribution": {"turn_id": "t", "turn_trigger": l}, "turn_id": "t"} if isinstance(l, str) else {
                    "type": "item_completed", "item": {"type": "UserMessage", "id": l[0], "client_id": l[1], "content": [{"type": "text", "text": l[0]}]}}
                f.write(json.dumps({"timestamp": NOW, "type": "event_msg", "payload": payload}, separators=(",", ":")) + "\n")

    def test_what_an_agent_sends_into_codex_is_not_the_users_order(self):
        agent = "01a2ab61-81b7-7900-91fb-a272fd06b977"
        self.codex("queue")
        self.types("a", "The Mac is free for you now", app="codex", turn_id="t")
        self.codex(("The Mac is free for you now", agent))
        self.works("a", app="codex", turn_id="t")
        self.types("a", "Publish when you are ready", app="codex", turn_id="t")   # in the middle of a turn
        self.codex(("Publish when you are ready", agent))
        self.works("a", app="codex", turn_id="t")
        self.assertIn("No orders", self.run_script("list"))

    def test_what_the_user_types_into_codex_counts_once(self):
        self.codex({"type": "item_completed", "item": {"type": "AgentMessage", "content": [{"type": "text", "text": "Shall I?"}]}}, "composer")
        self.types("a", "build it", app="codex", turn_id="t")
        self.assertIn("build it", self.types("b", "go on"))   # at once
        self.codex(("build it", "86772a52-7613-412d-9a53-b16d060ca7f9"), {"type": "a big picture", "data": "x" * 600000})
        self.works("a", app="codex", turn_id="t")
        self.types("a", "paint it red", app="codex", turn_id="t")   # in the middle of a turn
        self.codex(("paint it red", "40C504DA-6FF8-400E-B54A-178B2220C941"))
        self.works("a", app="codex", turn_id="t")
        self.assertIn("paint it red", self.types("b", "and now?"))
        self.codex("queue")
        self.types("a", "sell it", app="codex", turn_id="t")   # begun by an agent, or so it seems
        self.codex(("sell it", None))
        self.works("a", app="codex", turn_id="t")
        self.assertCountEqual(re.findall(r'user: "(.*)"', self.run_script("list")), ["build it", "go on", "paint it red", "and now?", "sell it"])

    def test_shows_what_a_short_answer_was_about(self):
        self.record("a", says("Shall I delete the old page?", at(-60)),
                    {"type": "custom-title", "customTitle": "Caf\u00e9 \"menu\""})
        self.types("a", "yes")
        told = self.types("b", "keep every page")
        self.assertIn('agent, just before: "… Shall I delete the old page?"', told)
        self.assertIn('"Café "menu""', told)

    def test_a_yes_belongs_to_the_question_it_answered(self):
        self.record("a", says("Correct the typo?", at(-240)))
        self.works("a")
        self.record("a", {"type": "attachment", "timestamp": at(-180), "attachment": {"type": "queued_command", "origin": {"kind": "human"}, "prompt": "yes"}})
        self.types("b", "Do not publish.", app="codex")
        self.record("a", says("Publish the release?", at(-60)))
        self.works("a")
        kept = self.run_script("list")
        self.assertIn('Correct the typo?"\n   user: "yes"', kept)
        self.assertNotIn("Publish the release?", kept)
        self.assertLess(kept.index('"yes"'), kept.index('"Do not publish."'))   # in the order they were typed
        self.assertIn('"yes"', self.types("b", "go on", app="codex"))   # and still news to a chat that was told before it came in

    def test_two_quick_answers_to_two_questions_are_two(self):
        self.record("a", says("Reformat?", at(-20))), self.types("a", "yes")
        self.record("a", says("Ship now?", at(-1))), self.types("a", "yes")
        self.types("a", "yes")   # the same one reported twice
        self.assertEqual(re.findall('… (.*)"', self.run_script("list")), ["Reformat?", "Ship now?"])

    def test_times_are_compared_as_times(self):
        second = at(-5)[:-5]
        self.record("a", says("Publish?", at(-30)), says("Cancel?", second + ".123Z"))
        self.works("a")
        self.record("a", {"type": "attachment", "timestamp": second + ".123456Z", "attachment": {"type": "queued_command", "origin": {"kind": "human"}, "prompt": "yes"}})
        self.works("a")
        self.assertIn("Cancel?", self.run_script("list"))

    def test_the_users_words_stay_whole(self):
        self.types("a", "<system-reminder>from the app</system-reminder>\nDo <system-reminder>not </system-reminder>publish.")
        self.assertIn('user: "Do <system-reminder>not </system-reminder>publish."', self.run_script("list"))

    def test_a_correction_comes_along(self):
        self.types("a", "leave it running"), self.types("b", "stop the service")
        self.run_script("tell", "1", "2")
        self.types("b", "wait, leave it running after all")
        note = self.works("a")
        self.assertIn("stop the service", note)
        self.assertIn("wait, leave it running after all", note)

    def test_a_newer_word_in_the_first_chat_comes_along_too(self):
        self.types("a", "deploy"), self.types("b", "stop")
        self.run_script("tell", "1", "2")
        note = self.types("a", "deploy after all")
        self.assertIn('in this chat: "deploy after all"', note)
        self.assertIn("newest word counts", note)

    def test_a_long_order_shows_that_it_was_cut_and_the_list_has_it_whole(self):
        self.types("a", "do this: " + "word " * 400 + "but never push to main")
        self.assertIn("cut here; `list` has it whole", self.types("b", "go on"))
        self.assertIn("but never push to main", self.run_script("list"))

    def test_a_message_that_starts_with_code_is_the_users(self):
        self.types("a", "<div>old</div> make this button green")
        self.assertIn("make this button green", self.run_script("list"))

    def test_a_passed_on_order_outlives_the_one_it_replaces(self):
        self.types("a", "build it"), self.types("b", "stop it")
        self.run_script("tell", "1", "2")
        def age(kept):
            kept["orders"][0]["when"] -= 25 * 3600
        self.memory(age)
        self.assertIn("stop it", self.works("a"))

    def test_the_older_order_is_found_by_its_time(self):
        self.works("a"), self.types("b", "do not publish")
        self.record("a", {"type": "attachment", "timestamp": at(-60), "attachment": {"type": "queued_command", "origin": {"kind": "human"}, "prompt": "publish"}})
        self.assertIn("do not publish", self.works("a"))
        self.assertIn('Left for "shop"', self.run_script("tell", "1", "2"))
        self.assertIn("do not publish", self.works("a"))

    def test_changing_back_is_remembered(self):
        for text in ("deploy", "cancel", "deploy"):
            self.types("a", text)
        self.assertEqual(re.findall('user: "(.*)"', self.run_script("list")), ["deploy", "cancel", "deploy"])

    def test_an_order_stays_in_its_project(self):
        self.types("a", "a secret plan", folder="other")
        self.types("b", "something else")
        self.assertNotIn("secret", self.run_script("list"))
        self.assertIn("something else", self.run_script("list"))
        self.assertIn("needs the numbers", self.run_script("tell", "1", "2"))

    def test_two_orders_for_one_chat_both_arrive(self):
        self.types("a", "build it"), self.types("b", "no blue"), self.types("c", "no green")
        self.run_script("tell", "1", "2"), self.run_script("tell", "1", "3")
        note = self.works("a")
        self.assertIn("no blue", note)
        self.assertIn("no green", note)

    def test_a_strange_chat_id_stays_out_of_the_file_system(self):
        with open(os.path.join(self.home, "mine.json"), "w") as f:
            f.write("{}")
        self.types("../../mine.json", "build it", app="codex"), self.types("b", "stop it")
        self.run_script("tell", "1", "2")
        with open(os.path.join(self.home, "mine.json")) as f:
            self.assertEqual(f.read(), "{}")
        self.assertEqual(sorted(os.listdir(os.path.join(self.home, ".last-word"))), ["lock", "memory.json"])

    def test_nothing_is_kept_or_delivered_after_a_day(self):
        self.types("a", "an old order"), self.types("b", "an old answer")
        self.run_script("tell", "1", "2")
        def age(kept):
            for o in kept["orders"]:
                o["when"] -= 25 * 3600
        self.memory(age)
        self.assertEqual(self.works("a"), "")
        self.assertNotIn("an old", self.memory())

    def test_passes_an_order_on_word_for_word_and_once(self):
        self.types("a", "set up the separate server", app="codex")
        self.types("b", "nothing separate, it's a \"workaround\"")
        old, new = self.ids()
        self.assertIn("needs the numbers of two orders", self.run_script("tell", old, old))
        self.assertIn("(Codex)", self.run_script("tell", old, new))
        self.assertEqual(self.works("a", app="codex", agent_id="helper"), "")
        note = self.works("a", app="codex")
        self.assertIn('nothing separate, it\'s a "workaround"', note)
        self.assertIn('your order from', note)
        self.assertEqual(self.works("a", app="codex"), "")

    def test_many_chats_at_once_lose_nothing(self):
        given = [json.dumps({"session_id": "c%d" % n, "transcript_path": "", "cwd": os.path.join(self.home, "shop"), "hook_event_name": "UserPromptSubmit", "prompt": "order %d" % n}) for n in range(12)]
        runs = [subprocess.Popen([sys.executable, "-I", SCRIPT, "hook"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, text=True, env={"HOME": self.home, "PATH": os.environ["PATH"]}) for _ in given]
        for run, text in zip(runs, given):
            run.stdin.write(text), run.stdin.close()
        self.assertEqual([run.wait() for run in runs], [0] * 12)
        self.assertEqual(len(self.ids()), 12)

    def test_only_the_user_can_read_the_memory(self):
        self.types("a", "a private order")
        folder = os.path.join(self.home, ".last-word")
        self.assertEqual([os.stat(p).st_mode & 0o777 for p in (folder, os.path.join(folder, "memory.json"))], [0o700, 0o600])

    def test_plugin_can_share_an_order_from_an_install_path_with_spaces(self):
        root = Path(SCRIPT).parent
        listing = json.loads((root / ".claude-plugin/marketplace.json").read_text())["plugins"][0]
        plugin = json.loads((root / "plugin/.codex-plugin/plugin.json").read_text())
        self.assertEqual(plugin["name"], listing["name"])
        self.assertTrue((root / listing["source"] / plugin["skills"] / plugin["name"] / "SKILL.md").is_file())
        hooks = json.loads((root / "plugin/hooks/hooks.json").read_text())["hooks"]
        installed = Path(self.home, "Plugin cache")
        shutil.copytree(root / listing["source"], installed)
        for event in ("UserPromptSubmit", "PostToolUse"):
            group, = hooks[event]
            command, = group["hooks"]
            payload = dict(hook_event_name=event, session_id="a", cwd=self.home + "/shop", prompt="use blue")
            subprocess.run(["sh", "-c", command["command"]], check=True, input=json.dumps(payload), text=True,
                           env={"HOME": self.home, "CLAUDE_PLUGIN_ROOT": str(installed), "PATH": os.environ["PATH"]})
        self.assertIn('user: "use blue"', self.types("b", "use green"))

    def test_on_and_off_leave_the_rest_of_the_settings(self):
        claude, codex = os.path.join(self.home, ".claude/settings.json"), os.path.join(self.home, ".codex/hooks.json")
        mine = {"model": "x", "hooks": {"Stop": [{"hooks": []}], "PostToolUse": [{"matcher": "Edit", "hooks": [
            {"type": "command", "command": "mine"}, {"type": "command", "command": "python3 /opt/lint_last_word.py hook"},
            {"type": "command", "command": "echo /opt/last_word.py hook"}, {"type": "command", "command": "hook"}]}]}}
        with open(claude, "w") as f:
            json.dump(mine, f)
        os.chmod(claude, 0o640)
        self.run_script("on"), self.run_script("on")
        with open(claude) as f:
            now = json.load(f)
        now["hooks"]["PostToolUse"][0]["hooks"].append(now["hooks"]["PostToolUse"].pop()["hooks"][0])   # moved into the user's own group
        with open(claude, "w") as f:
            json.dump(now, f)
        self.run_script("on")
        with open(claude) as f:
            now = json.load(f)
        self.assertEqual([len(now["hooks"][e]) for e in ("Stop", "PostToolUse", "UserPromptSubmit")], [1, 2, 1])
        self.assertIn("last_word.py hook", now["hooks"]["UserPromptSubmit"][0]["hooks"][0]["command"])
        self.assertIn("/hooks", self.run_script("on"))
        self.run_script("off")
        with open(claude) as f, open(codex) as g:
            self.assertEqual((json.load(f), json.load(g)), (mine, {}))
        self.assertEqual(os.stat(claude).st_mode & 0o777, 0o640)

    def test_on_and_off_at_the_same_time_leave_whole_settings(self):
        runs = [subprocess.Popen([sys.executable, "-I", SCRIPT, how], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, env={"HOME": self.home, "PATH": os.environ["PATH"]})
                for how in ("on", "off") * 6]
        self.assertEqual([run.communicate()[1] for run in runs], [b""] * 12)
        for path in (".claude/settings.json", ".codex/hooks.json"):
            with open(os.path.join(self.home, path)) as f:
                json.load(f)
        self.assertEqual(os.listdir(os.path.join(self.home, ".codex")).count("hooks.json"), len([n for n in os.listdir(os.path.join(self.home, ".codex")) if "hooks" in n]))

    def test_settings_that_cannot_be_read_are_left_alone(self):
        path = os.path.join(self.home, ".claude/settings.json")
        with open(path, "w") as f:
            f.write("{ not json")
        self.assertIn("last-word: %s" % path, self.run_script("on"))
        with open(path) as f:
            self.assertEqual(f.read(), "{ not json")


if __name__ == "__main__":
    unittest.main()
