# Creator tools

**Make your first reel, in your own words.** Claude asks the questions and helps you plan, practise, film and edit. You write
it, you say it, you post it.

**You need** a Mac, a phone, and [Claude Code](https://claude.com/claude-code). Claude Code needs a paid Claude plan or an API
account. These tools are free.

## Start

1. Install Claude Code and sign in. New to the terminal? [This guide](https://code.claude.com/docs/en/terminal-guide) starts from
   zero.
2. Open Terminal and paste this:

       git clone https://github.com/hionnode/creator-tools
       cd creator-tools
       claude

   If your Mac offers to install developer tools, say yes, wait for it to finish, and paste it again.
3. Type **set me up**.

In about ten minutes you'll have one idea, four lines in your words, a day to post it, and one small thing to do.

**To come back,** open Terminal, type `cd creator-tools`, then `claude`, and say **what's next**.

Your files stay on your computer. What you tell Claude, and the still frames it looks at from your clips, go to Anthropic.

Already filmed something? Say **"cut my takes into a reel"**.

## One reel, start to finish

| Step | What happens | Tool |
|---|---|---|
| Plan | One idea at a time, on a day you can keep. Seven of the ten ways to make a reel don't show your face | [`content-calendar`](content-calendar/) |
| Write | Four lines, yours. Claude asks and points at gaps. It doesn't write them unless you ask | same |
| Say it | Ten minutes: speak, write, speak again, fix one thing | [`voice-training`](voice-training/) |
| Film | Five angles in a place you already use. One thing to keep, one to change | [`shoot-coach`](shoot-coach/) |
| Edit | On your phone. Or here: Claude proposes the cut and you approve it | [`reel-editor`](video-tools/reel-editor/) |
| Post | You do this one. Nothing here posts for you | |

![The calendar page: a month of days with two example reels on it](content-calendar/calendar.png)

*The calendar, with made-up reels.*

You only need Claude Code and Python to start. When a step needs something installed, Claude tells you then.
`python3 check.py` shows what's ready on your computer.

## All the tools

For other jobs, once you need them. These take more setup.

- [`carousel-maker`](carousel-maker/) lays out your text as slides for LinkedIn and Instagram.
- [`video-tools/reel-cutter`](video-tools/reel-cutter/) pulls clips out of a long video you already have. You approve each one.
- [`video-tools/explainer-engine`](video-tools/explainer-engine/) builds narrated motion graphics from your script. It can use
  a computer voice if you don't record your own.

Each folder has its own README. You can always open Claude Code here at the top and say what you want in plain words.

## What this won't do

It doesn't come up with your ideas, invent facts, or promise views. The calendar is for reels people make themselves, so it
leaves out AI avatars and mass-made clips.

These are one person's working tools, shared as they are. They've mostly been used on a Mac, and each README says what hasn't been
tested.

## Your data

What you save goes in a `data/` folder, or in working files, inside each tool. Git ignores them. The tools themselves have no
account and no tracking. Some can use paid services with your own key, download packages, or load fonts, and each README lists
what its tool sends. Keys go in a `.env` file that git ignores. Don't paste them into a chat.

## Licence

[MIT](LICENSE). Fonts and a few bundled libraries have their own licences, listed in their folders.
