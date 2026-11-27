# teplo

Local-first heating and load controller that runs on a home router.
Before changing control logic, device drivers, persistence or failure handling, read [`docs/design.md`](docs/design.md); update it in the same change when behaviour changes.

## Invariants

- **Offline runtime.** Devices are reached over the LAN; the internet only carries Telegram alerts and commands, and NTP; the panel stays the full offline control path.
- **Router target.** Production is one Python 3.13 process on an Entware router (aarch64, ~600 MB free RAM, USB flash). Dependencies are pure Python or provided by Entware (`python3-cryptography`). Writes to flash are batched.
- **Public repository.** Secrets (device addresses, device ids, local keys, tokens, passwords) live only in the router's secrets file, and the office PC's broker password in `pc_presence.toml` beside its script; code and migrations reference devices by slug.
- **Configuration is data.** Schedules, tariffs, thresholds and priorities come from the database, seeded by `sites/<name>` data migrations and edited in the panel.
- **Dry-run first.** A new control path ships behind dry-run and journals the commands it would send.
- **Device safety.** Monitor-only loads expose no switching operation, and the database refuses a monitor-only device with a commanding driver. A thermostat gets at most one state change per zone per 30 minutes: every live thermostat write takes the zone's write gate, and only a live shed of load management overrides it, switching the thermostat off at once and stamping the write. A fast heat source gets at most one change per its `min_write_minutes` through a write gate of its own, which only a live shed overrides the same way (`docs/design.md`, sections 4 and 7).

## Architecture

Lightweight DDD in the altyn-backend style: Django models are the persistent entities, use cases orchestrate, pure domain policies decide.

```
app/
  settings/              base.py (os.getenv), settings.py (production: requires DJANGO_SECRET_KEY), test_settings.py, urls.py, asgi.py
  apps/
    core/                shared kernel: BaseUseCase, DomainError, DomainEvent, runtime
    <context>/
      domain/            pure policies, value objects, ports (Protocol), errors
      usecases/          <verb>_<noun>.py: <Verb><Noun>UseCase, <Verb><Noun>InputDTO, <Verb><Noun>OutputDTO
      models/            one Django model per file
      repositories/      concrete ORM repositories
      services/          stateful helpers: state store, registries
      drivers/           device protocol drivers (devices context)
      views/             panel views and api/v1 views, one view per file
      serializers/       api/v1 serializers
      management/commands/
      migrations/
      factories.py
  sites/<name>/          site app: data migrations describing one house
esphome/                 ESPHome device configurations
deploy/                  router install and deploy scripts
scripts/                 workstation tooling; pc_presence.py runs on the office PC under Python 3.12, standard library only
```

Contexts: `core`, `house`, `devices`, `climate`, `presence`, `power`, `tariffs`, `telemetry`, `notifications`, `system`, `panel`.

- **Use cases** extend `BaseUseCase[TInput, TOutput]`: the public `execute(input_dto)` handles logging, `DomainError` and event dispatch, the subclass implements `_execute`. Views, management commands and runtime loops only call use cases.
- **Use cases are synchronous**; the asyncio runtime runs each periodic job in a worker thread (`asyncio.to_thread`), so jobs run concurrently: shared in-memory state takes a lock and a driver serializes calls to its device.
- **Domain policies** (`climate/domain`, `presence/domain`, `power/domain`, `tariffs/domain`) are pure: value objects in, decisions out, no imports from Django, drivers or the network. AST architecture tests enforce the boundaries.
- **Devices** are reached through capability ports declared as `Protocol` in `devices/domain/capabilities.py` (`FloorThermostat`, the read-only `MeteredPlug` and `SwitchablePlug` that extends it, `TemperatureSensor`, `PhaseMeter`, `PresenceSensor`, the read-only `ClimateUnit` and `ControllableClimateUnit` that extends it, `EvCharger`). A new device type is a driver implementing a port; an unsupported one is a stub driver raising `DriverNotImplementedError`.
- **Domain events** (`DomainEvent`) are collected by the use case and dispatched in-process after success to `@domain_event_handler` handlers: journal, Telegram.
- **Errors** subclass `DomainError(detail, error_code=...)`.
- **Read to change.** The settings use cases read, check and write inside one `Transaction` (`core/domain/ports.py`) and read through the repository's `*_for_update` method, which takes SQLite's write lock before it reads, so two saves at once run one after the other.
- **DTOs and value objects** are frozen dataclasses and `StrEnum`s, which keeps the router install free of compiled wheels.

