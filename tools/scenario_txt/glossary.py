"""Standalone glossary command and compatibility imports."""

from backend.scenario_txt.glossary import approved, draft, main, request

__all__ = ["approved", "draft", "request"]

if __name__ == "__main__":
    main()
