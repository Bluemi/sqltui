# AGENTS.md

`sqltui` is a small (~1.4k LOC) Python library that builds Textual TUI forms from SQLModel models. Public API: `sqltui.build(ModelClassOrInstance, selector=None) -> T` (defined in `src/sqltui/tui.py`) and `sqltui.main_menu.main_menu(session, model_options=None) -> None` (defined in `src/sqltui/main_menu.py`) for a menu over several models.

## Toolchain

- Python 3.14 (`.python-version`, `requires-python >= 3.14`), managed with **uv** (`uv.lock`, `uv_build` backend). Use `uv sync` / `uv run ...`; the venv is `.venv`.
- No CI, no lint/test config in `pyproject.toml` (a `.ruff_cache` exists, so ruff is run ad hoc, unconfigured). Do not invent lint/test commands.

## Running things

- `./run.sh` → runs the interactive demo via `uv run sqltui` (needs a TTY; it launches a Textual app).
- `./run.sh rm` → runs the main-menu demo via `uv run sqltui-menu` (`src/sqltui/menu_demo.py`), backed by the SQLite file `database.db`.
- `./run.sh t` → runs pytest; the `dev` dependency group in `pyproject.toml` provides pytest, tests live in `tests/` (`test_model.py` field introspection/constraints, `test_builders.py` widget selection, `test_dates.py` `weekly()`/validators, `test_tui.py` headless end-to-end `build()` runs driven via `on_ready(pilot)`).
- The `sqltui` console script (`[project.scripts] sqltui = "sqltui:main"`) runs the interactive demo from `src/sqltui/demo.py`; `__init__.py` exposes `main` as a lazy wrapper around `sqltui.demo.main`. The `sqltui-menu` console script runs `sqltui.menu_demo.main`.
- `database.db` is gitignored; it's the SQLite file used by the `menu_demo.py` main-menu demo (tables are created via `SQLModel.metadata.create_all`).

## Release

- Semver: breaking changes → major, features → minor, fixes → patch. The version lives only in `pyproject.toml` (no CHANGELOG file).
- Procedure (as done for 1.0.0 and 2.0.0), with `./run.sh t` and `uvx ruff check src tests` green first:
  1. Bump `version` in `pyproject.toml`.
  2. `uv lock` — refreshes the `sqltui` entry in `uv.lock`.
  3. Commit both: `prepare release X.Y.Z` (lowercase imperative, like every other commit).
  4. Tag: `git tag vX.Y.Z` — lightweight (no `-a`), matching `v1.0.0`.
  5. `uv build` → `dist/sqltui-X.Y.Z.tar.gz` + `dist/sqltui-X.Y.Z-py3-none-any.whl` (`dist/` self-ignores via `dist/.gitignore`; old artifacts stay).
  6. Push: `git push origin main && git push origin vX.Y.Z` (the remote tracks both; there is no CI).
- PyPI publishing is not automated: upload manually from `dist/` (e.g. `uv publish dist/sqltui-X.Y.Z*` or twine) with credentials.

## Architecture

