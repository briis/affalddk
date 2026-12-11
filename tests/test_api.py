# ruff: noqa: S301, B023
import pytest
from freezegun import freeze_time
from aiohttp import ClientSession
import datetime as dt

from custom_components.affalddk.const import TRANSLATIONS
from custom_components.affalddk.pyaffalddk import api, const
from custom_components.affalddk.pyaffalddk.api import GarbageCollection
from custom_components.affalddk.pyaffalddk.const import NAME_LIST
from custom_components.affalddk.pyaffalddk.interface import AffaldDKNoConnection

from .data import const_tests
from pathlib import Path
import pickle
import json
from ical.calendar_stream import IcsCalendarStream


datadir = Path(__file__).parent/'data'


# always sort and overwrite the supported_items.json when running pytest
for key, vals in const.SUPPORTED_ITEMS.items():
    const.SUPPORTED_ITEMS[key] = sorted(set(vals), key=str.lower)
with open(datadir.parents[1] / 'custom_components/affalddk/pyaffalddk/supported_items.json', 'w', encoding="utf-8") as fh:
    json.dump(const.SUPPORTED_ITEMS, fh, indent=4, ensure_ascii=False)


def test_const_consistency(capsys):
    with capsys.disabled():
        names = list(NAME_LIST.values())
        assert len(set(names)) == len(names)


def test_waste_name_keys_match_name_list():
    """Every waste_type in NAME_LIST must be translatable in all languages."""
    name_list = set(list(NAME_LIST) + ['next_pickup'])
    for lang, translations in TRANSLATIONS.items():
        waste_keys = set(translations["waste_name"])
        assert waste_keys == name_list, (
            f"'waste_name' keys in {lang} do not match NAME_LIST: "
            f"missing={name_list - waste_keys} "
            f"extra={waste_keys - name_list}"
        )


@pytest.mark.asyncio
@freeze_time("2025-05-09")
async def test_smoketest(capsys, monkeypatch, update=False):
    with capsys.disabled():
        async with ClientSession() as session:
            smokedata = pickle.load((datadir / 'smoketest_garbage_data.p').open('rb'))
            smokecompare_file = datadir / 'smoketest_fractions.json'
            with smokecompare_file.open('r') as fh:
                smokecompare = json.load(fh)

            for name, val in smokedata.items():
                city = val['city']
                gc = GarbageCollection(city, session=session, fail=True)

                async def get_data(*args, **kwargs):
                    return val['data']
                monkeypatch.setattr(gc._api, "get_garbage_data", get_data)
                try:
                    pickups = await gc.get_pickup_data(1111)
                except Exception as e:
                    print(name, val)
                    raise e
                keys = list(pickups.keys())

                assert set(keys[:-1]).issubset(NAME_LIST)
                assert keys[-1] == 'next_pickup'

                data = {key: pickups[key].description for key in keys[:-1]}
                waste_name = ' | '.join([NAME_LIST[key] for key in pickups['next_pickup'].group])
                data['next_pickup'] = waste_name

                if name not in smokecompare or update:
                    smokecompare[name] = data
                    print(f'adding "{name}" to the smoketest compare data')
                    with smokecompare_file.open('w', encoding="utf-8") as fh:
                        json.dump(smokecompare, fh, indent=2, ensure_ascii=False)
                if smokecompare[name] != data:
                    print(name, city)
                    print(data)
                    print(smokecompare[name])
                assert smokecompare[name] == data


@pytest.mark.asyncio
@freeze_time("2025-05-22 12:30:00")
async def test_next_icon_type(capsys, monkeypatch):
    with capsys.disabled():
        async with ClientSession() as session:
            gc = GarbageCollection('Holstebro', session=session, fail=True)
            openexp_data = json.loads((datadir/'openexp.data').read_text())

            async def get_data(*args, **kwargs):
                return openexp_data
            monkeypatch.setattr(gc._api, "get_garbage_data", get_data)

            pickups = await gc.get_pickup_data('1111')
            assert pickups['next_pickup'].entity_picture == '/affalddk/img/genbrug.svg'
            pickups = await gc.get_pickup_data('1111', dynamic_next_icon=True)
            assert pickups['next_pickup'].entity_picture == '/affalddk/img/restaffaldmadaffald.svg'


@pytest.mark.asyncio
@freeze_time("2025-05-22 12:30:00")
async def test_switch_next(capsys, monkeypatch):
    with capsys.disabled():
        async with ClientSession() as session:
            gc = GarbageCollection('Holstebro', session=session, fail=True)
            openexp_data = json.loads((datadir/'openexp.data').read_text())

            async def get_data(*args, **kwargs):
                return openexp_data
            monkeypatch.setattr(gc._api, "get_garbage_data", get_data)

            pickups = await gc.get_pickup_data('1111')
            assert pickups['next_pickup'].date == dt.date(2025, 5, 22)

            gc.set_switch_time(12, 0)
            pickups = await gc.get_pickup_data('1111')
            assert pickups['next_pickup'].date == dt.date(2025, 6, 4)

