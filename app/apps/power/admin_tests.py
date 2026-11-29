from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from django.contrib import admin
from django.contrib.auth.models import User
from django.http import HttpRequest
from django.test import RequestFactory
from django.utils import translation

from apps.devices.admin import DeviceAdmin
from apps.devices.models import Device
from apps.power.admin import LoadAdmin, LoadSettingsAdmin, OutageAdmin
from apps.power.factories import LoadSettingsFactory, OutageFactory, PlugLoadFactory, ZoneLoadFactory
from apps.power.models import Load, LoadSettings, Outage

pytestmark = pytest.mark.django_db

BOOT_ID = '5d1c2a7e-0b4f-4c8a-9e3d-6f2b1a0c9d8e'
SHED_AT = datetime(2026, 11, 2, 18, 40, tzinfo=UTC)
CLAMPED_AT = datetime(2026, 11, 29, 19, 51, tzinfo=UTC)
LOAD_SETTINGS_POSTED = {
    'start_ceiling_amps': '20.0',
    'shed_amps': '24.0',
    'shed_hold_seconds': '3',
    'restore_amps': '18.0',
    'restore_hold_seconds': '120',
    'shed_interval_seconds': '1',
    'restore_interval_seconds': '60',
    'start_interval_seconds': '30',
    'meter_lost_after_seconds': '60',
    'default_load_amps': '6.0',
    'estimated_phase': 'l2',
    'estimated_until_0': '2026-11-29',
    'estimated_until_1': '22:51',
    'estimated_base_amps': '2.0',
    'nominal_voltage': '230.0',
}
END_WITHOUT_ITS_PHASE = (
    'У конца оценки должна быть её фаза: не очищайте оценённую фазу, минуты до конца по-прежнему считаются по оценке'
)
GUARD_FIELDS = {
    'learned_phase',
    'learned_amps',
    'learning_samples',
    'shed_at',
    'shed_reason',
    'shed_phase',
    'shed_was_on',
    'shed_device',
    'shed_handed_back',
}


@pytest.fixture
def f_outage_admin() -> OutageAdmin:
    return OutageAdmin(Outage, admin.site)


@pytest.fixture
def f_owner_request() -> HttpRequest:
    request = RequestFactory().get('/admin/power/outage/')
    request.user = User(username='owner', is_staff=True, is_superuser=True)
    return request


@pytest.fixture
def f_outage(request: pytest.FixtureRequest) -> Outage:
    return OutageFactory.create(boot_id=request.param)


@pytest.fixture
def f_load_admin() -> LoadAdmin:
    return LoadAdmin(Load, admin.site)


@pytest.fixture
def f_load_settings_admin() -> LoadSettingsAdmin:
    return LoadSettingsAdmin(LoadSettings, admin.site)


@pytest.fixture
def f_device_admin() -> DeviceAdmin:
    return DeviceAdmin(Device, admin.site)


@pytest.fixture
def f_load(request: pytest.FixtureRequest) -> Load:
    return PlugLoadFactory.create(device__slug='plug-boiler-1f', shed_at=request.param)


@pytest.fixture
def f_floor_handed_back() -> Load:
    return ZoneLoadFactory.create(zone__thermostat__slug='thermostat-kitchen', shed_at=SHED_AT, shed_handed_back=True)


@pytest.fixture
def stored_load_settings() -> None:
    LoadSettingsFactory.create()


@pytest.fixture
def russian() -> Iterator[None]:
    with translation.override('ru'):
        yield


@pytest.fixture
def f_load_settings(request: pytest.FixtureRequest) -> LoadSettings:
    phase, until = request.param
    return LoadSettings(estimated_phase=phase, estimated_until=until)


@pytest.fixture
def outages_entered_by_hand_and_recorded_for_a_boot() -> None:
    OutageFactory.create(boot_id=None)
    OutageFactory.create(boot_id=BOOT_ID)


@pytest.mark.parametrize(
    ('f_outage', 'deletable'),
    [(None, True), (BOOT_ID, False)],
    ids=['entered_by_hand', 'recorded_for_a_boot'],
    indirect=['f_outage'],
)
def test_admin_deletes_an_outage_only_when_it_carries_no_boot_id(
    f_outage_admin: OutageAdmin,
    f_owner_request: HttpRequest,
    f_outage: Outage,
    deletable: bool,
) -> None:
    assert f_outage_admin.has_delete_permission(f_owner_request, f_outage) is deletable


def test_admin_offers_to_delete_outages_from_their_list(
    f_outage_admin: OutageAdmin,
    f_owner_request: HttpRequest,
) -> None:
    assert f_outage_admin.has_delete_permission(f_owner_request) is True


@pytest.mark.usefixtures('outages_entered_by_hand_and_recorded_for_a_boot')
def test_admin_refuses_to_delete_a_selection_holding_an_outage_recorded_for_a_boot(
    f_outage_admin: OutageAdmin,
    f_owner_request: HttpRequest,
) -> None:
    _, _, perms_needed, _ = f_outage_admin.get_deleted_objects(Outage.objects.all(), f_owner_request)

    assert perms_needed == {'outage'}


def test_load_page_shows_what_learning_and_shedding_stored_without_posting_it_back(
    f_load_admin: LoadAdmin,
    f_owner_request: HttpRequest,
) -> None:
    form = f_load_admin.get_form(f_owner_request, change=True)

    assert (
        set(f_load_admin.get_readonly_fields(f_owner_request)),
        GUARD_FIELDS & set(form.base_fields),
        {'phase', 'nominal_amps', 'live'} <= set(form.base_fields),
    ) == (GUARD_FIELDS, set(), True)


