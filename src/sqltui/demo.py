"""Interactive demo for :func:`sqltui.build`.

Run it with the ``sqltui`` console script (or ``./run.sh``): it opens a TUI
form for a sample :class:`Event` model and prints the edited instance.
"""

from datetime import date, datetime, time

from sqlalchemy import JSON, Column
from sqlmodel import Field, Relationship, SQLModel

from .build import build
from .widget_builder.dates import SelectDateBuilder, format_datetime, weekly
from .widget_builder.multi_lang_str import MultiLangStr
from .widget_builder.selector import WidgetSelector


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
    selector = WidgetSelector.default().with_loader(
        SelectDateBuilder(weekly(('mon', '9:30'))).for_field(['start_date'])
    )
    event = build(Event, selector)
    if event:
        print(event, event.visitors)
