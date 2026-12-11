#!/usr/bin/env python3
from datetime import datetime
from typing import Optional

from sqlalchemy import Column, JSON, create_engine
from sqlmodel import Field, Relationship, SQLModel, Session, select

from sqltui import build, TuiModel, MultiLangStr, format_datetime
from sqltui.widget_builder.dates import SelectDateBuilder, weekly
from sqltui.widget_builder.selector import WidgetSelector


class Event(TuiModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)

    title: str = Field(title='Title')
    price: int | None = Field(title='Event Price')
    desc: MultiLangStr = Field(sa_column=Column(MultiLangStr.as_mutable(JSON)), title='Description')
    start_date: datetime = Field(title='Start Date')
    end_date: datetime = Field(title='End Date')

    is_public: bool = Field(title='Is Public')

    visitors: list[User] = Relationship(back_populates='event')

    def short_repr(self) -> str:
        return f'{self.title} - {format_datetime(self.start_date)}'


class User(TuiModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str = Field(title='Name')

    event_id: Optional[int] = Field(default=None, foreign_key='event.id')
    event: Optional[Event] = Relationship(back_populates='visitors')

    def short_repr(self) -> str:
        return self.name


def main_build():
    # engine = create_engine("sqlite:///database.db")
    # SQLModel.metadata.create_all(engine)

    selector = WidgetSelector.default()
    selector.add_loader(SelectDateBuilder(weekly(('mon', '9:30'))).for_field(['start_date', 'end_date']))
    event = build(Event, selector)  # , widget_builder={'desc': multi_lang_str_from_options_dir('testdata/descriptions')})

    print(event, event.visitors)

    # with Session(engine) as session :
    #     session.add(event)
    #     session.commit()

    # with Session (engine) as session :
    #     events = session.exec(select (Event)).all()
    #     print(f 'found {len(events)} events')
    #     for ev in events:
    #     print(ev, ev.visitors)


def main_edit():
    engine = create_engine("sqlite:///database.db")
    SQLModel.metadata.create_all(engine)

    with Session(engine) as session:
        events = session.exec(select(Event)).all()
        if events:
            first_event = events[0]
            # edit(first_event)
        else:
            print('no events found')


if __name__ == '__main__':
    main_build()
