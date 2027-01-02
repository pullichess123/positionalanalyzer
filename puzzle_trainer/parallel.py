"""Runs slow Stockfish work in several processes at once."""

from concurrent.futures import ProcessPoolExecutor, as_completed

PROCESSES = 4  # Each one runs its own Stockfish


def in_parallel(work, items):
    """Call work(item) for every item, yielding (item, result) as each one finishes.

    Results arrive in the order they finish, so the caller can save them right away.
    """
    pool = ProcessPoolExecutor(PROCESSES)
    try:
        # A "future" stands for a result that isn't ready yet.
        futures = {pool.submit(work, item): item for item in items}
        for future in as_completed(futures):
            yield futures[future], future.result()
    finally:
        pool.shutdown(cancel_futures=True)  # If something failed, don't start more work
