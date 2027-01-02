# Project: Personal Chess Puzzle Trainer

You are helping me build a tool that turns the player's own mistakes into puzzles they can practice. It is also my main portfolio project for software engineering and data internships, so the code must be clean, tested, and explainable by me in an interview.

## 1. End result
- Stockfish scans the player's past-year rated rapid games on Chess.com and finds moves where they missed a clearly best move.
- Each mistake becomes a puzzle with exactly one right answer, taken from the player's own games.
- The player solves puzzles on a web page with a clickable board. Missed puzzles come back after 1 day, then 3, then 7 (spaced repetition).
- A progress view shows the player's accuracy over time, by game phase (opening / middlegame / endgame), and by opening.
- The app is tested automatically (GitHub Actions), runs in Docker, is deployed online with PostgreSQL so the player can use it on their phone, and uses statistics to prioritize their weakest puzzle types.
- A public GitHub repo with a clear README, a demo, and tests.

## 2. Current status
- Block 1 (Data) is DONE: 1,788 games stored in SQLite, 1,481 rated rapid games from the past year. Reuse this code and database; don't rebuild it.

## 3. Rules
- Only use the player's rated rapid games from the past year. Store but skip abandoned games and games with fewer than 10 moves (flagged with for_analysis = 0).
- Privacy: keep the player's username, database, and any passwords/keys out of the public repo (local config or environment variables; database in .gitignore). Anonymize example games in the README.
- Core stack: Python, python-chess, Stockfish, SQLite, pandas, Matplotlib, pytest, Flask, and a small HTML/JavaScript board page. Later blocks add only the tools named in that block. Don't add anything else unless I ask.
- A puzzle must have ONE clearly best move. If the best and second-best moves are close, skip the position. Skip positions that were already hopelessly lost or completely won.
- Build one block at a time, don't start a block until I say so, test each block with pytest, and explain the code in plain language so I understand every line.
- Before running a new step on all games, test it on 20 games and show me the results.
- Keep commits small with clear messages.

## 4. Blocks
CORE
- Block 2 — Find mistakes: Stockfish analyzes each of the player's moves and saves the position (FEN), their move, the best move, and the evaluation before and after. Cache evaluations; use ~depth 15.
  - Convert each evaluation to expected points (winning chances from 0 to 1) for the player, and label moves by expected points lost: Inaccuracy 0.05–0.10, Mistake 0.10–0.20, Blunder 0.20+. Save all three types.
  - A missed forced mate counts only if the player's move lost the win (dropped below +3).
  - Pattern report: show where the errors cluster by game phase, opening, piece moved, and time left on the player's clock.
- Block 3 — Make puzzles: keep only positions with one clearly best move (at least 0.08 expected points better than the second-best). Screen positions at depth 15 with a looser 0.05 gap, then recheck the ones that pass at depth 20 and keep only those that pass every rule with the 0.08 gap. Any final gap from 0.05 up can be tried without rerunning Stockfish. The puzzle's best move, evaluations, best line and label come from depth 20; the Block 2 labels stay unchanged. When several errors in a row share the same best move, keep only the first. Skip already lost or won positions: skip a position if the second-best move is also +3 or better for the player, or if even the best move leaves the player at -3 or worse. Tag each puzzle with game phase, opening, date, and the player's time left on the clock (if available). Keep one puzzle per position (ignoring the FEN move counters), and save how many times the player went wrong there.
- Block 4 — Trainer: a local Flask web page with a clickable board. The player plays a move and sees if it was right, plus the best line. Accept any answer within 0.02 expected points of the best move. Missed puzzles come back after 1, 3, then 7 days. Save their attempts. After the player answers, show their original move, its label, the best move, the date, the opening and the game link. Never show their original move before they answer.
- Block 5 — Progress: charts of accuracy over time, by game phase, and by opening.
- Block 6 — README: what it does, how to run it, screenshots/demo, and tests.

ENGINEERING
- Block 7 — CI/CD (adds: GitHub Actions): run all pytest tests automatically on every push.
- Block 8 — Docker (adds: Docker): package the app with Stockfish so anyone can run it with one command.
- Block 9 — Cloud + database (adds: PostgreSQL, one free cloud host such as AWS, Azure, or Render): move puzzles and attempts from SQLite to PostgreSQL and deploy the trainer online so the player can use it on their phone. Keep secrets in environment variables.

DATA / STATISTICS
- Block 10 — Smart puzzle selection (adds: scikit-learn): predict which puzzles the player is likely to miss using features like game phase, time left, piece count, and opening (start with logistic regression). Serve their weakest puzzle types more often. Report how accurate the model is, in plain language.
- Block 11 — Did it work? Compare the player's mistake rate in real games before vs. after they started training, and explain clearly whether the difference is meaningful or could be chance.

OPTIONAL
- Block 12 — React + TypeScript (adds: React, TypeScript, react-chessboard, chess.js): rebuild the trainer page for a smoother interface.

## 5. My examples
I will give examples for each block (games, positions, expected puzzles). Use them as test cases, and tell me if they conflict with the rules.

## 6. Full execution
After the core blocks work, run the full pipeline on all 1,481 games and review the puzzles with me. At the end, help me write 2–3 accurate resume bullets that only claim what exists in the repo.

Start by confirming the goal, then ask me for anything you need before Block 2.