def test_load_settings_admin_adds_the_settings_once_and_never_deletes_them(
    f_load_settings_admin: LoadSettingsAdmin,
    f_owner_request: HttpRequest,
) -> None:
    assert (
        f_load_settings_admin.has_add_permission(f_owner_request),
        f_load_settings_admin.has_delete_permission(f_owner_request),
    ) == (True, False)


def test_load_settings_admin_lists_the_estimate_and_edits_its_phase_end_base_current_and_the_nominal_voltage(
    f_load_settings_admin: LoadSettingsAdmin,
    f_owner_request: HttpRequest,
) -> None:
    fields = list(f_load_settings_admin.get_form(f_owner_request, change=True).base_fields)

    assert (
        'estimate' in f_load_settings_admin.list_display,
        {'estimated_phase', 'estimated_until', 'estimated_base_amps', 'nominal_voltage'} <= set(fields),
        fields.index('estimated_until') - fields.index('estimated_phase'),
    ) == (True, True, 1)


@pytest.mark.usefixtures('russian')
@pytest.mark.parametrize(
    ('f_load_settings', 'shown'),
    [
        (('l2', CLAMPED_AT), 'L2: оценка до 29.11 22:51, дальше клещи'),
        (('l2', None), 'L2: оценка по нагрузкам, клещей нет'),
        (('', None), '—'),
    ],
    ids=['estimate_with_its_end', 'estimate_without_an_end', 'no_estimate'],
    indirect=['f_load_settings'],
)
def test_load_settings_list_shows_the_estimated_phase_with_its_end_in_local_time(
    f_load_settings_admin: LoadSettingsAdmin,
    f_load_settings: LoadSettings,
    shown: str,
) -> None:
    assert f_load_settings_admin.estimate(f_load_settings) == shown


@pytest.mark.usefixtures('russian')
@pytest.mark.parametrize(
    ('posted', 'errors'),
    [
        ({}, {}),
        ({'estimated_phase': '', 'estimated_until_0': '', 'estimated_until_1': ''}, {}),
        ({'estimated_until_0': '', 'estimated_until_1': ''}, {}),
        ({'estimated_phase': ''}, {'estimated_phase': [END_WITHOUT_ITS_PHASE]}),
    ],
    ids=['estimate_with_its_end', 'no_estimate', 'estimate_without_an_end', 'end_without_its_phase'],
)
def test_load_settings_page_refuses_the_end_of_an_estimate_without_its_phase(
    f_load_settings_admin: LoadSettingsAdmin,
    f_owner_request: HttpRequest,
    posted: dict[str, str],
    errors: dict[str, list[str]],
) -> None:
    form = f_load_settings_admin.get_form(f_owner_request)({**LOAD_SETTINGS_POSTED, **posted})

    assert (form.is_valid(), form.errors) == (not errors, errors)


@pytest.mark.usefixtures('stored_load_settings')
def test_load_settings_admin_adds_no_second_settings(
    f_load_settings_admin: LoadSettingsAdmin,
    f_owner_request: HttpRequest,
) -> None:
    assert f_load_settings_admin.has_add_permission(f_owner_request) is False


@pytest.mark.parametrize(
    ('f_load', 'deletable'),
    [(None, True), (SHED_AT, False)],
    ids=['not_shed', 'shed_live'],
    indirect=['f_load'],
)
def test_admin_deletes_a_load_only_while_it_is_not_shed_live(
    f_load_admin: LoadAdmin,
    f_owner_request: HttpRequest,
    f_load: Load,
    deletable: bool,
) -> None:
    assert f_load_admin.has_delete_permission(f_owner_request, f_load) is deletable


@pytest.mark.parametrize(
    ('f_load', 'locked'),
    [(None, set()), (SHED_AT, {'slug', 'kind', 'zone', 'device', 'heat_source'})],
    ids=['not_shed', 'shed_live'],
    indirect=['f_load'],
)
def test_load_page_keeps_the_slug_and_what_a_load_controls_read_only_while_it_is_shed_live(
    f_load_admin: LoadAdmin,
    f_owner_request: HttpRequest,
    f_load: Load,
    locked: set[str],
) -> None:
    readonly = set(f_load_admin.get_readonly_fields(f_owner_request, f_load))
    form = f_load_admin.get_form(f_owner_request, f_load, change=True)

    assert (readonly - GUARD_FIELDS, locked & set(form.base_fields)) == (locked, set())


@pytest.mark.parametrize('f_load', [SHED_AT], indirect=True)
def test_admin_refuses_to_delete_the_plug_of_a_load_shed_live(
    f_device_admin: DeviceAdmin,
    f_owner_request: HttpRequest,
    f_load: Load,
) -> None:
    _, _, perms_needed, _ = f_device_admin.get_deleted_objects(Device.objects.filter(load=f_load), f_owner_request)

    assert perms_needed == {'load'}


def test_floor_handed_back_after_an_overload_is_not_shed_and_keeps_nothing_read_only_nor_undeletable(
    f_load_admin: LoadAdmin,
    f_owner_request: HttpRequest,
    f_floor_handed_back: Load,
) -> None:
    readonly = set(f_load_admin.get_readonly_fields(f_owner_request, f_floor_handed_back))

    assert (readonly - GUARD_FIELDS, f_load_admin.has_delete_permission(f_owner_request, f_floor_handed_back)) == (
        set(),
        True,
    )