- `src/sqltui/` single package. Flow: `build()` → `model.get_class_fields()` introspects SQLModel fields → `tui.FieldInputApp` (Textual `App`) renders one `DisplayFieldWidget` per field → results are written back onto the instance (or a new instance is constructed).
- Every form has a one-line header: a `Static` with class `form-title`, first in `FieldsInputWidget.compose()` (hidden when the title is empty/`None`). `build()`'s `title` argument defaults to `tui._form_title()`: `New <Model>` for a class, `Edit <Model>: <describe_instance(instance)>` for an instance; `relationship.py` sub-forms pass `New <Related>` themselves. `model.describe_instance()` (shared with `main_menu`) is the one-line `str()` used for it — whitespace collapsed, truncated to 48 chars with `…`.
- Models are plain SQLModel classes (no `TuiModel` base); the module-level `model.get_class_fields()` accepts a class or an instance. Primary keys and foreign-key columns are skipped during field collection; relationships become `SINGLE`/`MANY` `TuiFieldInfo` entries via SQLAlchemy `inspect(cls).relationships`. Models should optionally implement `__str__()`, used to display related instances in relationship widgets.
- Widget choice goes through `WidgetSelector` (`widget_builder/selector.py`): first builder whose `can_load()` matches wins. `with_displayer`/`with_loader` accept `append=False` to take priority. Register new builders in `WidgetSelector.default()`.
- Form-wide CSS lives in `FieldsInputWidget.DEFAULT_CSS` (`widget_builder/fields.py`): outer padding, the bold one-line `> .form-title` header, one-line gaps between `DisplayFieldWidget`s, the Cancel/Done action bar spacing, and the three-state input border colors (`field-untouched`/`field-valid`/`field-invalid`, driven by `InputBorderMixin`). `FieldsInputWidget` is a `VerticalScroll`, so the form scrolls on short terminals; per-widget `DEFAULT_CSS` blocks are global in Textual, so scope any rule that must not apply to nested sub-forms with a descendant selector (see `relationship.py`).
- New field/widget types live in `widget_builder/<type>.py` as a `WidgetBuilder` subclass (`name`, `can_load`, `build_widget`). `can_load_type()` handles `X | Y` unions; `.for_field(name)` restricts a builder to specific fields.
- `PickFromDb(session, model)` (`widget_builder/db.py`) is a ready-made field loader for relationship fields of `model` (`X | None` unions included): SINGLE → `ListView` single pick assigning the chosen instance; MANY → `SelectionList` multi-select whose **Add** appends the picked instances (`current_value.extend`), with existing members (matched by primary key, identity fallback) pre-checked and disabled. Empty table → warning notification, picker closes with the value unchanged. Register via `with_loader()`; not part of `WidgetSelector.default()` (it needs a session). Note: `SelectionList` tracks values in dicts, so SQLModel instances can't be selection values — the picker selects `_instance_key()` results and maps them back.
- `MultiLangStr` is a `MutableDict` subclass with a custom pydantic core schema. DB columns of this type need `Field(sa_column=Column(MultiLangStr.as_mutable(JSON)))` — see `src/sqltui/demo.py` for the working example.
- `main_menu.py`: `main_menu()` loops small synchronous Textual apps — model menu → class actions → instance actions. Every menu is a fresh `ChoiceApp` (one `RadioButton` per option plus a Cancel radio; `MenuRadioSet` adds vim `j`/`k` on top of `RadioSet`'s arrows/enter, bindings merge across the MRO). `ModelOption` splits `actions` into class actions (first parameter annotated `type[T]`, detected by `_is_class_action()`) and instance actions; the defaults are `edit`/`delete`/`create_new`/`load_from_db` (`edit` opens the instance's form; `delete` removes it from the db and returns `None`; `load_from_db` returns the picked instance as-is, no auto-edit; `edit`/`create_new` auto-save what the form returned via `_save()`, so there is no separate save action, and a cancelled form commits nothing). An action returning an instance or list opens the instance-action menu again (for lists the action runs on every instance and non-`None` results are collected); `None` goes back to the model menu; cancel at the model menu quits, cancel elsewhere resets to model choice. The instance-action menu title names its target: `str()` via `model.describe_instance()` (whitespace collapsed to one line, truncated to 48 chars with `…`) for a single instance, `(N instances)` for a list. `edit`/`create_new` are bound in `ModelOption._default_actions()`: they build with `option.widget_selector` (read at call time) augmented by `_selector_with_auto_pickers()` — a `PickFromDb` for every mapped SQLModel class without one already registered (manual loaders keep priority, no duplicates; the option's selector itself is never mutated).

## Gotchas

- Interactive `build()` blocks until the user presses "Done"/"Cancel". `build(headless=True)` (or `SQLTUI_HEADLESS=1`) runs it without a terminal via `run_test`, with an optional `on_ready(pilot)` coroutine to drive the UI; invalid values don't block the headless build.
- Relationship editing (`widget_builder/relationship.py`) was recently reworked and is the least stable area; check git log before changing it.
- `main_menu()` actions are plain sync callables (no coroutines). Datetimes rendered by the date/time widgets always come back timezone-aware (`dates._parse_datetime` keeps the field's previous tz, else falls back to local), so anything that has been through `build()` — i.e. every instance in the `main_menu` flow — commits cleanly to SQLite. Naive datetimes only arise from instances built directly in Python, bypassing the form.
