# 02. ReAct-style research agent

**Level:** Beginner

## Goal
Give the agent search and fetch tools and have it answer questions that need several lookups (e.g. "Compare the populations of the three largest cities in Kerala").

## You'll learn
Reasoning traces, stopping conditions, handling tool errors.

## Setup
Requires Python 3.10+.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pip install -e .
Copy-Item .env.example .env   # then put your real keys in .env (never commit it)
```

Run quality gates:
```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe -m mypy src
```

## Notes: what failed / what I learned
- (fill in as you build)