@pytest.mark.asyncio
@freeze_time("2025-05-22 12:30:00")
async def test_next_of_same(capsys, monkeypatch):
    with capsys.disabled():
        async with ClientSession() as session:
            gc = GarbageCollection('Holstebro', session=session, fail=True)
            openexp_data = json.loads((datadir/'openexp.data').read_text())

            async def get_data(*args, **kwargs):
                return {'collections': [item for item in openexp_data['collections'] if item['fraction']['name'] == 'Rest/Madaffald']}
            monkeypatch.setattr(gc._api, "get_garbage_data", get_data)

            pickups = await gc.get_pickup_data('1111')
            assert pickups['next_pickup'].date == dt.date(2025, 5, 22)

            gc.set_switch_time(12, 0)
            pickups = await gc.get_pickup_data('1111')
            assert pickups['next_pickup'].date == dt.date(2025, 6, 5)


@pytest.mark.asyncio
@freeze_time("2025-05-22 15:30:00")
async def test_next_pickup_all_today(capsys, monkeypatch):
    """After switch time, pickups listed only for today must not crash."""
    with capsys.disabled():
        async with ClientSession() as session:
            gc = GarbageCollection('Holstebro', session=session, fail=True)

            async def get_data(*args, **kwargs):
                # Every pickup is today (2025-05-22); the provider still
                # lists them as upcoming after the switch time, which is
                # the case that crashed set_next_event().
                return {'collections': [
                    {'fraction': {'name': 'Rest/Madaffald'}, 'dates': ['2025-05-22']},
                    {'fraction': {'name': 'Papir/Pap'}, 'dates': ['2025-05-22']},
                ]}
            monkeypatch.setattr(gc._api, "get_garbage_data", get_data)

            pickups = await gc.get_pickup_data('1111')
            assert pickups['next_pickup'].date == dt.date(2025, 5, 22)
            assert pickups['next_pickup'].group == ['pappapir', 'restaffaldmadaffald']


def test_type_from_material_cleaning(capsys, monkeypatch):
    with capsys.disabled():
        for category, vals in const_tests.MATERIAL_LIST.items():
            for val in vals:
                cat = api.get_garbage_types(val, 'test', '1111', fail=False)[0]
                if cat != category:
                    print(val, api.clean_fraction_string(val))
                assert cat == category

        for val in const_tests.NON_MATERIAL_LIST:
            cat = api.get_garbage_types(val, 'test', '1111', fail=False)[0]
            assert cat == 'not-supported'


def test_type_cleaning(capsys, monkeypatch):
    with capsys.disabled():
        for category, vals in const_tests.SUPPORTED_ITEMS.items():
            for val in vals:
                cat = api.get_garbage_types(val, 'test', '1111', fail=False)[0]
                if cat != category:
                    print(val, api.clean_fraction_string(val))
                assert cat == category


@pytest.mark.parametrize("material", [
    '240 L Enkeltbeholder - Ekstra - Restaffald ( Vis vejninger )',
    '240 L Enkeltbeholder - Ekstra - Restaffald',
    '240 L Enkeltbeholder  -  Ekstra  -  Restaffald ( Vis vejninger )',
])
def test_ikastbrande_extra_rest_fraction(material):
    assert api.get_garbage_types(material, 'Ikast-Brande', 'test-address', fail=True) == ['restaffald']


@pytest.mark.parametrize("material, municipality", [
    ('240 L Enkeltbeholder - Ekstra - Restaffald ( Vis vejninger )', 'Aarhus'),
    ('240 L Enkeltbeholder - Ekstra - Madaffald ( Vis vejninger )', 'Ikast-Brande'),
])
def test_ikastbrande_extra_rest_alias_is_limited(material, municipality):
    """The municipal alias must not relabel another provider or waste type."""
    assert api.get_garbage_types(material, municipality, 'test-address') == ['missing-type']


