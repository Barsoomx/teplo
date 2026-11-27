from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from apps.climate.domain.heat_sources import FireplaceRecord
from apps.climate.domain.peak_hold import PeakHold
from apps.climate.domain.room_intent import IntentReason, RoomIntent
from apps.climate.domain.zone_intent import ForcedTarget
from apps.climate.factories import (
    ClimateSettingsFactory,
    ComfortPeriodFactory,
    HeatSourceFactory,
    RoomClimateFactory,
    ZoneFactory,
)
from apps.climate.repositories.climate_settings import ClimateSettingsRepository
from apps.climate.repositories.heat_source import HeatSourceRepository
from apps.climate.repositories.room_climate import RoomClimateRepository
from apps.climate.services.control_book import ControlBook
from apps.climate.services.room_intents import RoomIntentReader
from apps.climate.stubs import OccupancyStoreStub
from apps.house.factories import FloorFactory, RoomFactory
from apps.presence.domain.occupancy import Occupancy
from apps.tariffs.factories import TariffPeakFactory, TariffScheduleFactory
from apps.tariffs.repositories.tariff_schedule import TariffScheduleRepository

pytestmark = pytest.mark.django_db

MOSCOW = ZoneInfo('Europe/Moscow')
NIGHT = datetime(2026, 11, 3, 22, 0, tzinfo=UTC)
LOCAL_MIDNIGHT = datetime(2026, 11, 4, 21, 0, tzinfo=UTC)
GUESTS_LEAVE = datetime(2026, 11, 4, 14, 0, tzinfo=MOSCOW)
FIREPLACE_OUT = NIGHT + timedelta(hours=3)


@pytest.fixture
def book() -> ControlBook:
    return ControlBook()


@pytest.fixture
def f_reader(book: ControlBook, request: pytest.FixtureRequest) -> RoomIntentReader:
    ground = FloorFactory.create(level=1)
    upstairs = FloorFactory.create(level=2)
    open_space = RoomClimateFactory.create(
        room=RoomFactory.create(slug='open-space', name='Гостиная, кухня и прихожая', floor=ground),
        guest_room=True,
    )
    ComfortPeriodFactory.create_batch(7, zone=None, room_climate=open_space, start=time(6, 30), end=time(23, 30))
    RoomClimateFactory.create(
        room=RoomFactory.create(slug='bedroom', floor=upstairs, position=1),
        comfort_target=Decimal('20.5'),
        backup_zone=ZoneFactory.create(slug='bathroom-2f'),
        backup_live=True,
    )
    RoomClimateFactory.create(
        room=RoomFactory.create(slug='office', floor=upstairs, position=2),
        setback_target=Decimal('19.0'),
        backup_zone=ZoneFactory.create(slug='bathroom-1f'),
        backup_below=Decimal('18.0'),
        follows_occupancy=True,
    )
    ClimateSettingsFactory.create(guests_until=GUESTS_LEAVE)
    HeatSourceFactory.create(
        slug='fireplace',
        name='Камин',
        room=open_space.room,
        lit_until=FIREPLACE_OUT,
    )
    return RoomIntentReader(
        rooms=RoomClimateRepository(),
        guests=ClimateSettingsRepository(),
        fireplaces=HeatSourceRepository(),
        gates=ClimateSettingsRepository(),
        book=book,
        occupancy=OccupancyStoreStub(occupancy=getattr(request, 'param', {})),
        peaks=TariffScheduleRepository(),
    )


@pytest.fixture
def f_backups(request: pytest.FixtureRequest, book: ControlBook) -> ControlBook:
    for room, active in request.param.items():
        book.remember_backup(room, active)
    return book


def test_read_resolves_every_room_with_the_stored_guests(f_reader: RoomIntentReader) -> None:
    intents = f_reader.read(NIGHT, clock_trusted=True)

    assert ([room.slug for room in intents.rooms], dict(intents.by_room)) == (
        ['open-space', 'bedroom', 'office'],
        {
            'open-space': RoomIntent(
                room='open-space',
                reason=IntentReason.GUESTS,
                target=Decimal('22.0'),
                until=GUESTS_LEAVE,
                forced=(ForcedTarget(target=Decimal('22.0'), beneath=Decimal('19.5')),),
            ),
            'bedroom': RoomIntent(
                room='bedroom',
                reason=IntentReason.SETBACK,
                target=Decimal('19.5'),
                until=None,
                forced=(),
            ),
            'office': RoomIntent(
                room='office',
                reason=IntentReason.SETBACK,
                target=Decimal('19.0'),
                until=None,
                forced=(),
            ),
        },
    )


