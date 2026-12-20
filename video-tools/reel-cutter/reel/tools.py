"""The tool manifest and the MCP server — one command tree, any harness.

`reel.py tools` walks `cli.build_parser()` and prints every command as a tool: name, argv prefix,
JSON-Schema arguments, what it prints, and its *class*:

    read      looks, never changes anything                       (videos search, analyse pack …)
    handoff   the agent's side of the job loop: claim, save, done  (jobs next, analyse save, plan …)
    write     changes data or spends time/network                 (fetch, ingest, render)
    never     process control or blocking; not for a tool call     (serve, ui, jobs wait, mcp, stop)

`reel.py mcp` serves the same list over stdio (JSON-RPC 2.0, newline-delimited — the MCP stdio
transport). By default it exposes read + handoff; `--allow-writes` adds write. `never` is never exposed.
A tool call runs `python3 reel.py …` as a child, so the MCP path and the shell path are the same code.
No command writes `approved.json`; approval stays a human click on the page.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from . import __version__
from .workspace import REPO_ROOT

CLASSES = ("read", "handoff", "write", "never")

CLASS: dict[str, str] = {
    "doctor": "read", "channel facts": "read", "channel show": "read",
    "videos list": "read", "videos show": "read", "videos search": "read",
    "analyse list": "read", "analyse pack": "read", "analyse show": "read", "analyse rollup": "read",
    "db path": "read", "db schema": "read", "db query": "read", "status": "read", "probe": "read",
    "jobs list": "read", "tools": "read", "procedures": "read",
    "setup-agent": "never",

    "jobs next": "handoff", "jobs done": "handoff", "jobs fail": "handoff",
    "analyse save": "handoff", "analyse save-rollup": "handoff", "analyse queue": "handoff", "plan": "handoff",
    "textshots": "write",
    "selfcheck pack": "handoff", "selfcheck save": "handoff", "selfcheck show": "read",
    "brand pack": "handoff", "brand save": "handoff", "brand show": "read",
    "export": "write", "shoot add": "write", "shoot export": "write", "shoot list": "read", "shoot testkit": "write", "shoot show": "read",
    "shoot prep": "write", "shoot pack": "handoff", "shoot chapters": "handoff", "shoot tags": "handoff", "shoot angles": "handoff",

    "channel add": "write", "channel refresh": "write", "fetch": "write", "stats": "write", "ingest": "write",
    "render": "write", "db migrate": "write", "db export": "write", "db sync": "write", "jobs cancel": "write",
    "gate open": "handoff", "gate list": "read", "gate show": "read",

    "serve": "never", "ui": "never", "stop": "never", "jobs wait": "never", "gate wait": "never", "mcp": "never",
}

# What stdout carries when it is not one JSON document.
STDOUT: dict[str, str] = {
    "analyse pack": "markdown", "analyse rollup": "markdown", "procedures": "markdown", "selfcheck pack": "markdown", "brand pack": "markdown", "shoot pack": "markdown",
    "db query": "table (json/csv/md with --format)", "db schema": "sql", "db path": "text",
    "videos list": "table (json/csv/md with --format)", "doctor": "text", "gate list": "table (json with --json)",
}

# Arguments an MCP caller may not pass unless writes are allowed.
WRITE_ARGS: dict[str, tuple[str, ...]] = {"db query": ("write",)}

EXIT_CODES = {"0": "ok", "1": "error (message on stderr)", "2": "timeout / server failure / validation refused; gate wait: changes requested",
              "3": "gate wait: the gate was cancelled",
              "4": "gate wait: timed out before you decided", "130": "interrupted"}


def _leaves(ap: argparse.ArgumentParser, prefix: tuple[str, ...] = ()) -> list[tuple[tuple[str, ...], argparse.ArgumentParser, str]]:
    out = []
    for a in ap._actions:
        if isinstance(a, argparse._SubParsersAction):
            helps = {c.dest: c.help or "" for c in a._choices_actions}
            for name, sp in a.choices.items():
                path = prefix + (name,)
                kids = _leaves(sp, path)
                if kids:
                    out += kids
                else:
                    out.append((path, sp, helps.get(name, "") or (sp.description or "")))
    return out


def _schema(sp: argparse.ArgumentParser) -> tuple[dict, list[dict]]:
    props: dict[str, Any] = {}
    required: list[str] = []
    argv_spec: list[dict] = []
    for a in sp._actions:
        if isinstance(a, (argparse._HelpAction, argparse._SubParsersAction)) or a.dest in ("help",):
            continue
        name = a.dest
        if isinstance(a, (argparse._StoreTrueAction, argparse._StoreFalseAction)):
            s: dict[str, Any] = {"type": "boolean"}
        elif a.type is int:
            s = {"type": "integer"}
        elif a.type is float:
            s = {"type": "number"}
        else:
            s = {"type": "string"}
        if a.choices:
            s["enum"] = list(a.choices)
        if a.help:
            s["description"] = a.help
        if a.default not in (None, False, argparse.SUPPRESS):
            s["default"] = a.default
        props[name] = s
        positional = not a.option_strings
        if positional and a.nargs not in ("?", "*"):
            required.append(name)
        elif a.required:
            required.append(name)
        argv_spec.append({"dest": name, "flag": None if positional else max(a.option_strings, key=len),
                          "bool": s["type"] == "boolean"})
    schema = {"type": "object", "properties": props, "additionalProperties": False}
    if required:
        schema["required"] = required
    return schema, argv_spec


def _tools(include_all: bool = False) -> list[dict]:
    from .cli import build_parser
    out = []
    for path, sp, help_ in _leaves(build_parser()):
        cmd = " ".join(path)
        cls = CLASS.get(cmd, "write")   # unclassified = treated as a write
        if cls == "never" and not include_all:
            continue
        schema, argv_spec = _schema(sp)
        out.append({"name": cmd.replace(" ", "_").replace("-", "_"), "command": cmd, "argv": ["python3", "reel.py", *path],
                    "class": cls, "description": help_, "stdout": STDOUT.get(cmd, "json"),
                    "input_schema": schema, "_argv": argv_spec})
    return out


def manifest(include_all: bool = False) -> dict:
    tools = [{k: v for k, v in t.items() if not k.startswith("_")} for t in _tools(include_all)]
    return {"name": "reel-cutter", "version": __version__, "cwd": str(REPO_ROOT),
            "procedures": "python3 reel.py procedures [name]",
            "classes": {"read": "never changes anything", "handoff": "the agent's side of the job loop",
                        "write": "changes data or spends time/network", "never": "process control; run in a shell, not as a tool"},
            "exit_codes": EXIT_CODES, "tools": tools}


def unclassified() -> list[str]:
    from .cli import build_parser
    return [" ".join(p) for p, _, _ in _leaves(build_parser()) if " ".join(p) not in CLASS]


def to_argv(tool: dict, args: dict) -> list[str]:
    known = {a["dest"]: a for a in tool["_argv"]}
    unknown = set(args) - set(known)
    if unknown:
        raise ValueError(f"unknown argument(s) for {tool['command']}: {', '.join(sorted(unknown))}")
    argv = list(tool["argv"][2:])
    for spec in tool["_argv"]:          # positionals first, in parser order
        if spec["flag"] is None and args.get(spec["dest"]) is not None:
            argv.append(str(args[spec["dest"]]))
    for spec in tool["_argv"]:
        v = args.get(spec["dest"])
        if spec["flag"] is None or v is None:
            continue
        if spec["bool"]:
            if v:
                argv.append(spec["flag"])
        else:
            argv += [spec["flag"], str(v)]
    return argv


# -------- MCP over stdio -----------------------------------------------------

PROTOCOL = "2025-06-18"


def serve_mcp(allow_writes: bool = False, stdin=None, stdout=None) -> int:
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    allowed = ("read", "handoff", "write") if allow_writes else ("read", "handoff")
    tools = {t["name"]: t for t in _tools() if t["class"] in allowed}

    def send(msg: dict) -> None:
        stdout.write(json.dumps(msg, ensure_ascii=False) + "\n")
        stdout.flush()

    def listing() -> list[dict]:
        out = []
        for t in tools.values():
            schema = json.loads(json.dumps(t["input_schema"]))
            if not allow_writes:
                for a in WRITE_ARGS.get(t["command"], ()):
                    schema["properties"].pop(a, None)
            out.append({"name": t["name"], "title": f"reel.py {t['command']}",
                        "description": f"[{t['class']}] {t['description']} — stdout: {t['stdout']}",
                        "inputSchema": schema,
                        "annotations": {"readOnlyHint": t["class"] == "read", "destructiveHint": False,
                                        "openWorldHint": t["command"] in ("fetch", "ingest", "probe", "channel add", "channel refresh", "stats")}})
        return out

    def call(name: str, args: dict) -> dict:
        t = tools.get(name)
        if not t:
            return {"content": [{"type": "text", "text": f"no tool {name!r} (writes allowed: {allow_writes})"}], "isError": True}
        if not allow_writes and any(args.get(a) for a in WRITE_ARGS.get(t["command"], ())):
            return {"content": [{"type": "text", "text": "writes are off on this server (start it with --allow-writes)"}], "isError": True}
        try:
            argv = to_argv(t, args)
        except ValueError as exc:
            return {"content": [{"type": "text", "text": str(exc)}], "isError": True}
        p = subprocess.run([sys.executable, str(REPO_ROOT / "reel.py"), *argv], cwd=REPO_ROOT,
                           capture_output=True, text=True, timeout=3600)
        text = p.stdout.strip() or p.stderr.strip()[-4000:] or f"exit {p.returncode}"
        if p.returncode and p.stdout.strip() and p.stderr.strip():
            text += "\n\n[stderr]\n" + p.stderr.strip()[-2000:]
        return {"content": [{"type": "text", "text": text}], "isError": p.returncode != 0}

    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            send({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}})
            continue
        mid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}
        if mid is None:                  # a notification (initialized, cancelled …): no reply
            continue
        try:
            if method == "initialize":
                result = {"protocolVersion": params.get("protocolVersion") or PROTOCOL,
                          "capabilities": {"tools": {"listChanged": False}},
                          "serverInfo": {"name": "reel-cutter", "version": __version__},
                          "instructions": "The channel desk's CLI as tools. Read `procedures` first (the step-by-step "
                                          "skills), then take work with `jobs_next`. Approval of reels is a human click; "
                                          "no tool writes approved.json."}
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": listing()}
            elif method == "tools/call":
                result = call(params.get("name", ""), params.get("arguments") or {})
            else:
                send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"no method {method}"}})
                continue
            send({"jsonrpc": "2.0", "id": mid, "result": result})
        except Exception as exc:   # one bad call must not end the session
            send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32603, "message": f"{type(exc).__name__}: {exc}"}})
    return 0


# -------- procedures (the skills, for any harness) ---------------------------

SKILLS_DIR = REPO_ROOT / ".claude" / "skills"          # canonical; .agents/skills/* link here (Codex, Hermes)
HARNESSES = ("claude", "codex", "hermes")


def _frontmatter(text: str) -> dict:
    if not text.startswith("---"):
        return {}
    head = text.split("---", 2)[1]
    out = {}
    for line in head.splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            out[k.strip()] = v.strip()
    return out


def procedures(name: str | None = None) -> dict | str:
    """No name: the index (name, description, path). A name: that SKILL.md, plus the files it may point to."""
    skills = sorted(p for p in SKILLS_DIR.iterdir() if (p / "SKILL.md").exists()) if SKILLS_DIR.exists() else []
    if not name:
        return {"procedures": [{"name": p.name, "description": _frontmatter((p / "SKILL.md").read_text()).get("description", ""),
                                "path": str((p / "SKILL.md").relative_to(REPO_ROOT))} for p in skills],
                "read": "python3 reel.py procedures <name>"}
    for p in skills:
        if p.name == name:
            refs = sorted(str(f.relative_to(REPO_ROOT)) for f in p.rglob("*") if f.is_file() and f.name != "SKILL.md")
            text = (p / "SKILL.md").read_text()
            if refs:
                text += "\n\n---\nFiles this procedure may point to (read them when it says so):\n" + "\n".join(f"- {r}" for r in refs) + "\n"
            return text
    raise RuntimeError(f"no procedure {name!r}; one of {', '.join(p.name for p in skills)}")


# -------- setup-agent --------------------------------------------------------


def _mcp_entry() -> dict:
    return {"command": sys.executable, "args": [str(REPO_ROOT / "reel.py"), "mcp"], "cwd": str(REPO_ROOT)}


def setup_agent(harness: str, write: bool = False, mcp: bool = True) -> dict:
    """Make this repo drivable by `harness`. Writes only project-local files, and only with `write`;
    user-global config (Hermes) is printed for you to paste, never edited."""
    import os
    if harness not in HARNESSES:
        raise RuntimeError(f"unknown harness {harness!r}; one of {', '.join(HARNESSES)}")
    e = _mcp_entry()
    report: dict[str, Any] = {"harness": harness, "wrote": [], "skipped": [], "next": []}
    links = REPO_ROOT / ".agents" / "skills"
    report["skills"] = str(SKILLS_DIR.relative_to(REPO_ROOT)) if harness == "claude" else str(links.relative_to(REPO_ROOT))
    if harness != "claude":
        missing = [p.name for p in SKILLS_DIR.iterdir() if (p / "SKILL.md").exists() and not (links / p.name).exists()]
        if missing and write:
            links.mkdir(parents=True, exist_ok=True)
            for n in missing:
                os.symlink(Path("..") / ".." / ".claude" / "skills" / n, links / n)
            report["wrote"].append(f".agents/skills/{{{','.join(missing)}}}")
        elif missing:
            report["skipped"].append(f".agents/skills links missing: {', '.join(missing)}")

    def put(rel: str, text: str) -> None:
        dest = REPO_ROOT / rel
        if dest.exists():
            report["skipped"].append(f"{rel} exists — add the snippet by hand")
            report["snippet"] = text
        elif write:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(text)
            report["wrote"].append(rel)
        else:
            report["snippet"] = text
            report["next"].append(f"re-run with --write to create {rel}")

    if mcp and harness == "claude":
        put(".mcp.json", json.dumps({"mcpServers": {"reel": {k: v for k, v in e.items() if k != "cwd"}}}, indent=2) + "\n")
        report["next"].append("Claude Code asks once to approve the project MCP server `reel`; the CLI path works without it")
    elif mcp and harness == "codex":
        args = ", ".join(json.dumps(a) for a in e["args"])
        put(".codex/config.toml", f'[mcp_servers.reel]\ncommand = {json.dumps(e["command"])}\nargs = [{args}]\ncwd = {json.dumps(e["cwd"])}\n')
        report["next"].append("Codex loads a project .codex/config.toml only for a trusted project — trust this folder when Codex asks")
    elif mcp and harness == "hermes":
        report["snippet"] = ("# ~/.hermes/config.yaml\nmcp_servers:\n  reel:\n"
                             f"    command: {json.dumps(e['command'])}\n    args: [{', '.join(json.dumps(a) for a in e['args'])}]\n"
                             f"    cwd: {json.dumps(e['cwd'])}\n")
        report["next"].append("paste the snippet into ~/.hermes/config.yaml (user-global; not written by this command)")
    report["next"].append("start work: `python3 reel.py ui --agent " + {"claude": "claude-code"}.get(harness, harness) + "` "
                          "(or, without background commands, loop `jobs next`)")
    return report