@pytest.mark.asyncio
@freeze_time("2026-12-11 12:00:00")
async def test_ikastbrande_all_fractions_keep_original_descriptions(monkeypatch):
    descriptions = {
        'restaffaldmadaffald': '240 L Dobbeltbeholder Mad og Rest ( Vis vejninger )',
        'restaffald': '240 L Enkeltbeholder - Ekstra - Restaffald ( Vis vejninger )',
        'plastmdkglasmetal': '240 L Genbrugsbeholder, genbrugsplads, miljøøer m.v.',
    }
    pickup_date = dt.date(2026, 12, 22)
    rows = [
        {'Materiel': description, 'Tømningsdag': pickup_date}
        for description in descriptions.values()
    ]

    async def get_data(address_id):
        assert address_id == 'test-address'
        return rows

    async with ClientSession() as session:
        gc = GarbageCollection('Ikast-Brande', session=session, fail=True)
        monkeypatch.setattr(gc._api, 'get_garbage_data', get_data)
        pickups = await gc.get_pickup_data('test-address')

    assert set(pickups) == set(descriptions) | {'next_pickup'}
    for key, description in descriptions.items():
        assert pickups[key].date == pickup_date
        assert pickups[key].group == [key]
        assert pickups[key].description == description
    assert pickups['next_pickup'].date == pickup_date
    assert pickups['next_pickup'].group == sorted(descriptions)
    assert pickups['next_pickup'].description == ' | '.join(
        descriptions[key] for key in sorted(descriptions)
    )


@pytest.mark.asyncio
@freeze_time("2026-12-11 12:00:00")
async def test_ikastbrande_failed_fetch_retries_then_caches(monkeypatch):
    calls = []

    async def get_data(address_id):
        calls.append(address_id)
        if len(calls) == 1:
            raise AffaldDKNoConnection('Synthetic collection-data failure')
        return [{'Materiel': 'Restaffald', 'Tømningsdag': dt.date(2026, 12, 22)}]

    async with ClientSession() as session:
        gc = GarbageCollection('Ikast-Brande', session=session, fail=True)
        monkeypatch.setattr(gc._api, 'get_garbage_data', get_data)

        with pytest.raises(AffaldDKNoConnection, match='Synthetic collection-data failure'):
            await gc.get_pickup_data('test-address')

        pickups = await gc.get_pickup_data('test-address')
        assert pickups['restaffald'].date == dt.date(2026, 12, 22)
        assert calls == ['test-address', 'test-address']

        cached = await gc.get_pickup_data('test-address')
        assert cached == pickups
        assert calls == ['test-address', 'test-address']


@pytest.mark.asyncio
async def test_ikastbrande_successful_fetch_refreshes_next_day(monkeypatch):
    calls = []

    async def get_data(address_id):
        calls.append(address_id)
        return [{'Materiel': 'Restaffald', 'Tømningsdag': dt.date.today()}]

    with freeze_time("2026-12-31 12:00:00") as clock:
        async with ClientSession() as session:
            gc = GarbageCollection('Ikast-Brande', session=session, fail=True)
            monkeypatch.setattr(gc._api, 'get_garbage_data', get_data)
            pickups = await gc.get_pickup_data('test-address')
            assert pickups['restaffald'].date == dt.date(2026, 12, 31)

            clock.move_to("2027-01-01 12:00:00")
            pickups = await gc.get_pickup_data('test-address')
            assert pickups['restaffald'].date == dt.date(2027, 1, 1)
            assert pickups['next_pickup'].date == dt.date(2027, 1, 1)
            assert calls == ['test-address', 'test-address']


def test_ics(capsys):
    with capsys.disabled():
        odense_ics_data = (datadir/'odense_ics.data').read_text()
        ics = IcsCalendarStream.calendar_from_ics(odense_ics_data)
        data = odense_ics_data.replace("END:VTIMEZONE", """BEGIN:STANDARD
DTSTART:19701025T030000
RRULE:FREQ=YEARLY;BYDAY=-1SU;BYMONTH=10
TZOFFSETFROM:+0200
TZOFFSETTO:+0100
END:STANDARD
BEGIN:DAYLIGHT
DTSTART:19700329T020000
RRULE:FREQ=YEARLY;BYDAY=-1SU;BYMONTH=3
TZOFFSETFROM:+0100
TZOFFSETTO:+0200
END:DAYLIGHT
END:VTIMEZONE""")
        ics2 = IcsCalendarStream.calendar_from_ics(data)
        assert ics.events == ics2.events


@freeze_time("2025-06-16")
def test_weekday_conversion(capsys):
    with capsys.disabled():
        date = api.weekday_week_to_date('Mandag', 26, 2024)
        assert date == dt.date(2024, 6, 24)

        date = api.weekday_week_to_date('MANDAG', 26, 2025)
        assert date == dt.date(2025, 6, 23)

        date = api.weekday_week_to_date('Mandag', 26)
        assert date == dt.date(2025, 6, 23)

        date = api.weekday_week_to_date('Onsdag', -1)
        assert date == dt.date(2025, 6, 18)

        date = api.weekday_week_to_date('Onsdag', -2)
        assert date == dt.date(2025, 6, 25)

