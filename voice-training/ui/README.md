# ui/

The studio page: plain HTML, CSS and ES modules with no build step, served as static files by `src/coach/server.py`
at http://127.0.0.1:8777/. It talks to the server only through the JSON API under `/api/` (routes are listed in
`src/coach/server.py`).

| file | what it holds |
|---|---|
| `index.html` | the shell: left rail (nav and the `#status` panel) and `<main id="main">`; loads `app.js` |
| `app.js` | registers the hash routes, polls `/api/status` every 4 s for the rail, renders the overview page |
| `today.js` | the front page: the daily session, one step at a time; the server decides the step |
| `lib.js` | shared helpers: `h` (DOM builder), `api`, `toast`, the router, formatting, `Recorder` with live voice meters, `levelBars` |
| `profile.js` | `toolPage`: start or resume an assessment, waiting view, profile, 14-day roadmap with drill ticks (writing only), history |
| `writing.js` | `writingTest` (W1–W6 runner, paste blocked) and `writingPractice` (highlighting editor, Claude review, "your words" meter) |
| `speaking.js` | `speakingTest` (S1–S7 recorder), `speakingPractice` (teleprompter with live meters), `takePage`, `diagram` |
| `styles.css` | all styles |

How it connects: `app.js` imports the page modules, which all import `lib.js`. Nothing here judges or rewrites; the
page shows what the server measured and what Claude Code saved.
