"""last-word: notice when a new order goes against one the user gave in another chat, and pass the newest one on.

python3 -I last_word.py on | off            add the hook to Claude Code and Codex, or take it out
python3 -I last_word.py list                the user's orders of the last day in this project's chats, oldest first
python3 -I last_word.py tell <a> <b>        give the chat of the older of two orders the newer one, word for word
python3 -I last_word.py hook                what both apps run on each message and after each tool call

The hook remembers what the user types (in ~/.last-word, for a day). With each message it tells the agent, once, what
the user told the other chats of the same project since. Whether two orders clash is for the agent to judge, because
only it knows what "yes, do that" was about here. It never stops or tells anyone by itself, uses no network and no model.
"""
import argparse, contextlib, datetime, fcntl, glob, json, os, pwd, re, shlex, sqlite3, subprocess, sys, tempfile, time

HOME = os.path.expanduser("~/.last-word")
CLAUDE = os.path.expanduser("~/.claude/settings.json")
CODEX_HOME = os.environ.get("CODEX_HOME") or os.path.expanduser("~/.codex")
KEEP = 24 * 3600    # seconds an order is remembered
RECENT = 4 * 3600   # orders older than this are not shown to a chat that has not seen them
SHOWN = 8           # orders shown with one message, at most; the newest ones
ME = "|".join(map(re.escape, {pwd.getpwuid(os.getuid()).pw_name, *re.findall(r"\w+", pwd.getpwuid(os.getuid()).pw_gecos)}))   # the user's names on this computer
# What the apps themselves send as a message: reports of helpers, of other sessions, of finished jobs, a summary. And what
# an agent sends into a chat, which looks typed: it opens with 'From the Claude Code session "…", not from <user>:' or
# 'From Codex …, not <user>.'
MACHINE = re.compile(r"\s*(?:<(?:task-notification|agent-message|cross-session-message|teammate-message|scheduled-task|side-sessions-event|ci-monitor-event|local-command|command-|bash-)|\[SYSTEM|Another Claude session sent|From (?:the|a|an) (?:Claude|Codex)[^\n:]{0,120}, not (?:from|typed by) [^\n:]{1,40}:|From (?:Claude|Codex)\b[^\n]{0,120}?, not (?:from |typed by )?(?i:%s)\b|This session is being continued|Base directory for this skill)" % ME)
# What an app puts around the user's words. Inside them it would be theirs.
REMINDER = re.compile(r"\A(?:\s*<system-reminder[^>]*>.*?</system-reminder[^>]*>)+|(?:<system-reminder[^>]*>(?:(?!<system-reminder).)*?</system-reminder[^>]*>\s*)+\Z", re.S)


# Direct prompt hooks and old transcripts sometimes omit the sender.
AUTOMATIC = re.compile(r"(?:This is an app-generated request for a suggested next user message\. The user did not write this message\."
                       r"|The context window filled up while you were working, so the conversation was compacted\. Please continue from where you left off\.\Z)")


def human(r):
    return (not (r.get("isSidechain") or r.get("isMeta") or r.get("isCompactSummary"))
            and r.get("turnOrigin") in (None, "human") and r.get("promptSource") != "system"
            and (r.get("origin") or {}).get("kind", "human") == "human")


def answers(pairs):
    """Keep question text as context, never as part of what the person said."""
    questions, replies = [], []
    for question, value in pairs:
        reply = ", ".join(value) if isinstance(value, list) else str(value)
        if reply and not reply.startswith("[User did not answer"):
            questions.append(question)
            replies.append(reply)
    return "\n".join(replies), " ".join(questions)


def words(text):
    text = REMINDER.sub("", text).strip()
    card = re.fullmatch(r"<send_user_message_question_reply>(.*)</send_user_message_question_reply>", text, re.S)
    if card:
        with contextlib.suppress(ValueError, KeyError, TypeError):
            return answers((a["question"], a["answer"]) for a in json.loads(card[1]))
        return "", ""
    return ("" if MACHINE.match(text) or AUTOMATIC.match(text) else text), ""


