"""Interactive demo for :func:`sqltui.build`.

Run it with the ``sqltui`` console script (or ``./run.sh``): it opens a TUI
form for a sample :class:`Event` model and prints the edited instance.
"""

from datetime import date, datetime, time
from pathlib import Path

from sqlalchemy import JSON, Column, create_engine
from sqlmodel import Field, Relationship, Session, SQLModel

from .tui import build
from .widget_builder.dates import DateSelect, format_datetime, weekly
from .widget_builder.db import PickFromDb
from .widget_builder.multi_lang_str import LoadFromDir, MultiLangStr
from .widget_builder.selector import WidgetSelector

# fake event descriptions for the desc field's LoadFromDir loader, at the repo
# root: one sub-directory per candidate description, one text file per
# language. Anchored to __file__ so the demo finds them from any working
# directory (an installed package without the directory just warns on open)
DESCRIPTIONS_DIR = Path(__file__).resolve().parents[2] / 'descriptions'


class Event(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)

    title: str = Field(title='Title', default='Titel', min_length=1)
    price: float = Field(title='Event Price', decimal_places=2)
    desc: MultiLangStr = Field(sa_column=Column(MultiLangStr.as_mutable(JSON)), title='Description')
    start_date: datetime = Field(title='Start Date', default_factory=datetime.now)
    end_date: datetime = Field(title='End Date', default=datetime.fromisoformat('2026-12-12'))
    event_day: date | None = Field(title='Event Day')
    doors_open: time | None = Field(title='Doors Open')

    is_public: bool = Field(title='Is Public', default=True)

    visitors: list[User] = Relationship(back_populates='event')

    def __str__(self) -> str:
        return f'{self.title} - {format_datetime(self.start_date)}'


class User(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(title='Name')
    age: int | None = Field(title='Age', default=18)

    event_id: int | None = Field(default=None, foreign_key='event.id')
    event: Event | None = Relationship(back_populates='visitors')

    def __str__(self) -> str:
        return self.name


def main() -> None:
    """Build and print a sample ``Event`` through the interactive form."""
    engine = create_engine('sqlite:///database.db')
    with Session(engine) as session:
        selector = WidgetSelector.default().with_loader(
            DateSelect(weekly(('mon', '9:30'))).for_field(['start_date'])
        ).with_loader(
            LoadFromDir(DESCRIPTIONS_DIR).for_field(['desc'])
        ).with_loader(
            PickFromDb(session, User)
        )
        event = build(Event, selector)
        if event:
            print(event, event.visitors)
