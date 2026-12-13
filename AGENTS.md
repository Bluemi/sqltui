# AGENTS.md

`sqltui` is a small (~1.2k LOC) Python library that builds Textual TUI forms from SQLModel models. Public API: `sqltui.build(ModelClassOrInstance, selector=None) -> T` (defined in `src/sqltui/tui.py`).

## Toolchain

- Python 3.14 (`.python-version`, `requires-python >= 3.14`), managed with **uv** (`uv.lock`, `uv_build` backend). Use `uv sync` / `uv run ...`; the venv is `.venv`.
- No CI, no lint/test config in `pyproject.toml` (a `.ruff_cache` exists, so ruff is run ad hoc, unconfigured). Do not invent lint/test commands.

## Running things

- `./run.sh` → runs the interactive demo via `uv run sqltui` (needs a TTY; it launches a Textual app).
- `./run.sh t` → runs pytest; the `dev` dependency group in `pyproject.toml` provides pytest, tests live in `tests/` (`test_model.py` field introspection/constraints, `test_builders.py` widget selection, `test_dates.py` `weekly()`/validators, `test_tui.py` headless end-to-end `build()` runs driven via `on_ready(pilot)`).
- The `sqltui` console script (`[project.scripts] sqltui = "sqltui:main"`) runs the interactive demo from `src/sqltui/demo.py`; `__init__.py` exposes `main` as a lazy wrapper around `sqltui.demo.main`.
- `database.db` is gitignored; nothing references it anymore (it was used by the removed `tests/main.py` demo).

## Architecture

- `src/sqltui/` single package. Flow: `build()` → `model.get_class_fields()` introspects SQLModel fields → `tui.FieldInputApp` (Textual `App`) renders one `DisplayFieldWidget` per field → results are written back onto the instance (or a new instance is constructed).
- Models are plain SQLModel classes (no `TuiModel` base); the module-level `model.get_class_fields()` accepts a class or an instance. Primary keys and foreign-key columns are skipped during field collection; relationships become `SINGLE`/`MANY` `TuiFieldInfo` entries via SQLAlchemy `inspect(cls).relationships`. Models should optionally implement `__str__()`, used to display related instances in relationship widgets.
- Widget choice goes through `WidgetSelector` (`widget_builder/selector.py`): first builder whose `can_load()` matches wins. `with_displayer`/`with_loader` accept `append=False` to take priority. Register new builders in `WidgetSelector.default()`.
- Form-wide CSS lives in `FieldsInputWidget.DEFAULT_CSS` (`widget_builder/fields.py`): outer padding, one-line gaps between `DisplayFieldWidget`s, the Cancel/Done action bar spacing, and the three-state input border colors (`field-untouched`/`field-valid`/`field-invalid`, driven by `InputBorderMixin`). `FieldsInputWidget` is a `VerticalScroll`, so the form scrolls on short terminals; per-widget `DEFAULT_CSS` blocks are global in Textual, so scope any rule that must not apply to nested sub-forms with a descendant selector (see `relationship.py`).
- New field/widget types live in `widget_builder/<type>.py` as a `WidgetBuilder` subclass (`name`, `can_load`, `build_widget`). `can_load_type()` handles `X | Y` unions; `.for_field(name)` restricts a builder to specific fields.
- `MultiLangStr` is a `MutableDict` subclass with a custom pydantic core schema. DB columns of this type need `Field(sa_column=Column(MultiLangStr.as_mutable(JSON)))` — see `src/sqltui/demo.py` for the working example.

## Gotchas

- Interactive `build()` blocks until the user presses "Done"/"Cancel". `build(headless=True)` (or `SQLTUI_HEADLESS=1`) runs it without a terminal via `run_test`, with an optional `on_ready(pilot)` coroutine to drive the UI; invalid values don't block the headless build.
- Relationship editing (`widget_builder/relationship.py`) was recently reworked and is the least stable area; check git log before changing it.
