"""End-to-end tests for :func:`sqltui.build` using the headless mode."""

import asyncio

import pytest
from sqlalchemy import JSON, Column, create_engine
from sqlmodel import Field, Relationship, Session, SQLModel
from textual.css.query import NoMatches
from textual.widgets import (
    Button,
    Input,
    ListItem,
    RadioButton,
    SelectionList,
    Switch,
    TextArea,
)

import sqltui.tui
from sqltui import MultiLangStr, build
from sqltui.widget_builder.db import (
    PickFromDb,
    PickFromDbWidget,
    PickManyFromDbWidget,
    _instance_key,
)
from sqltui.widget_builder.fields import FieldsInputWidget
from sqltui.widget_builder.multi_lang_str import (
    LoadFromDir,
    LoadFromDirWidget,
    MultiLangText,
)
from sqltui.widget_builder.relationship import RelationshipManyWidget
from sqltui.widget_builder.selector import WidgetSelector


class Item(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(default='n/a')
    quantity: int = Field(default=1, ge=0)
    public: bool = Field(default=False)


class Tag(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    text: str = Field(default='ok', min_length=1)


# RelBox must be defined before RelNote: SQLModel cannot resolve a bare
# ``RelBox | None`` forward reference, but ``list[RelNote]`` inside RelBox works.
class RelBox(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    title: str = Field(default='box')
    notes: list[RelNote] = Relationship(back_populates='box')


class RelNote(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    label: str = Field(default='note')
    box_id: int | None = Field(default=None, foreign_key='relbox.id')
    box: RelBox | None = Relationship(back_populates='notes')


class Product(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    desc: MultiLangStr = Field(sa_column=Column(MultiLangStr.as_mutable(JSON)))


# ------------------------------------------------------------------- basics

def _header(widget) -> str:
    """Text of the first form header in ``widget`` (an app or a sub-form)."""
    return str(widget.query('.form-title').first().render())


def test_build_class_returns_new_instance_with_defaults():
    result = build(Item, headless=True)
    assert isinstance(result, Item)
    assert result.id is None
    assert result.name == 'n/a'
    assert result.quantity == 1
    assert result.public is False


def test_build_instance_writes_values_back():
    item = Item(name='bolt', quantity=7)
    result = build(item, headless=True)
    assert result is item
    assert result.name == 'bolt'
    assert result.quantity == 7


def test_cancel_returns_none():
    async def on_ready(pilot):
        await pilot.click('#fields_cancel_btn')

    assert build(Item, headless=True, on_ready=on_ready) is None


def test_form_header_says_new_for_a_class_and_edit_for_an_instance():
    headers: list[str] = []

    async def on_ready(pilot):
        headers.append(_header(pilot.app))

    build(Item, headless=True, on_ready=on_ready)
    assert headers == ['New Item']

    item = Item(name='bolt')
    build(item, headless=True, on_ready=on_ready)
    assert headers[1].startswith('Edit Item: ')
    assert 'bolt' in headers[1]


def test_form_header_is_overridable_and_can_be_hidden():
    headers: list = []

    async def on_ready(pilot):
        try:
            headers.append(_header(pilot.app))
        except NoMatches:
            headers.append(None)

    build(Item, headless=True, on_ready=on_ready, title='Pick a replacement')
    build(Item, headless=True, on_ready=on_ready, title='')
    assert headers == ['Pick a replacement', None]


def test_ctrl_q_counts_as_cancel():
    async def on_ready(pilot):
        await pilot.press('ctrl+q')

    assert build(Item, headless=True, on_ready=on_ready) is None


# ------------------------------------------------------ driving the UI headless

def test_on_ready_edits_values():
    async def on_ready(pilot):
        # TextArea has no .value property; .text fires TextArea.Changed
        pilot.app.query_one('#text_input').text = 'edited'
        pilot.app.query_one('#bool_switch', Switch).value = True

    result = build(Item, headless=True, on_ready=on_ready)
    assert result.name == 'edited'
    assert result.public is True
    # untouched fields keep their defaults
    assert result.quantity == 1


def test_invalid_values_do_not_block_a_headless_build():
    async def on_ready(pilot):
        # min_length=1 is violated; the Done button becomes disabled
        pilot.app.query_one('#text_input').text = ''

    tag = Tag()
    result = build(tag, headless=True, on_ready=on_ready)
    # the instance is returned as-is; the caller can inspect field validity
    assert result is tag
    assert result.text == ''


# ------------------------------------------------------- multi-language text

def test_multilang_seeds_default_languages():
    result = build(Product, headless=True)
    assert result.desc == {'en': '', 'de-informal': ''}


def test_multilang_configurable_languages():
    selector = WidgetSelector.default().with_displayer(
        MultiLangText(languages=['fr', 'es']).for_field('desc'),
        append=False,
    )

    async def on_ready(pilot):
        pilot.app.query_one('#text_input_fr').text = 'bonjour'

    result = build(Product, selector, headless=True, on_ready=on_ready)
    assert result.desc == {'fr': 'bonjour', 'es': ''}


def test_multilang_renders_languages_beyond_the_configured_ones():
    product = Product(desc=MultiLangStr({'de': 'hallo'}))
    names: list[str] = []

    async def on_ready(pilot):
        names.extend(area.name for area in pilot.app.query('TextArea'))

    result = build(product, headless=True, on_ready=on_ready)
    # configured languages plus the existing 'de' entry, in configured order
    assert names == ['en', 'de-informal', 'de']
    # untouched languages are not added to the value
    assert result.desc == {'de': 'hallo'}


# ------------------------------------------------------ load texts from a directory

def test_load_from_dir_loads_language_files(tmp_path):
    root = tmp_path / 'texts'
    welcome = root / 'welcome'
    welcome.mkdir(parents=True)
    # the file name without extension is the language, the content the text;
    # trailing newlines/whitespace are stripped
    (welcome / 'en.txt').write_text('hello\n')
    (welcome / 'de-informal.md').write_text('hallo  \n\n')
    # not a text suffix: skipped
    (welcome / 'logo.png').write_bytes(b'\x89PNG\r\n')
    # a second sub-directory, to check the listing and that only the picked
    # one is loaded
    (root / 'error').mkdir()
    (root / 'error' / 'en.txt').write_text('oops\n')
    # files directly in the root are not loaded
    (root / 'loose.txt').write_text('not loaded\n')

    selector = WidgetSelector.default().with_loader(LoadFromDir(root))

    async def on_ready(pilot):
        await pilot.pause()
        await _open_loader(pilot)
        picker = pilot.app.query_one(LoadFromDirWidget)
        # both sub-directories are radio buttons, sorted by name; the heading
        # says where to load from and that the field holds no text yet
        assert [str(rb.label) for rb in picker.query(RadioButton)] == ['error', 'welcome']
        assert _picker_heading(picker) == f'Load from {root} (2 sub-directories) — no value yet'
        # the radio set is focused: vim j moves to the second option (welcome),
        # enter presses it
        await pilot.press('j')
        await pilot.press('enter')

    result = build(Product, selector, headless=True, on_ready=on_ready)
    assert result is not None
    assert result.desc == {'en': 'hello', 'de-informal': 'hallo'}


def test_load_from_dir_replaces_the_existing_value(tmp_path):
    root = tmp_path / 'texts'
    (root / 'welcome').mkdir(parents=True)
    (root / 'welcome' / 'fr.txt').write_text('bonjour\n')
    selector = WidgetSelector.default().with_loader(LoadFromDir(root))
    product = Product(desc=MultiLangStr({'de': 'hallo', 'en': ''}))

    async def on_ready(pilot):
        await pilot.pause()
        await _open_loader(pilot)
        # the heading lists the languages the field actually holds text for
        assert _picker_heading(pilot.app.query_one(LoadFromDirWidget)) \
            == f'Load from {root} (1 sub-directory) — currently: de'
        await pilot.press('enter')

    result = build(product, selector, headless=True, on_ready=on_ready)
    assert result is product
    # the loaded mapping replaced the previous one entirely
    assert result.desc == {'fr': 'bonjour'}


def test_load_from_dir_without_sub_directories_warns_and_closes(tmp_path):
    root = tmp_path / 'texts'
    root.mkdir()
    # only a file, no sub-directory to pick
    (root / 'loose.txt').write_text('not loadable\n')
    selector = WidgetSelector.default().with_loader(LoadFromDir(root))
    product = Product()

    async def on_ready(pilot):
        await pilot.pause()
        await _open_loader(pilot)
        # a root without sub-directories notifies a warning and closes the
        # picker right away, leaving the field's value unchanged
        warnings = [n for n in pilot.app._notifications if n.severity == 'warning']
        assert any('No sub-directories' in n.message for n in warnings)
        await pilot.pause()
        assert len(pilot.app.query(LoadFromDirWidget)) == 0

    result = build(product, selector, headless=True, on_ready=on_ready)
    assert result is product
    # the untouched default seeding is still in place
    assert result.desc == {'en': '', 'de-informal': ''}


def test_load_from_dir_directory_without_text_files_keeps_the_picker_open(tmp_path):
    root = tmp_path / 'texts'
    (root / 'images').mkdir(parents=True)
    (root / 'images' / 'logo.png').write_bytes(b'\x89PNG\r\n')
    selector = WidgetSelector.default().with_loader(LoadFromDir(root))
    product = Product()

    async def on_ready(pilot):
        await pilot.pause()
        await _open_loader(pilot)
        # picking the only sub-directory finds no text files: a warning, and
        # the picker stays open so another directory can be picked
        await pilot.press('enter')
        await pilot.pause()
        warnings = [n for n in pilot.app._notifications if n.severity == 'warning']
        assert any('No text files' in n.message for n in warnings)
        assert len(pilot.app.query(LoadFromDirWidget)) == 1
        # escape closes it with the value unchanged
        await pilot.press('escape')

    result = build(product, selector, headless=True, on_ready=on_ready)
    assert result is product
    assert result.desc == {'en': '', 'de-informal': ''}


def test_load_from_dir_skips_unreadable_files(tmp_path):
    root = tmp_path / 'texts'
    (root / 'welcome').mkdir(parents=True)
    (root / 'welcome' / 'en.txt').write_text('hello\n')
    # invalid UTF-8: skipped with a warning, the rest still loads
    (root / 'welcome' / 'de.txt').write_bytes(b'\xff\xfe\xfd')
    selector = WidgetSelector.default().with_loader(LoadFromDir(root))

    async def on_ready(pilot):
        await pilot.pause()
        await _open_loader(pilot)
        await pilot.press('enter')
        await pilot.pause()
        warnings = [n for n in pilot.app._notifications if n.severity == 'warning']
        assert any('de.txt' in n.message for n in warnings)

    result = build(Product, selector, headless=True, on_ready=on_ready)
    assert result is not None
    assert result.desc == {'en': 'hello'}


# ---------------------------------------------------------------- relationships

def test_relationship_instance_roundtrip():
    box = RelBox(notes=[RelNote(label='keep')])
    result = build(box, headless=True)
    assert result is box
    assert [n.label for n in result.notes] == ['keep']


def test_add_many_relationship_instance_via_ui():
    async def on_ready(pilot):
        await pilot.pause()
        many = pilot.app.query_one(RelationshipManyWidget)
        await pilot.click(many.query_one('.add_btn', Button))
        await pilot.pause()
        # the nested sub-form gets its own Done button; click that one so the
        # new instance is appended before the outer form is submitted
        subform = many.query_one(FieldsInputWidget)
        await pilot.click(subform.query_one('#done_btn', Button))
        await pilot.pause()

    result = build(RelBox, headless=True, on_ready=on_ready)
    assert result is not None
    assert len(result.notes) == 1
    assert result.notes[0].label == 'note'


def test_relationship_sub_form_names_the_related_model():
    async def on_ready(pilot):
        await pilot.pause()
        many = pilot.app.query_one(RelationshipManyWidget)
        await pilot.click(many.query_one('.add_btn', Button))
        await pilot.pause()
        subform = many.query_one(FieldsInputWidget)
        assert _header(subform) == 'New RelNote'
        # the outer form keeps its own header
        assert _header(pilot.app) == 'New RelBox'
        await pilot.click(subform.query_one('#done_btn', Button))
        await pilot.pause()

    result = build(RelBox, headless=True, on_ready=on_ready)
    assert [note.label for note in result.notes] == ['note']


def test_many_relationship_focus_moves():
    async def on_ready(pilot):
        await pilot.pause()
        many = pilot.app.query_one(RelationshipManyWidget)
        # the list of instances is not a tab stop
        assert not many.query_one('ListView').can_focus
        # clicking Add focuses the first input of the new sub-form
        await pilot.click(many.query_one('.add_btn', Button))
        await pilot.pause()
        subform = many.query_one(FieldsInputWidget)
        focused = pilot.app.screen.focused
        assert focused is not None and subform in focused.ancestors_with_self
        assert isinstance(focused, (Input, TextArea))
        # pressing Done inside the sub-form focuses the Add button again
        await pilot.click(subform.query_one('#done_btn', Button))
        await pilot.pause()
        assert pilot.app.screen.focused.has_class('add_btn')

    result = build(RelBox, headless=True, on_ready=on_ready)
    assert len(result.notes) == 1


# --------------------------------------------------------------- pick from db

def _db_session() -> Session:
    engine = create_engine('sqlite://')
    SQLModel.metadata.create_all(engine)
    return Session(engine)


async def _open_loader(pilot):
    # the loader button sits below the field's widget, which can be taller
    # than the headless screen: scroll it into view before clicking
    load_btn = pilot.app.query_one('.load-btn', Button)
    load_btn.scroll_visible(animate=False)
    await pilot.pause()
    await pilot.click(load_btn)
    await pilot.pause()


def test_pick_from_db_selects_instance():
    with _db_session() as session:
        box = RelBox(title='stored box')
        session.add(box)
        session.commit()
        selector = WidgetSelector.default().with_loader(PickFromDb(session, RelBox))

        async def on_ready(pilot):
            await pilot.pause()
            await _open_loader(pilot)
            # the picker replaced the sub-form and lists the stored instance;
            # the list is focused, so enter selects the highlighted entry
            picker = pilot.app.query_one(PickFromDbWidget)
            assert len(picker.query(ListItem)) == 1
            await pilot.press('enter')

        result = build(RelNote, selector, headless=True, on_ready=on_ready)
        assert result is not None
        assert result.box is box


def test_pick_from_db_empty_table_warns_and_closes():
    with _db_session() as session:
        selector = WidgetSelector.default().with_loader(PickFromDb(session, RelBox))
        note = RelNote(label='keep me')

        async def on_ready(pilot):
            await pilot.pause()
            await _open_loader(pilot)
            # an empty table notifies a warning and closes the picker right
            # away, leaving the field's value unchanged (run_test suppresses
            # the toast display, but notifications are still recorded)
            warnings = [n for n in pilot.app._notifications if n.severity == 'warning']
            assert any('RelBox' in n.message for n in warnings)
            assert len(pilot.app.query(PickFromDbWidget)) == 0

        result = build(note, selector, headless=True, on_ready=on_ready)
        assert result is note
        assert note.box is None


def test_pick_many_from_db_appends_instances():
    with _db_session() as session:
        first = RelNote(label='first')
        second = RelNote(label='second')
        session.add_all([first, second])
        session.commit()
        selector = WidgetSelector.default().with_loader(PickFromDb(session, RelNote))

        async def on_ready(pilot):
            await pilot.pause()
            await _open_loader(pilot)
            picker = pilot.app.query_one(PickManyFromDbWidget)
            # the selection list is focused on mount and highlights the first
            # entry (OptionList's init), so space toggles it right away
            assert pilot.app.screen.focused is picker.query_one(SelectionList)
            await pilot.press('space')
            await pilot.press('down')
            await pilot.press('space')
            add_btn = picker.query_one('#add_btn', Button)
            add_btn.scroll_visible(animate=False)
            await pilot.pause()
            await pilot.click(add_btn)

        result = build(RelBox, selector, headless=True, on_ready=on_ready)
        assert result is not None
        # Add appended both picked instances, in list order
        assert [n.label for n in result.notes] == ['first', 'second']


def test_pick_many_from_db_existing_members_locked():
    with _db_session() as session:
        existing = RelNote(label='existing')
        other = RelNote(label='other')
        box = RelBox(title='has one note')
        session.add_all([existing, other, box])
        box.notes.append(existing)
        session.commit()
        selector = WidgetSelector.default().with_loader(PickFromDb(session, RelNote))

        async def on_ready(pilot):
            await pilot.pause()
            await _open_loader(pilot)
            picker = pilot.app.query_one(PickManyFromDbWidget)
            selection_list = picker.query_one(SelectionList)
            # the instance the box already holds shows pre-checked and
            # disabled, the other one is pickable
            assert _instance_key(existing) in selection_list.selected
            options = {option.value: option for option in selection_list.options}
            assert options[_instance_key(existing)].disabled
            assert not options[_instance_key(other)].disabled
            # the highlight sits on the first enabled option (the disabled
            # member is skipped), so space toggles the pickable one
            assert selection_list.highlighted == 1
            await pilot.press('space')
            add_btn = picker.query_one('#add_btn', Button)
            add_btn.scroll_visible(animate=False)
            await pilot.pause()
            await pilot.click(add_btn)

        result = build(box, selector, headless=True, on_ready=on_ready)
        assert result is box
        # the member was not duplicated, the new instance was appended
        assert [n.label for n in box.notes] == ['existing', 'other']


def _picker_heading(widget) -> str:
    """Text of the heading line above a pick list."""
    return str(widget.query('.pick-title').first().render())


def test_pick_from_db_heading_names_the_model_and_the_current_value():
    with _db_session() as session:
        box = RelBox(title='stored box')
        note = RelNote(label='has a box', box=box)
        # both in the session: a half-attached relationship would warn on the
        # picker's query
        session.add_all([box, note])
        session.commit()
        selector = WidgetSelector.default().with_loader(PickFromDb(session, RelBox))

        async def on_ready(pilot):
            await pilot.pause()
            await _open_loader(pilot)
            assert _picker_heading(pilot.app.query_one(PickFromDbWidget)) == 'Pick RelBox (1 stored) — no value yet'
            # escape rather than picking: assigning the box would leave a
            # transient instance hanging off the stored one
            await pilot.press('escape')

        build(RelNote, selector, headless=True, on_ready=on_ready)

        # with a value in the field, the heading shows what would be replaced
        async def on_ready_with_value(pilot):
            await pilot.pause()
            await _open_loader(pilot)
            heading = _picker_heading(pilot.app.query_one(PickFromDbWidget))
            assert heading.startswith('Pick RelBox (1 stored) — currently "')
            assert 'stored box' in heading

        build(note, selector, headless=True, on_ready=on_ready_with_value)


def test_pick_many_from_db_heading_counts_the_members():
    with _db_session() as session:
        existing = RelNote(label='existing')
        other = RelNote(label='other')
        box = RelBox(title='has one note')
        session.add_all([existing, other, box])
        box.notes.append(existing)
        session.commit()
        selector = WidgetSelector.default().with_loader(PickFromDb(session, RelNote))

        async def on_ready(pilot):
            await pilot.pause()
            await _open_loader(pilot)
            assert _picker_heading(pilot.app.query_one(PickManyFromDbWidget)) == \
                'Add RelNote (2 stored) — 1 already selected'
            await pilot.press('escape')

        build(box, selector, headless=True, on_ready=on_ready)

        async def on_ready_without_members(pilot):
            await pilot.pause()
            await _open_loader(pilot)
            assert _picker_heading(pilot.app.query_one(PickManyFromDbWidget)) == 'Add RelNote (2 stored)'
            await pilot.press('escape')

        build(RelBox(title='no notes'), selector, headless=True, on_ready=on_ready_without_members)


def test_pick_many_from_db_cancel_keeps_value():
    with _db_session() as session:
        note = RelNote(label='only')
        session.add(note)
        session.commit()
        box = RelBox(title='cancel me')
        selector = WidgetSelector.default().with_loader(PickFromDb(session, RelNote))

        async def on_ready(pilot):
            await pilot.pause()
            await _open_loader(pilot)
            picker = pilot.app.query_one(PickManyFromDbWidget)
            # cancel instead of Add: the toggle is discarded
            await pilot.press('space')
            cancel_btn = picker.query_one('#cancel_btn', Button)
            cancel_btn.scroll_visible(animate=False)
            await pilot.pause()
            await pilot.click(cancel_btn)

        result = build(box, selector, headless=True, on_ready=on_ready)
        assert result is box
        assert box.notes == []


def test_pick_many_from_db_empty_table_warns_and_closes():
    with _db_session() as session:
        selector = WidgetSelector.default().with_loader(PickFromDb(session, RelNote))
        box = RelBox(title='empty picker')

        async def on_ready(pilot):
            await pilot.pause()
            await _open_loader(pilot)
            warnings = [n for n in pilot.app._notifications if n.severity == 'warning']
            assert any('RelNote' in n.message for n in warnings)
            assert len(pilot.app.query(PickManyFromDbWidget)) == 0

        result = build(box, selector, headless=True, on_ready=on_ready)
        assert result is box
        assert box.notes == []


# ------------------------------------------------------------------- headless

def test_on_ready_requires_headless_mode():
    async def on_ready(pilot):
        pass

    with pytest.raises(ValueError, match='headless'):
        build(Item, headless=False, on_ready=on_ready)


def test_build_inside_a_running_event_loop():
    async def run():
        return build(Item, headless=True)

    result = asyncio.run(run())
    assert isinstance(result, Item)
    assert result.name == 'n/a'


def test_env_headless(monkeypatch):
    monkeypatch.setenv('SQLTUI_HEADLESS', '1')
    assert isinstance(build(Item), Item)


@pytest.mark.parametrize('value,expected', [
    ('1', True),
    ('true', True),
    ('yes', True),
    ('0', False),
    ('false', False),
    ('no', False),
    ('', False),
])
def test_env_headless_parsing(monkeypatch, value, expected):
    monkeypatch.setenv('SQLTUI_HEADLESS', value)
    assert sqltui.tui._env_headless() is expected