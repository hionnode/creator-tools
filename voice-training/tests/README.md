# tests/

Unit and API tests for `src/coach/`, standard library `unittest` only:

    uv run python -m unittest discover -s tests -t .

They point `COACH_DATA` at a temp folder and `COACH_PORT` at 8791 before importing the coach, so they never touch
`data/` or a running server. No test calls Sarvam, ffmpeg or any network service.
