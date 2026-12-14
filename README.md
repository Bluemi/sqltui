# sqltui

Create terminal form interfaces (TUIs) from SQLModel models.

`sqltui` introspects a [SQLModel](https://sqlmodel.tiangolo.com/) class, renders one
input widget per field using [Textual](https://textual.textualize.io/), and writes the
edited values back — no form definitions, no wiring.

```python
from datetime import datetime

from sqlmodel import Field, SQLModel

from sqltui import build


class Event(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)  # primary keys are skipped

    title: str = Field(title='Title', min_length=1)
    price: float = Field(title='Event Price', decimal_places=2)
    start_date: datetime = Field(default_factory=datetime.now)
    is_public: bool = Field(default=True)


event = build(Event)  # opens the form; returns the edited instance, or None on Cancel
```

`build()` also accepts an existing instance: its current field values pre-fill the
form, and the edited values are written back onto it.

Every form is headed by what it is doing: `New Event` for a class, `Edit Event: Concert -
2026-12-01` for an existing instance, named by its `str()` (give the model a `__str__()`
to make that identifiable). Nested relationship sub-forms carry the related model's own
header, e.g. `New Note`. Pass `title='...'` to override the header, `title=''` to drop it.

## Headless mode

`build(headless=True)` runs the form without a terminal, for scripts and tests. An
optional `on_ready` coroutine is awaited with the app's
[Pilot](https://textual.textualize.io/guide/testing/) once the form is mounted, so
you can drive the UI:

```python
from sqltui import build


async def fill(pilot):
    pilot.app.query('TextArea')[0].text = 'buy milk'


event = build(Event, headless=True, on_ready=fill)
```

After `on_ready` returns, the form clicks **Done** and `build()` returns the
instance; invalid values don't block the build (the instance is returned as-is,
so assert on field values in your tests). Ending the form via the pilot's Cancel
button makes `build()` return `None`. Setting `SQLTUI_HEADLESS` to a truthy
environment variable makes plain `build()` calls headless too; headless builds
also work from inside a running event loop.

## Supported field types

| Field type        | Widget                                        |
| ----------------- | --------------------------------------------- |
| `str`             | multi-line text area                          |
| `MultiLangStr`    | one text area per language                    |
| `datetime`        | masked input `dd.mm.yyyy hh:mm`               |
| `date`            | masked input `dd.mm.yyyy`                     |
| `time`            | masked input `hh:mm` (minute precision)       |
| `int`, `float`    | number input                                  |
| `bool`            | switch                                        |
| relationship      | nested sub-form (see below)                   |

Nullable variants (`X | None`) are supported for all of these. Primary key and foreign
key columns are skipped automatically. Fields whose type has no matching widget fall
back to a read-only label.

`datetime` values are always timezone-aware: the masked input keeps the timezone of the
field's existing value, or falls back to your local timezone, so form results can be
stored as-is in database columns that require timezone information.

## Validation

Pydantic constraint metadata on `Field()` is enforced live in the UI:

- `min_length` / `max_length` (strings, and each `MultiLangStr` entry)
- `gt` / `ge` / `lt` / `le` (numbers, dates, times)
- `multiple_of`, `max_digits`, `decimal_places` (numbers)

Each field shows a tri-state border (untouched / valid / invalid). Invalid or partially
typed input never replaces the previous value. The **Done** button stays disabled while
any field is invalid (e.g. `None` on a non-nullable field); **Cancel** makes `build()`
return `None`.

## Relationships

Relationships render as an indented sub-form: one-to-many fields get a list of related
instances with an **Add** button that opens a nested form, single relationships show a
form for the related instance.

- Editing requires `back_populates` on the relationship (the reverse field is excluded
  from the sub-form so the two forms don't nest circularly). Without it, the field is
  shown read-only with a warning notification instead of crashing.
- Related classes should implement `__str__()`; it's used to display instances in lists.

Instead of building a new related instance, a relationship can also pick existing
instances stored in the database:

```python
from sqltui.widget_builder.db import PickFromDb

selector = WidgetSelector.default().with_loader(PickFromDb(session, User))
```

This adds a **Pick User** button below the field. For a single relationship, the picker
lists every stored instance of that model; choosing one assigns it to the field. List
relationships get a multi-select picker instead: instances the field already holds show
up pre-checked and locked, and **Add** appends the newly picked ones to the list. The
picker only matches relationship fields of exactly that model (narrow it further with
`.for_field(...)`); on an empty table it notifies a warning and closes without changing
the value.

## Multi-language text

`MultiLangStr` is a `dict[str, str]` (language code → text). For database columns, give
it an explicit JSON column type:

```python
from sqlalchemy import JSON, Column
from sqlmodel import Field

from sqltui import MultiLangStr


class Product(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    desc: MultiLangStr = Field(
        sa_column=Column(MultiLangStr.as_mutable(JSON)), title='Description'
    )
```

The widget renders one text area per language. An empty field is seeded with `en` and
`de-informal`. The languages are configurable via `WidgetSelector.default()`:

```python
from sqltui.widget_builder.selector import WidgetSelector

selector = WidgetSelector.default(languages=['en', 'de-informal', 'fr'])
product = build(Product, selector)
```

To configure languages for a single field only, register a customized
`MultiLangText` instead (see the next section):

```python
from sqltui.widget_builder.multi_lang_str import MultiLangText

selector = WidgetSelector.default().with_displayer(
    MultiLangText(languages=['en', 'de-informal', 'fr']).for_field('desc'),
    append=False,
)
```

Languages already present in a field's value get a text area as well, so existing
entries are neither hidden nor lost.

## Customizing widgets

Widget choice goes through a `WidgetSelector`: the first builder whose `can_load()`
matches a field wins. `WidgetSelector.default()` ships the builders listed above.
Register your own with `with_displayer()` / `with_loader()` (pass `append=False` to
take priority), and restrict a builder to specific fields with `.for_field(...)`:

```python
from sqltui import build, weekly
from sqltui.widget_builder.dates import DateSelect
from sqltui.widget_builder.selector import WidgetSelector

selector = WidgetSelector.default().with_loader(
    # offer weekly 9:30 (Mon) slots within ±5 weeks for start_date
    DateSelect(weekly(('mon', '9:30'))).for_field(['start_date'])
)
event = build(Event, selector)
```

`CustomWidget(name, matcher, build_func)` plugs arbitrary widgets into the
selector, and `weekly()` generates the datetime option lists consumed by
`DateSelect`.

## Main menu

`sqltui.main_menu()` wraps the forms in a navigable menu: pick a model class, run one
of its class actions, and — if an action returns an instance (or a list of instances) —
run one of the instance actions on that instance (or all of them). Every menu is a
radio-button list with a Cancel option and vim-style `j`/`k` bindings:

```python
from sqlmodel import Session, create_engine

from sqltui.main_menu import ModelOption, main_menu

engine = create_engine('sqlite:///app.db')
with Session(engine) as session:
    main_menu(session, [ModelOption(Event), ModelOption(User)])
```

Actions are plain synchronous callables `(model_class_or_instance, session)`. An action
whose first parameter is annotated `type[T]` is a *class action*, any other is an
*instance action*. An action returns `None` (back to the model menu), an instance (its
instance actions are presented), or a list of instances (the chosen instance action runs
on all of them, then their instance actions are presented).

The instance-action menu says what it acts on: a single instance is named in the title
via `str()`, collapsed to one line and truncated with `…`; a list is shown as its count.

Every menu carries the context of its step, and the menu after a step reports what
happened:

- the model menu counts what is stored per class — `Event (12 stored)`, so empty tables
  are visible before choosing into them;
- the class-action menu repeats that count in its title;
- the instance-action menu of a list adds a line naming its instances, ending in
  `+N more` for long lists;
- the next menu shows a note about the step before it: `Saved "Alice"`,
  `Cancelled — nothing stored`, `Deleted 3 Events`, `No Event stored yet`.

Own actions can join in: declare a third parameter to report a note
(`def archive(event, session, status): status.note('Archived')`), and set
`action.confirm = Confirmation('Delete', 'Deleted')` to have the menu ask before the
action runs — once for a whole list, naming its instances. The default `delete` does
this, so nothing is removed without a question.

`ModelOption(model_class, widget_selector=None, actions=None)` falls back to the
default actions `edit` (opens the instance's form), `delete` (removes it
from the database), `create_new`, and `load_from_db` (pick a stored instance; it's
returned as-is, nothing is edited automatically). `main_menu(session)` without options
creates one entry per mapped SQLModel class.

`edit` and `create_new` commit what their form returns, so there is no separate save
action: a form ended with **Done** is stored, one cancelled with **Cancel** leaves the
database untouched.

`edit` and `create_new` open their form with the option's `widget_selector`, augmented
with a `PickFromDb` loader for every mapped SQLModel class: every relationship field in
every form (nested sub-forms share the selector) gets a **Pick X** button for picking
stored instances, without manual registration. A manually registered `PickFromDb` keeps
priority and isn't duplicated. Each picker is headed by what it offers —
`Pick User (7 stored) — currently "Alice"` for a single relationship,
`Add User (7 stored) — 2 already selected` for a many-relationship.

## Demo

The package ships an interactive demo (an `Event`/`User` model with relationships,
multi-language text, and date pickers):

```sh
sqltui        # console script, or:
./run.sh      # same, via uv

sqltui-menu   # main menu over the demo models (SQLite database.db), or:
./run.sh rm   # same, via uv
```

## Requirements

- Python 3.14+
- [sqlmodel](https://sqlmodel.tiangolo.com/), SQLAlchemy, Pydantic, Textual
  (pulled in automatically)

Development uses [uv](https://docs.astral.sh/uv/): `uv sync` then `uv run sqltui`.

## Limitations

- `time` fields have minute precision.
- No test suite yet.

## License

MIT
