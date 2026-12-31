"""Compatibility entry point for the desktop TXT pipeline."""

from scenario_txt.pipeline import _propose, _select_terms, main, run

__all__ = ["_propose", "_select_terms", "main", "run"]

if __name__ == "__main__":
    main()