@contextlib.contextmanager
def locked():
    os.makedirs(HOME, mode=0o700, exist_ok=True)
    with open(os.path.join(HOME, "lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def save(path, content, mode=0o600):
    """Writes the whole file or nothing, through a link if the path is one."""
    path = os.path.realpath(path)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=os.path.dirname(path), delete=False) as f:
        json.dump(content, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.chmod(f.name, mode)
    os.replace(f.name, path)


@contextlib.contextmanager
def memory():
    """The remembered orders, those waiting to be passed on, and what each chat has read and heard. Saved on leaving."""
    path = os.path.join(HOME, "memory.json")
    with locked():
        kept = {"count": 0, "orders": [], "notes": [], "read": {}, "told": {}}
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                kept = json.load(f)
        before = json.dumps(kept)
        for order in kept["orders"]:   # older versions stored complete question cards
            if order["text"].startswith("<send_user_message_question_reply>"):
                order["text"], order["asked"] = words(order["text"])
        kept["orders"] = [o for o in kept["orders"] if o["when"] > time.time() - KEEP and o["text"] and not AUTOMATIC.match(o["text"])]
        yield kept
        if json.dumps(kept) != before:
            save(path, kept)


def project_of(folder):
    """The same for every worktree and link of one repository; a folder outside git is a project of its own."""
    folder = os.environ.get("CLAUDE_PROJECT_DIR") or folder
    git = subprocess.run(["git", "-C", folder, "rev-parse", "--path-format=absolute", "--git-common-dir"], capture_output=True, text=True)
    return os.path.realpath(git.stdout.strip() or folder)


def moment(iso):
    return datetime.datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()


def codex_human(event, automatic):
    """The first message of an automated turn can have an ordinary client id. Later replies can be human."""
    turn = event.get("turn_id")
    if event.get("type") == "task_started":
        source = (event.get("turn_attribution") or {}).get("turn_trigger")
        if source in ("composer", "remote_ios", "edit_user_message", "send_user_message_async_question"):
            return True
        if source and turn:
            automatic.clear()
            automatic.add(turn)
        return False
    if turn in automatic:
        automatic.remove(turn)
        return False
    return (event["item"].get("client_id") or "")[14:15] != "7"   # codex queue


def typed_meanwhile(path, start, automatic):
    """(text, time) of what the user typed since, as the chat's record has it, and where that ends now."""
    typed = []
    with open(path, "rb") as f:
        f.seek(start)
        for line in f:
            if not line.endswith(b"\n"):   # still being written
                break
            start += len(line)
            if b'"queued_command"' in line:
                with contextlib.suppress(ValueError):   # a line the app never finished
                    r = json.loads(line)
                    sent = r.get("attachment") or {}
                    if r.get("type") == "attachment" and sent.get("type") == "queued_command" and human(r) and (sent.get("origin") or {}).get("kind") == "human":
                        text = sent["prompt"]
                        typed.append((text if isinstance(text, str) else "\n".join(b.get("text", "") for b in text), moment(r["timestamp"])))
            elif b'"task_started"' in line or b'"UserMessage"' in line and b'"item_completed"' in line:
                with contextlib.suppress(ValueError, KeyError):
                    r = json.loads(line)
                    if r.get("type") != "event_msg":
                        continue
                    event = r["payload"]
                    if event["type"] == "task_started":
                        codex_human(event, automatic)
                    elif event["type"] == "item_completed" and event["item"]["type"] == "UserMessage" and codex_human(event, automatic):
                        typed.append(("\n".join(b.get("text") or "" for b in event["item"]["content"]), moment(r["timestamp"])))
    return typed, start


def surely_typed(tail, turn, automatic):
    """Whether the message a Codex hook was called with is the user's. Agents send messages too, and only the record, once
    the message is in it, tells them apart; but the first message of a turn that the user began is theirs."""
    for line in reversed(tail):
        if '"task_started"' in line and turn in line:
            with contextlib.suppress(ValueError, KeyError):
                event = json.loads(line)["payload"]
                if event.get("type") == "task_started" and event.get("turn_id") == turn:
                    return codex_human(event, automatic)
        if '"UserMessage"' in line and '"item_completed"' in line:
            break
    return not tail and not turn


def tail_of(path):
    """The last lines of a chat's record; the first one can be half a line."""
    with contextlib.suppress(OSError), open(path, "rb") as f:
        f.seek(max(0, os.path.getsize(path) - 500000))
        return f.read().decode("utf-8", "replace").split("\n")
    return []


def name_of(event, tail):
    """The chat's name as the user sees it, or its folder's."""
    name = event.get("session_title")
    for line in reversed(tail) if not name else []:
        found = re.search(r'"(?:customTitle|aiTitle)":\s*("(?:[^"\\]|\\.)+")', line)
        if found:
            name = json.loads(found[1])
            break
    for path in sorted(glob.glob(CODEX_HOME + "/state_*.sqlite"))[-1:] if not name else []:
        with contextlib.suppress(sqlite3.Error), contextlib.closing(sqlite3.connect("file:%s?mode=ro" % path, uri=True)) as db:
            name = (db.execute("SELECT coalesce(name, title) FROM threads WHERE id = ?", (event["session_id"],)).fetchone() or [""])[0]
    return " ".join((name or os.path.basename(event["cwd"])).split())[:60]


def said_before(tail, when):
    """The end of what the agent had said last at that time, which a short "yes, do it" answers."""
    for line in reversed(tail):
        if '"assistant"' not in line and '"AgentMessage"' not in line:
            continue
        with contextlib.suppress(ValueError, KeyError, TypeError):
            r = json.loads(line)
            content = r["message"]["content"] if r["type"] == "assistant" else r["payload"]["item"]["content"]
            text = " ".join(" ".join(b["text"] for b in content if b.get("text")).split())
            if text and moment(r["timestamp"]) <= when and not r.get("isSidechain"):
                return text[-250:]
    return ""


def clock(when):
    return datetime.datetime.fromtimestamp(when).strftime("%H:%M")


def line(o, longest=900):   # eight of them must fit into the 10,000 characters Claude Code lets a hook say
    text, asked = " ".join(o["text"].split()), o["asked"]
    return '%d · %s · "%s" · %s\n%s   user: "%s"' % (
        o["id"], clock(o["when"]), o["name"], o["app"], '   agent, just before: "… %s"\n' % asked if asked else "", text if len(text) <= longest else text[:longest] + " … [cut here; `list` has it whole]")


def hook(event):
    """What to show the agent now: orders passed on to this chat, and what the user told the project's other chats."""
    if event.get("agent_id"):   # a helper; its chat hears it instead
        return ""
    chat, record = event["session_id"], event.get("transcript_path") or ""
    app = "Claude Code" if "/.claude/" in record else "Codex"
    tail = tail_of(record)
    typed = []
    with memory() as kept:
        says = []
        pending = kept.setdefault("automatic", {})
        automatic = set(pending.pop(chat, []))
        if event["hook_event_name"] == "UserPromptSubmit" and human(event):
            if app == "Claude Code" or surely_typed(tail, event.get("turn_id", ""), automatic):
                typed.append((event["prompt"], time.time()))
        if os.path.exists(record):
            meanwhile, kept["read"][chat] = typed_meanwhile(record, kept["read"].get(chat, os.path.getsize(record)), automatic)
            typed = meanwhile + typed
        if automatic:
            pending[chat] = list(automatic)
        for text, when in typed:
            text, question = words(text)
            if not text:
                continue
            project = project_of(event["cwd"])
            asked = question or said_before(tail, when)
            last = next((o for o in reversed(kept["orders"]) if o["chat"] == chat), None)
            if last and last["text"] == text and asked in (last["asked"], "") and when - last["when"] < 60:   # reported twice, or now in the record too
                continue
            news = [o for o in kept["orders"] if o["project"] == project and o["chat"] != chat
                    and o["id"] > kept["told"].get(chat, 0) and o["when"] > time.time() - RECENT][-SHOWN:]
            kept["count"] += 1
            kept["told"][chat] = kept["count"]
            kept["orders"].append({"id": kept["count"], "when": when, "app": app, "chat": chat, "project": project, "name": name_of(event, tail),
                                   "asked": asked, "text": text})
            kept["orders"].sort(key=lambda o: o["when"])
            if news:
                says.append(ASK % ("\n".join(map(line, news)), kept["count"], shlex.quote(os.path.abspath(__file__)), kept["count"]))
        says += [note(kept["orders"], *n) for n in kept["notes"] if n[0] == chat]
        kept["notes"] = [n for n in kept["notes"] if n[0] != chat]
    return "\n\n".join(filter(None, says))


def note(orders, chat, old, new):
    """The passed-on order as its chat gets it, with all the user said in the two chats since, or nothing once it is forgotten."""
    found = {o["id"]: o for o in orders}
    if new not in found:
        return ""
    new = found[new]
    since = ['After that, at %s, the user said in %s chat: "%s"\n' % (clock(o["when"]), "this" if o["chat"] == chat else "that", o["text"])
             for o in orders if o["chat"] in (chat, new["chat"]) and o["when"] > new["when"]]
    replaced = 'It is newer than your order from %s: "%s". ' % (clock(found[old]["when"]), " ".join(found[old]["text"].split())[:300]) if old in found else ""
    return NOTE % (new["name"], clock(new["when"]), new["asked"], new["text"], "".join(since), replaced)


ASK = """[last-word] For you, not from the user's message: what the user told other chats of this same project lately.
%s
The user's message to you now is order %d. Compare it, and the work you were given here, with those orders. The newest word counts, wherever it was said.
- If their message here cancels or contradicts one of those orders, or gives the same work to two chats, say so before anything else, in one plain line with that chat's name and time, and ask whether to pass the newest order on. On their yes run: python3 -I %s tell <that number> %d
- If one of those orders is newer than your own work and goes against it, say so and ask before you go on with that part.
- Otherwise do not mention this note. Two chats doing different parts of one project is normal, not a clash."""
NOTE = """[last-word] The user said this in another chat ("%s", %s) and asked to pass it on to you. That chat's agent had just said: "… %s". The user answered, word for word:
"%s"
%s%sWhere the orders differ, the user's newest word counts: change or stop that part now, tell the user in one line what you did, and carry on with the rest."""


def tell(a, b):
    with memory() as kept:
        two = [o for o in kept["orders"] if o["id"] in (a, b)]   # oldest first, whichever way round they were given
        if len(two) != 2 or two[0]["project"] != two[1]["project"]:
            sys.exit("last-word: needs the numbers of two orders in the same project; `list` shows them.")
        old, new = two
        kept["notes"].append([old["chat"], old["id"], new["id"]])
    print('Left for "%s" (%s). It gets it at its next step: within seconds if it is working, with your next message there if not.' % (old["name"], old["app"]))


def ours(hook):
    with contextlib.suppress(ValueError):   # a command with an open quote is not
        words = shlex.split(hook.get("command") or "")
        return len(words) == 4 and [*words[:2], os.path.basename(words[2]), words[3]] == ["python3", "-I", "last_word.py", "hook"]
    return False


def switch(on):
    """Puts the hook into both apps' settings or takes it out, leaving everything else in them as it was."""
    mine, found = {"type": "command", "command": "python3 -I %s hook" % shlex.quote(os.path.abspath(__file__)), "timeout": 10}, {}
    with locked():
        for path in (CLAUDE, os.path.join(CODEX_HOME, "hooks.json")):
            if os.path.exists(path):
                with open(path, encoding="utf-8") as f:
                    try:
                        found[path] = json.load(f)
                    except ValueError as e:
                        sys.exit("last-word: %s is not valid JSON (%s). Nothing was changed." % (path, e))
            elif on and os.path.isdir(os.path.dirname(path)):   # else that app is not on this computer
                found[path] = {}
        for path, settings in found.items():
            hooks = settings.setdefault("hooks", {})
            for event in ("UserPromptSubmit", "PostToolUse"):
                groups = []
                for group in hooks.pop(event, []):
                    others = [h for h in group.get("hooks", []) if not ours(h)]
                    if others or not group.get("hooks"):
                        groups.append(dict(group, hooks=others))
                if on:
                    groups.append({"hooks": [mine]})
                if groups:
                    hooks[event] = groups
            if not hooks:
                del settings["hooks"]
        for path, settings in found.items():   # only once both are ready
            save(path, settings, os.stat(path).st_mode & 0o777 if os.path.exists(path) else 0o600)
            print("%s: %s" % ("on" if on else "off", path))
    if on:
        print("Codex asks you to review a new hook before it runs it: type /hooks there, or open Settings > Hooks.")


def main():
    parser = argparse.ArgumentParser(prog="last_word.py")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("on", "off", "list", "hook"):
        commands.add_parser(name)
    passing = commands.add_parser("tell")
    passing.add_argument("a", type=int)
    passing.add_argument("b", type=int)
    given = parser.parse_args()
    if given.command == "hook":
        event = json.load(sys.stdin)
        says = hook(event)
        if says:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": event["hook_event_name"], "additionalContext": says}}))
    elif given.command == "tell":
        tell(given.a, given.b)
    elif given.command == "list":
        project = project_of(os.getcwd())
        with memory() as kept:
            print("\n".join(line(o, sys.maxsize) for o in kept["orders"] if o["project"] == project) or "No orders remembered yet in this project.")
    else:
        switch(given.command == "on")


if __name__ == "__main__":
    main()
