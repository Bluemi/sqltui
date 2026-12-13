"""End-to-end tests that instances produced by :func:`sqltui.build` can be
committed to a database, using an in-memory SQLite DB."""

from datetime import UTC, date, datetime, time

from sqlalchemy import create_engine
from sqlmodel import Field, Session, SQLModel, select
from textual.widgets import Switch

from sqltui import build
from sqltui.widget_builder.fields import FieldsInputWidget


class Sprocket(SQLModel, table=True):
    # unique table name: SQLModel metadata is global across all test modules,
    # so this must not clash with table=True classes in the other tests
    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(default='gadget', min_length=1)
    count: int = Field(default=1, ge=0)
    active: bool = Field(default=False)
    event_day: date | None = Field(default=date(2026, 1, 15))
    doors_open: time | None = Field(default=time(9, 30))
    # SQLModel maps datetime columns to UTCDateTime, which only accepts
    # timezone-aware values
    starts_at: datetime | None = Field(default=datetime(2026, 1, 15, 9, 30, tzinfo=UTC))


def _session() -> Session:
    engine = create_engine('sqlite://')
    SQLModel.metadata.create_all(engine)
    return Session(engine)


def test_build_result_can_be_committed_to_db():
    async def on_ready(pilot):
        pilot.app.query_one('#text_input').text = 'flux capacitor'
        pilot.app.query_one('#number_input').value = '42'
        pilot.app.query_one('#bool_switch', Switch).value = True
        # date/time/datetime widgets all use '#date_input', in field order:
        # event_day, doors_open, starts_at
        pilot.app.query('#date_input')[0].value = '16.03.2027'
        # the form is taller than the headless screen: scroll to the action
        # bar so the final Done click lands on a visible widget
        pilot.app.query_one(FieldsInputWidget).scroll_end(animate=False)

    result = build(Sprocket, headless=True, on_ready=on_ready)
    assert result is not None

    with _session() as session:
        session.add(result)
        session.commit()

        # committing assigned the primary key
        assert result.id is not None
        # and the row is readable back with the edited values
        stored = session.exec(select(Sprocket)).one()
        assert stored.id == result.id
        assert stored.name == 'flux capacitor'
        assert stored.count == 42
        assert stored.active is True
        assert stored.event_day == date(2027, 3, 16)
        assert stored.doors_open == time(9, 30)
        assert stored.starts_at == datetime(2026, 1, 15, 9, 30, tzinfo=UTC)