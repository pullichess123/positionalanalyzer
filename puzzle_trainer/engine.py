"""Asks Stockfish to judge positions, and remembers every answer in the database."""

import shutil

import chess
import chess.engine
from chess.engine import Cp, Mate

from puzzle_trainer.storage import find_evaluation, save_evaluation

DEPTH = 15


class Evaluator:
    """Use as `with Evaluator(connection) as evaluator:` so Stockfish always gets closed."""

    def __init__(self, connection, depth=DEPTH):
        path = shutil.which("stockfish")
        if path is None:
            raise SystemExit("Stockfish is not installed. On a Mac, run: brew install stockfish")
        self.connection = connection
        self.depth = depth
        self.engine = chess.engine.SimpleEngine.popen_uci(path)
        self.name = self.engine.id["name"]
        self.calls = 0    # Positions Stockfish had to work out
        self.lookups = 0  # Positions that were already in the database

    def __enter__(self):
        return self

    def __exit__(self, *error):
        self.engine.quit()

    def evaluate(self, board):
        """Return (score, best move) for a position. A score of + is good for White."""
        fen = board.fen()
        saved = find_evaluation(self.connection, fen, self.depth, self.name)
        if saved:
            self.lookups += 1
        else:
            self.calls += 1
            saved = self.ask_stockfish(fen)
            save_evaluation(self.connection, saved)
        score = Cp(saved["cp"]) if saved["mate"] is None else Mate(saved["mate"])
        return score, chess.Move.from_uci(saved["best_move"])

    def ask_stockfish(self, fen):
        """Analyze one position and return it in the shape the database stores."""
        # A new `game` value makes Stockfish clear its memory. Otherwise its answer
        # could depend on which positions it happened to see earlier.
        info = self.engine.analyse(
            chess.Board(fen), chess.engine.Limit(depth=self.depth), game=fen
        )
        score = info["score"].white()
        return {
            "fen": fen,
            "depth": self.depth,
            "engine": self.name,
            "cp": score.score(),  # None when there is a forced mate
            "mate": score.mate(),  # None when there isn't
            "best_move": info["pv"][0].uci(),
        }
