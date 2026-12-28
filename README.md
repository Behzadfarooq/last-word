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

**Every session** shows all your chats, in Claude Code and Codex together: what each one is doing right now, which one waits for you, and what is not finished in it. Unfold one to see everything you asked there.

**What's left to do** works like a mail inbox: what needs you is on top, what is done is folded away, and a click shows the details beside the list.

| | |
|---|---|
| Needs your answer | the question an agent is waiting with |
| Not finished | what you asked, in a few plain words, what is still missing, and whether an agent is on it now |
| You changed your mind | you said something else in another chat; one click tells the agent that does not know |
| Being worked on now | an agent has it |
| Nothing left to do | done, answered, or replaced by something you said later |

Each one can be opened in its chat, marked as done, or hidden for 12 hours; both can be undone. Arrow keys move, `E` marks as done, `/` searches. Every line says whether it is in Claude Code or Codex, and you can look at one app or one chat only.

**It keeps itself up to date.** What waits, what is being worked on and which chats you archived come straight from the records both apps keep, within seconds. Whether something is done takes a reader: while you look at the page, your own Claude Code reads each new answer, without any tools and without leaving a chat behind. It turns "yes, delete them" into "Delete the 283 leftover test folders" and says what is still missing. A chat you archive or delete waits for nothing any more.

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
- Messages that agents push into a Codex chat with `codex queue` are told apart from yours by the number Codex gives them. What you type while Codex works is therefore taken in one step later. Anything another program really types into a chat still counts as yours, unless it opens with `From the Claude Code session "…", not from <you>:` or `From Codex …, not <your name>`.

- On the page, "done" means that an agent said so, not that anyone tried it. It reads shortened answers and can be wrong; "Mark as done" overrules it.
- The page cannot see that a Codex chat waits for a permission, and an agent that writes nothing for 15 minutes counts as stopped unless Claude Code says it is busy.

## What leaves your machine

- **The page is served only to your own computer,** under an address with a random key, and stops ten minutes after you last looked. While you look at it, it sends your orders and the agents' answers, Codex ones too, to Anthropic through your Claude Code.
- **The hook sends nothing.** Your messages of the last day are kept in `~/.last-word`, readable only by you.
- **What the agent is shown goes to its model provider,** like everything in a chat. So words you typed in a Codex chat can reach Anthropic through a Claude chat of the same project, and the other way round. Leave it off if you keep the two apart on purpose.
