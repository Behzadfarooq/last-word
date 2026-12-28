# last-word

A skill for Claude Code and Codex, for people who work in several chats at once. You tell one agent to set up a separate server. Two minutes later, in another chat, you say "no, nothing separate". The first agent never hears it and keeps building.

last-word makes your newest word count everywhere. The agent you are talking to says something like:

> At 3:35 you told the Codex chat "Drive setup" to set up the separate server and app. Shall I tell it that you dropped them?

Say yes, and that chat gets your words at its next step, even while it is working.

## How it works

```
you type in a chat ──> a hook remembers it for a day, on your computer
                         │
                         └─> with each message, the agent hears what you told the other chats
                             of the same project since, and what those agents had just asked you
                                 │
                                 └─> it judges: a clash, or two parts of one job?
                                         │
                       only for a clash: it asks you ── yes ──> the other chat gets your newest order, word for word
```

The script compares no words and calls no model. "No, nothing separate" has almost no word in common with the order it cancels; only the agent you say it to knows what it is about. So the script puts the orders in front of that agent, once, and the agent judges.

A replay of one real day (418 messages in 17 chats) gave 93 notes of about 650 tokens. I gave ten of those moments to Claude and to Codex. Both found the one known mix-up. Codex was silent on the other nine, Claude on eight of them.

## The page

Type `/last-word` (Claude Code) or `$last-word` (Codex). One page opens with everything you asked your agents in the last day, three days or week, in both apps together. It has two views.

**Chats** opens first. Choose **All chats**, **Claude Code** or **Codex** to see the chats for that app and how many there are. Use **By chat** to pick a single conversation. **Needs you** puts questions and changed instructions at the top. Select a row to see your request, the reply and the other requests in the chat.

**What I asked** groups individual requests by status. Select a heading to show or hide the requests in that group.

| | |
|---|---|
| Waiting for you | Use **Reply in chat** to answer in the original app when a chat link is available. |
| Changed instructions | Compare both messages. Only **Send new instruction** passes your newer message to the earlier chat. |
| Unfinished | See what is missing and whether another agent is working on it. |
| In progress | An agent is working on your request. |
| Checking | Last Word is checking the agent's answer. |
| Hidden for now | You hid the request for 12 hours. |
| Finished | The agent answered, the work was marked done, or a newer instruction replaced it. |

You can dismiss a question, mark a request done, or hide it for 12 hours. **Undo** reverses those actions. Arrow keys move, `E` dismisses or marks done, `Esc` closes details, and `/` searches.

**No refresh needed.** While the page is visible, the local server checks file times and sizes every quarter second. It streams changes to your browser. You can see a new question or a chat start working as soon as the app records it and Last Word picks it up. The stream pauses when you hide the page.

**Deciding what’s finished takes longer.** Your own Claude Code reads new replies separately, without tools or a saved chat. It can turn "yes, delete them" into "Delete the 283 leftover test folders" and explain what's missing. New chat activity keeps appearing during that check.

**What it uses of your plan:** the first time it reads the whole day, for a very full one (300 messages in 16 chats) one to two minutes and roughly 150,000 tokens. After that only what is new, about 1,000 to 2,500 tokens when an agent finishes a turn, at most every 20 seconds per project. It reads nothing while the page is not on your screen, or an hour after you last touched it.

It works on what the apps already recorded, so you see your past days at once, with or without the hook.

## Install

```bash
git clone https://github.com/Behzadfarooq/last-word ~/.claude/skills/last-word
mkdir -p ~/.agents/skills && ln -s ~/.claude/skills/last-word ~/.agents/skills/   # also use it from Codex
python3 -I ~/.claude/skills/last-word/last_word.py on
```

`on` adds one hook to `~/.claude/settings.json` and `~/.codex/hooks.json` and leaves everything else in them alone; `off` takes it out. Codex asks you to review a new hook before it runs it: type `/hooks` there. It needs Python 3.9 or newer on macOS or Linux, and nothing else.

## Use

Just work. To see your page, type `/last-word` (Claude Code) or `$last-word` (Codex). To look for opposite orders in a project, ask "did I tell two chats different things?". [SKILL.md](SKILL.md) is what the agent follows. By hand:

```bash
python3 -I last_word.py list                # your orders of the last day, in the chats of the project you are in
python3 -I last_word.py tell <a> <b>        # give the chat of the older of two orders the newer one
open "$(python3 -I page.py)"                # open your page without an agent (xdg-open on Linux)
```

Tests: `python3 -m unittest` in this folder.

## Known limits

- It is new. Tried so far on macOS: in real Codex runs, where it raised an opposite order by itself and stopped a working agent, and switched on in live Claude Code chats, where no clash has come up yet.
- It sees one project at a time: the worktrees of one repository count as one, two repositories do not.
- A chat hears about the others when you write in it. If you write only in the other chat, that one tells you.
- A passed-on order reaches a chat between two steps, or with your next message there if it is idle. It cannot interrupt a step: an agent that does everything in one long command hears it when that is done.
- The agent judges, so it can miss a clash or ask about something that is none. It never stops a chat without your yes.
- Last Word checks who started a turn and who sent the message. It excludes scheduled Codex prompts, suggested-reply requests and Claude’s automatic continuation notices. On a question card, your answer is the instruction and the question stays alongside it for context. A message you type while an agent works can arrive one step later.
- When a record lacks sender information, Last Word recognizes the apps’ standard notices by their wording. If another program types into the composer as you, the app can report it as your message.

- On the page, "done" means that an agent said so, not that anyone tried it. It reads shortened answers and can be wrong; "Mark as done" overrules it.
- The page cannot see that a Codex chat waits for a permission, and an agent that writes nothing for 15 minutes counts as stopped unless Claude Code says it is busy.

## What leaves your machine

- **The page is served only to your own computer,** under an address with a random key, and stops ten minutes after you last looked. While you look at it, it sends your orders and the agents' answers, Codex ones too, to Anthropic through your Claude Code.
- **The hook sends nothing.** Your messages of the last day are kept in `~/.last-word`, readable only by you.
- **What the agent is shown goes to its model provider,** like everything in a chat. So words you typed in a Codex chat can reach Anthropic through a Claude chat of the same project, and the other way round. Leave it off if you keep the two apart on purpose.
