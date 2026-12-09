#!/usr/bin/env python3
from typing import Optional

from sqlmodel import Field

from sqltui import TuiModel


class Event(TuiModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)

    title: str = Field()
    desc: MultiLangStr = Field(sa_column=Column(MultiLangStr.as_mutable(JSON)))
    start_date: datetime = Field(default_factory=read_datetime(weekly(('mon', '9:30'), start=-5, end=5)))
    price: int | None

    visitors: List[User] = Relationship(back_populates='event')


class User(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str

    event_id: Optional[int] = Field(default=None, foreign_key='event.id')
    event: Optional[Event] = Relationship(back_populates='visitors')


def main():
    print('hello world!')


if __name__ == '__main__':
    main()

