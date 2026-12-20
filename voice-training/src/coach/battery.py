"""The two assessment batteries: what each test is, how long it runs, which skills it feeds.

Test ids are stable (`W1`…`W6`, `S1`…`S7`) — forms, responses and the judge envelopes refer to them.
"""

from __future__ import annotations

WRITING_DIMS = ["clarity", "concision", "structure", "audience", "precision", "reasoning", "voice", "mechanics"]
SPEAKING_DIMS = ["pace", "fluency", "fillers", "variety", "projection", "clarity", "structure", "explaining"]

DIM_LABELS = {
    "clarity": "Clarity", "concision": "Concision", "structure": "Structure", "audience": "Audience",
    "precision": "Precision", "reasoning": "Reasoning", "voice": "Voice", "mechanics": "Mechanics",
    "pace": "Pace", "fluency": "Fluency", "fillers": "Filler control", "variety": "Vocal variety",
    "projection": "Projection", "explaining": "Explaining on camera",
}

WRITING = [
    {"id": "W1", "name": "Tighten and fix", "what": "Cut a bloated paragraph to about 60% and fix 4 planted errors",
     "skills": ["concision", "precision", "mechanics"], "seconds": 240, "bank": True},
    {"id": "W2", "name": "Explain to a beginner", "what": "One concept, one reader, 150 words or fewer",
     "skills": ["audience", "clarity", "precision"], "seconds": 240, "max_words": 150, "bank": True},
    {"id": "W3", "name": "Order and TL;DR", "what": "Put 6 shuffled paragraphs in order, then summarise in 40 words",
     "skills": ["structure"], "seconds": 240, "max_words": 40, "bank": True},
    {"id": "W4", "name": "Decision message", "what": "Recommend one of two options to your lead on Slack",
     "skills": ["reasoning", "clarity", "structure"], "seconds": 240, "max_words": 200, "bank": True},
    {"id": "W5", "name": "Three hooks for X", "what": "Three opening tweets for the same thread, 280 characters each",
     "skills": ["voice", "concision"], "seconds": 180, "max_chars": 280, "bank": True},
    {"id": "W6", "name": "Your note, on LinkedIn", "what": "Turn a note from your vault into a post in your voice",
     "skills": ["voice", "precision", "concision"], "seconds": 300, "max_words": 180, "bank": False},
]

RAINBOW = ("When the sunlight strikes raindrops in the air, they act as a prism and form a rainbow. The rainbow is a "
           "division of white light into many beautiful colors. These take the shape of a long round arch, with its "
           "path high above, and its two ends apparently beyond the horizon. There is, according to legend, a boiling "
           "pot of gold at one end. People look, but no one ever finds it. When a man looks for something beyond his "
           "reach, his friends say he is looking for the pot of gold at the end of the rainbow.")

SPEAKING = [
    {"id": "S1", "name": "Voice range", "what": "Hold “aah”, glide low to high, count to ten",
     "skills": ["variety", "projection"], "prep": 0, "seconds": 30, "bank": False, "parts": 1},
    {"id": "S2", "name": "Read aloud", "what": "A standard passage, then a technical paragraph",
     "skills": ["pace", "clarity"], "prep": 0, "seconds": 90, "bank": True, "parts": 2},
    {"id": "S3", "name": "Stress the word", "what": "One sentence three times, stressing a different word each time",
     "skills": ["variety"], "prep": 0, "seconds": 15, "bank": True, "parts": 3},
    {"id": "S4", "name": "Impromptu", "what": "A random prompt, 15 s to think, 1 min to talk",
     "skills": ["fluency", "fillers", "structure"], "prep": 15, "seconds": 60, "bank": True, "parts": 1},
    {"id": "S5", "name": "Explain a diagram", "what": "A system diagram, explained to a smart non-engineer",
     "skills": ["explaining", "structure", "fluency"], "prep": 30, "seconds": 120, "bank": True, "parts": 1},
    {"id": "S6", "name": "Reel pitch", "what": "Camera on. Hook in 3 seconds, then one point",
     "skills": ["explaining", "variety", "projection"], "prep": 15, "seconds": 45, "bank": True, "parts": 1, "camera": True},
    {"id": "S7", "name": "Meeting update", "what": "A question from your manager. Bottom line first",
     "skills": ["structure", "projection", "fillers"], "prep": 15, "seconds": 60, "bank": True, "parts": 1},
]

TESTS = {t["id"]: t for t in WRITING + SPEAKING}


def battery(tool: str) -> list[dict]:
    return WRITING if tool == "writing" else SPEAKING


def dims(tool: str) -> list[str]:
    return WRITING_DIMS if tool == "writing" else SPEAKING_DIMS


def tool_of(test: str) -> str:
    return "writing" if test.startswith("W") else "speaking"
