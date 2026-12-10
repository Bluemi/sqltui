#!/usr/bin/env python3
from datetime import datetime
from typing import Optional

from sqlalchemy import Column, JSON, create_engine
from sqlmodel import Field, Relationship, SQLModel, Session, select

from sqltui import build, TuiModel, MultiLangStr, format_datetime


class Event(TuiModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)

    title: str = Field(title='Title')
    price: int = Field(title='Event Price')
    desc: MultiLangStr = Field(sa_column=Column(MultiLangStr.as_mutable(JSON)), title='Description')
    start_date: datetime = Field(title='Start Date')

    is_public: bool = Field(title='Is Public')

    # visitors: List[User] = Relationship(back_populates='event')

    def short_repr(self) -> str:
        return f'{self.title} - {format_datetime(self.start_date)}'


'''
class User(TuiModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str

    event_id: Optional[int] = Field(default=None, foreign_key='event.id')
    event: Optional[Event] = Relationship(back_populates='visitors')

    def short_repr(self) -> str:
        return self.name
'''


def main_build():
    # engine = create_engine("sqlite:///database.db")
    # SQLModel.metadata.create_all(engine)

    my_event = Event(title='My Event', desc=MultiLangStr({'en': 'My description', 'de-informal': 'Mein Event'}),
                     price=100, start_date=datetime.now(), is_public=True)
    event = build(my_event)  # , widget_builder={'desc': multi_lang_str_from_options_dir('testdata/descriptions')})

    print(event)

    """
    with Session(engine) as session :
        session.add(event)
        session.commit()

    with Session (engine) as session :
        events = session.exec(select (Event)).all()
        print(f 'found {len(events)} events')
        for ev in events:
        print(ev, ev.visitors)
    """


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
