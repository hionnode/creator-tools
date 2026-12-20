# Creator tools

Skills and tools for people who write, film and edit their own videos and posts. They run on your computer, and most of
them work with [Claude Code](https://claude.com/claude-code).

They help you do the work. They don't come up with your ideas or post for you. The calendar is only for reels you make
yourself, so it leaves out AI avatars and mass-made clips. The explainer engine can use a computer voice if you don't
record your own.

## Start here

    git clone https://github.com/hionnode/creator-tools
    cd creator-tools
    python3 check.py
    claude

`check.py` only looks at what you have installed. Then say **"set me up"**. Claude asks a few questions, saves your plan
and gives you one thing to do today.

Not sure which step comes next? Say **"help me make a reel"**.

## What's here

| When you're | Use | It does |
|---|---|---|
| Planning | [`content-calendar`](content-calendar/) | Fits your reels into the hours you have. Ten ways to make one, seven without your face |
| Writing and speaking | [`voice-training`](voice-training/) | Ten minutes: speak, write six lines, speak again from keywords, fix one thing |
| Filming | [`shoot-coach`](shoot-coach/) | Learns your places, gives you five angles, then says one thing to keep and one to change |
| Editing | [`video-tools/reel-editor`](video-tools/reel-editor/) | Claude picks takes and cutaways from clips you filmed, you approve the cut, and it makes the reel |
| Making slides | [`carousel-maker`](carousel-maker/) | Turns your text into carousels for LinkedIn and Instagram |
| Cutting a long video | [`video-tools/reel-cutter`](video-tools/reel-cutter/) | Finds moments in a long video. You approve each one, and it cuts them upright with captions |
| Explaining with motion | [`video-tools/explainer-engine`](video-tools/explainer-engine/) | Builds narrated motion-graphics videos from a script |

Each folder works alone and has its own README. The last two, and the reel editor, are bigger and need more setup. You don't need them for your
first reel.

You can just say what you want: "plan my reels", "teach me to film at my desk", "help me practise speaking", "cut my
takes into a reel", "make a carousel".

## Using the skills

Open Claude Code at the top of this repo for setup, planning and filming. For one of the bigger tools, open Claude Code
inside its folder so it picks up that tool's own instructions.

## Your data

What you save goes in a `data/` folder, or in working files, inside each tool. Git ignores them. There is no account and no tracking.

Some things do leave your computer. Anything Claude reads goes to Anthropic. Some tools can use paid services with your own
key, download packages, or load fonts. Each README lists what its tool sends.

Keys go in a `.env` file that git ignores. Don't paste them into a chat.

## What to expect

These are one person's working tools, shared as they are. They've mostly been used on a Mac. Each README says what hasn't
been tested.

## Licence

[MIT](LICENSE). Fonts and a few bundled libraries have their own licences, listed in their folders.
