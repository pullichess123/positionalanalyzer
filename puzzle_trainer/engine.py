"""Asks Stockfish to judge positions, unless the answer is already in the database."""

import shutil

import chess
import chess.engine
from chess.engine import Cp, Mate

from puzzle_trainer.storage import find_evaluation, find_top_moves

DEPTH = 15          # For judging every move and screening puzzles
RECHECK_DEPTH = 20  # For a more careful look at the puzzles that pass


class Evaluator:
    """Use as `with Evaluator(connection) as evaluator:` so Stockfish always gets closed.

    It only reads the database. New answers collect in `new_evaluations` and
    `new_top_moves` for the caller to save, so several processes never write at once.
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
        self.new_top_moves = []    # The same, when asked for the two best moves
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

    def top_moves(self, fen):
        """Return Stockfish's two best moves, in the shape the database stores.

        The position must have at least two legal moves. That is always true where
        the player went wrong, because they had a better move to choose.
        """
        saved = find_top_moves(self.connection, fen, self.depth, self.name)
        if saved:
            self.lookups += 1
            return dict(saved)

        # multipv=2 asks for the two best lines of play instead of only one.
        best, second = self.engine.analyse(
            chess.Board(fen), chess.engine.Limit(depth=self.depth), multipv=2, game=fen
        )
        best_score, second_score = best["score"].white(), second["score"].white()
        row = {
            "fen": fen,
            "depth": self.depth,
            "engine": self.name,
            "best_move": best["pv"][0].uci(),
            "best_cp": best_score.score(),
            "best_mate": best_score.mate(),
            "second_move": second["pv"][0].uci(),
            "second_cp": second_score.score(),
            "second_mate": second_score.mate(),
            "best_line": " ".join(move.uci() for move in best["pv"]),
        }
        self.new_top_moves.append(row)
        return row