@pytest.mark.parametrize('f_reader', [{'office': Occupancy.VACANT, 'bedroom': Occupancy.OCCUPIED}], indirect=True)
def test_read_resolves_the_rooms_by_the_occupancy_the_tracker_keeps(f_reader: RoomIntentReader) -> None:
    intents = f_reader.read(NIGHT, clock_trusted=True)

    assert (dict(intents.occupancy), intents.of('office'), intents.would_be_of('bedroom')) == (
        {'office': Occupancy.VACANT, 'bedroom': Occupancy.OCCUPIED},
        RoomIntent(room='office', reason=IntentReason.VACANT, target=Decimal('19.0'), until=None, forced=()),
        RoomIntent(room='bedroom', reason=IntentReason.OCCUPIED, target=Decimal('20.5'), until=None, forced=()),
    )


def test_read_takes_the_comfort_windows_in_house_time(f_reader: RoomIntentReader) -> None:
    intents = f_reader.read(LOCAL_MIDNIGHT, clock_trusted=True)

    assert intents.of('open-space') == RoomIntent(
        room='open-space',
        reason=IntentReason.SETBACK,
        target=Decimal('19.5'),
        until=datetime(2026, 11, 5, 6, 30, tzinfo=MOSCOW),
        forced=(),
    )


def test_read_on_an_untrusted_clock_holds_comfort_everywhere(f_reader: RoomIntentReader) -> None:
    intents = f_reader.read(NIGHT, clock_trusted=False)

    assert [(intent.room, intent.reason, intent.target) for intent in intents.by_room.values()] == [
        ('open-space', IntentReason.CLOCK, Decimal('22.0')),
        ('bedroom', IntentReason.CLOCK, Decimal('20.5')),
        ('office', IntentReason.CLOCK, Decimal('22.0')),
    ]


@pytest.mark.parametrize(
    ('f_backups', 'backed_up'),
    [
        ({'bedroom': True, 'office': True}, frozenset({'bathroom-2f'})),
        ({'bedroom': False, 'office': True}, frozenset()),
        ({}, frozenset()),
    ],
    ids=['live_and_active', 'active_with_its_gate_off', 'nothing_active'],
    indirect=['f_backups'],
)
def test_backed_up_names_the_backup_zones_of_live_and_active_backup_heat_only(
    f_reader: RoomIntentReader,
    f_backups: ControlBook,
    backed_up: frozenset[str],
) -> None:
    assert (f_reader.backed_up(f_reader.read(NIGHT, clock_trusted=True)), f_backups.backup_active('bedroom')) == (
        backed_up,
        'bathroom-2f' in backed_up,
    )


def test_read_gives_the_fireplaces_with_their_marks(f_reader: RoomIntentReader) -> None:
    intents = f_reader.read(NIGHT, clock_trusted=False)

    assert (intents.fireplaces, intents.lit_rooms()) == (
        (
            FireplaceRecord(
                slug='fireplace',
                name='Камин',
                room_slug='open-space',
                room_name='Гостиная, кухня и прихожая',
                live=False,
                lit_until=FIREPLACE_OUT,
            ),
        ),
        frozenset({'open-space'}),
    )


@pytest.fixture
def f_peak_reader(book: ControlBook) -> RoomIntentReader:
    ClimateSettingsFactory.create(peak_floor_hold_live=True)
    day_night = TariffScheduleFactory.create(valid_from=datetime(2022, 11, 14, tzinfo=MOSCOW))
    TariffPeakFactory.create(schedule=day_night, start=time(7), end=time(23))
    peak = TariffScheduleFactory.create(valid_from=datetime(2026, 11, 27, tzinfo=MOSCOW))
    TariffPeakFactory.create(schedule=peak, start=time(6), end=time(10))
    return RoomIntentReader(
        rooms=RoomClimateRepository(),
        guests=ClimateSettingsRepository(),
        fireplaces=HeatSourceRepository(),
        gates=ClimateSettingsRepository(),
        book=book,
        occupancy=OccupancyStoreStub(occupancy={}),
        peaks=TariffScheduleRepository(),
    )


@pytest.mark.parametrize(
    ('now', 'clock_trusted', 'peak'),
    [
        (
            datetime(2026, 11, 28, 7, 0, tzinfo=MOSCOW),
            True,
            PeakHold(until=datetime(2026, 11, 28, 10, 0, tzinfo=MOSCOW), live=True),
        ),
        (datetime(2026, 11, 28, 12, 0, tzinfo=MOSCOW), True, None),
        (
            datetime(2026, 11, 26, 21, 0, tzinfo=MOSCOW),
            True,
            PeakHold(until=datetime(2026, 11, 26, 23, 0, tzinfo=MOSCOW), live=True),
        ),
        (datetime(2026, 11, 28, 7, 0, tzinfo=MOSCOW), False, None),
    ],
    ids=['in_the_peak', 'after_the_peak', 'by_the_schedule_in_force_then', 'untrusted_clock'],
)
def test_read_takes_the_peak_of_the_tariff_in_force_on_a_trusted_clock(
    f_peak_reader: RoomIntentReader,
    now: datetime,
    clock_trusted: bool,
    peak: PeakHold | None,
) -> None:
    assert f_peak_reader.read(now, clock_trusted=clock_trusted).peak == peak
