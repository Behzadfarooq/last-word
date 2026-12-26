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

Say "open my page" to any agent. You get one page with everything you asked your agents in the last day, three days or week, in Claude Code and Codex together:

| | |
|---|---|
| Waiting for you | the question an agent is stuck on, and a button that opens its chat |
| Not finished | nobody said it is done, and what is missing |
| Overtaken | you said something else later; one click tells the agent that only knows the old order |
| Working on it | an agent has it now |
| Done | its agent says so |

Waiting, working and answered come straight from the records both apps keep. Whether an answer means *done* takes a reader: press **Check** and your own Claude Code reads the answers you have not checked yet, without any tools and without leaving a chat behind. For one very full day (300 orders in 16 chats) that took about a minute and roughly 150,000 tokens; later checks read only what is new, with the rest of that project's orders in short.

It works on what the apps already recorded, so you see your past days at once, with or without the hook.

## Install

```bash
git clone https://github.com/Behzadfarooq/last-word ~/.claude/skills/last-word
mkdir -p ~/.agents/skills && ln -s ~/.claude/skills/last-word ~/.agents/skills/   # also use it from Codex
python3 -I ~/.claude/skills/last-word/last_word.py on
```

`on` adds one hook to `~/.claude/settings.json` and `~/.codex/hooks.json` and leaves everything else in them alone; `off` takes it out. Codex asks you to review a new hook before it runs it: type `/hooks` there. It needs Python 3.9 or newer on macOS or Linux, and nothing else.

## Use

Just work. To look back over a project's day, type `/last-word` (Claude Code) or `$last-word` (Codex). [SKILL.md](SKILL.md) is what the agent follows. By hand:

```bash
python3 -I last_word.py list                # your orders of the last day, in the chats of the project you are in
python3 -I last_word.py tell <a> <b>        # give the chat of the older of two orders the newer one
python3 -I page.py                          # the address of your page
```

Tests: `python3 -m unittest` in this folder.

## Known limits

- It is new. Tried so far on macOS: in real Codex runs, where it raised an opposite order by itself and stopped a working agent, and switched on in live Claude Code chats, where no clash has come up yet.
- It sees one project at a time: the worktrees of one repository count as one, two repositories do not.
- A chat hears about the others when you write in it. If you write only in the other chat, that one tells you.
- A passed-on order reaches a chat between two steps, or with your next message there if it is idle. It cannot interrupt a step: an agent that does everything in one long command hears it when that is done.
- The agent judges, so it can miss a clash or ask about something that is none. It never stops a chat without your yes.
- Messages that agents push into a Codex chat with `codex queue` are told apart from yours by the number Codex gives them. What you type while Codex works is therefore taken in one step later. Anything another program really types into a chat still counts as yours, unless it opens with `From the Claude Code session "…", not from <you>:`.

- On the page, "done" means that an agent said so, not that anyone tried it. The check reads shortened answers and can be wrong; "It's done" on a row overrules it.
- The page cannot see that a Codex chat waits for a permission, and an agent that writes nothing for 15 minutes counts as stopped unless Claude Code says it is busy.

## What leaves your machine

- **The page is served only to your own computer,** under an address with a random key, and stops ten minutes after you last looked. "Check" sends your orders and the agents' answers, Codex ones too, to Anthropic through your Claude Code.
- **The hook sends nothing.** Your messages of the last day are kept in `~/.last-word`, readable only by you.
- **What the agent is shown goes to its model provider,** like everything in a chat. So words you typed in a Codex chat can reach Anthropic through a Claude chat of the same project, and the other way round. Leave it off if you keep the two apart on purpose.
