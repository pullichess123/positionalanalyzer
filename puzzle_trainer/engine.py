"""Asks Stockfish to judge positions, unless the answer is already in the database."""

import shutil

import chess
import chess.engine
from chess.engine import Cp, Mate

from puzzle_trainer.storage import find_evaluation

DEPTH = 15


class Evaluator:
    """Use as `with Evaluator(connection) as evaluator:` so Stockfish always gets closed.

    It only reads the database. New answers collect in `new_evaluations` for the
    caller to save, so that several processes never write at the same time.
    """

    def __init__(self, connection, depth=DEPTH):
        path = shutil.which("stockfish")
        if path is None:
            raise SystemExit("Stockfish is not installed. On a Mac, run: brew install stockfish")
        self.connection = connection
        self.depth = depth
        self.engine = chess.engine.SimpleEngine.popen_uci(path)
        self.name = self.engine.id["name"]
        self.new_evaluations = []  # Positions Stockfish had to work out
        self.lookups = 0           # Positions that were already in the database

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
            saved = self.ask_stockfish(fen)
            self.new_evaluations.append(saved)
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