Use case shape:

```python
class ShedPhaseLoadsUseCase(BaseUseCase[ShedPhaseLoadsInputDTO, ShedPhaseLoadsOutputDTO]):
    def __init__(self, loads: LoadRepository, switcher: LoadSwitcher) -> None:
        super().__init__()
        self._loads = loads
        self._switcher = switcher

    @classmethod
    def init(cls) -> 'ShedPhaseLoadsUseCase':
        return cls(loads=LoadRepository(), switcher=LoadSwitcher.init())

    def _execute(self, input_dto: ShedPhaseLoadsInputDTO) -> ShedPhaseLoadsOutputDTO:
        ...
```

Where teplo deliberately differs from altyn-backend: tests sit next to the module, constructors only assign and defaults come from `init()`, one view per file, unit tests use stubs instead of patching.

## Code style

- Single quotes, absolute imports, imports at module top (a local import only to break a cycle).
- Built-in generics (`list[int]`, `dict[str, Zone]`); every signature is annotated.
- Code explains itself; write a comment or docstring only for what the code cannot say.
- Private attributes and methods by default (`_name`); expose reads through properties.
- Constructors only assign; construction logic lives in an `init` classmethod.
- Catch specific exceptions; let the rest propagate.
- A blank line follows `return` or `raise` when more code follows in the block.
- Long calls and literals put one argument per line with a trailing comma; logging is structlog with snake_case event names:

```python
logger.info(
    'zone_shed',
    zone=zone.slug,
    phase=phase.name,
    current=str(current),
)
```

- SOLID: small classes with one reason to change, dependencies injected through constructors.

## Tests

- pytest functions named `test_<what>_<scenario>` in `<module>_tests.py` next to the tested module, laid out Arrange / Act / Assert.
- All preparation lives in typed fixtures. A fixture passed into a test is named `f_<name>`, or `m_<name>` when it is a mock; objects built inside a test have plain names. Shared fixtures live in `conftest.py` at `app/` and per app.
- Stubs over mocks: implement the port in a stub and pass it through the constructor. View tests use mocks only, patched by import path string (`mock.patch('apps.panel.views...')`; `app/` is the import root); `monkeypatch.setattr` and `patch.object` stay unused.
- ORM tests declare `pytestmark = pytest.mark.django_db`; time is frozen with freezegun; API tests compare the whole `response.json()`.
- `scripts/pc_presence_tests.py` imports only the standard library, pytest and the script, as CI runs it again under Python 3.12 with pytest alone.
- Django models come from factory_boy factories that declare only the fields tests use:

```python
class ZoneFactory(factory.django.DjangoModelFactory):
    slug = factory.Sequence(lambda n: f'zone_{n}')
    name = factory.Sequence(lambda n: f'Zone {n}')

    class Meta:
        model = ZoneModel
```

## Running code

- Application code runs in Docker: `docker compose run --rm app <command>`.
- Tests run in CI (GitHub Actions) on every push. Locally pytest in Docker freezes the owner's WSL, so run tests locally only when the owner asks, narrowly: `docker compose run --rm app pytest -p no:xdist <path>`.

## Workflow

- Talk to the owner in Russian; code, docs and commit messages are in English.
- Commit and push only when the owner asks.
- Deploying to the router or touching `deploy/`: read [`docs/deploy.md`](docs/deploy.md) first.
