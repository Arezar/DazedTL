"""Compatibility entry point for the desktop TXT pipeline."""

from scenario_txt.vndb import fetch, main, match

__all__ = ["fetch", "main", "match"]

if __name__ == "__main__":
    main()
