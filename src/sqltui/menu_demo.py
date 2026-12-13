"""Interactive demo for :func:`sqltui.main_menu`.

Run it with ``./run.sh rm``: it opens the main menu over the demo models
(:class:`Event` and :class:`User`), backed by the SQLite database.
"""

from sqlmodel import Session, SQLModel, create_engine

from .demo import Event, User
from .main_menu import ModelOption, main_menu


def main() -> None:
    """Open the main menu with the demo models."""
    engine = create_engine('sqlite:///database.db')
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        main_menu(session, [ModelOption(Event), ModelOption(User)])
