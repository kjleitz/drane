"""Module entry point for `python -m drane`."""

from .cli import app


def main() -> None:
    """Invoke the Typer CLI application."""
    app()


if __name__ == "__main__":  # pragma: no cover
    main()
