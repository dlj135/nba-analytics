---
paths:
  - "ask.py"
  - "ask_test.py"
---

# The question box

- The question box: new questions go in `ask_test.py` with a hand-written answer *before* tuning. `FRESH` questions are never used for tuning; once you've tuned on them, move them up and write new ones.
- The views in `ask.py` are what the model sees. A new table needs a view and a line in `TABLES`.
