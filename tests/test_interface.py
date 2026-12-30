# ruff: noqa: S301
import pytest
from freezegun import freeze_time
from aiohttp import ClientSession
from custom_components.affalddk.pyaffalddk.api import GarbageCollection
from custom_components.affalddk.pyaffalddk.interface import AffaldDKAPIBase, AffaldOnlinePdfAPI, AffaldOnlineWeb, AffaldDKNoConnection, IkastBrandeAPI, InfovisionAPI, RenowebPdfAPI, split_housenumber
from custom_components.affalddk.pyaffalddk.renoweb_pdf import parse_renoweb_pdf
from pathlib import Path
import pickle
import json
import asyncio
import datetime as dt
import os


CI = os.getenv("CI") == "true"
skip_in_ci = pytest.mark.skipif(CI, reason="Skipped in CI environment")
UPDATE = False
ADDRESS_LIST_KEYS = ['id', 'fullname']

datadir = Path(__file__).parent/'data'
kbh_ics_data = (datadir/'kbh_ics.data').read_text()
odense_ics_data = (datadir/'odense_ics.data').read_text()
aalborg_data_gh = json.loads((datadir/'Aalborg_gh.data').read_text())
aarhus_data = json.loads((datadir/'Aarhus.data').read_text())
koege_data = json.loads((datadir/'Koege.data').read_text())
affaldonline_data = json.loads((datadir/'affaldonline.data').read_text())
vestfor_data = pickle.loads((datadir/'vestfor.data').read_bytes())
openexp_data = json.loads((datadir/'openexp.data').read_text())
openexplive_data = json.loads((datadir/'openexplive.data').read_text())
renodjurs_data = json.loads((datadir/'renodjurs.data').read_text())
provas_data = json.loads((datadir/'provas.data').read_text())
herning_data = json.loads((datadir/'herning.data').read_text())
tønder_data = json.loads((datadir/'tonfor.data').read_text())
ikastbrande_1 = (datadir/'ikastbrande_1.data').read_text()
ikastbrande_2 = (datadir/'ikastbrande_2.data').read_text()

FREEZE_TIME = "2025-04-25"
compare_file = (datadir/'compare_data.p')


def update_and_compare(name, actual_data, update=False, debug=False):
    compare_data = pickle.load(compare_file.open('rb'))
    if update:
        compare_data[name] = actual_data
        pickle.dump(compare_data, compare_file.open('wb'))
    if debug and actual_data != compare_data[name]:
        print(actual_data.keys())
        print(compare_data[name].keys())
#        print(actual_data['next_pickup'])
#        print(compare_data[name]['next_pickup'])
    assert actual_data == compare_data[name]


async def assert_add_list(gc, address_list):
    add = await gc.get_address(address_list[0])
    print(add.address_id, add.address)
    assert list(gc._api.address_list[address_list[0]].keys()) == ADDRESS_LIST_KEYS


@pytest.mark.asyncio
@freeze_time("2025-05-25")
async def test_OpenExpLive(capsys, monkeypatch):
    # test Fredericia
    with capsys.disabled():
        async with ClientSession(trust_env=True) as session:
            gc = GarbageCollection('Fredericia', session=session, fail=True)
            print('start: ', gc._municipality)

            add = {
                'uid': 'Fredericia_14578', 'address_id': '14578',
                'kommunenavn': 'Fredericia', 'address': 'Gothersgade 20b'}
            if True:
                address_list = await gc.get_address_list('7000', 'Gothersgade', '20')
                address = await gc.get_address(address_list[0])
                # print(address.__dict__)
                assert address.__dict__ == add
                address_list = await gc._api.get_address_list('7000', 'korskærvej', '')
                assert len(address_list) == 4
                await assert_add_list(gc, address_list)
                address_list = await gc._api.get_address_list('7000', 'Korskærvej', '2')
                assert len(address_list) == 1

            async def get_data(*args, **kwargs):
                return openexplive_data
            monkeypatch.setattr(gc._api, "get_garbage_data", get_data)

            pickups = await gc.get_pickup_data(add['address_id'])
            update_and_compare('Frederiksberg', pickups, UPDATE)
            print('done: ', gc._municipality)


@pytest.mark.asyncio
@freeze_time("2025-05-20")
async def test_OpenExp(capsys, monkeypatch):
    # test Holstebro
    with capsys.disabled():
        async with ClientSession(trust_env=True) as session:
            gc = GarbageCollection('Holstebro', session=session, fail=True)
            print('start: ', gc._municipality)

            add = {
                'uid': 'Holstebro_14738', 'address_id': '14738',
                'kommunenavn': 'Holstebro', 'address': 'Kirkestræde 11'}
            if True:
                address_list = await gc.get_address_list('7500', 'Kirkestræde', '11')
                address = await gc.get_address(address_list[0])
                # print(address.__dict__)
                assert address.__dict__ == add
                address_list = await gc._api.get_address_list('7500', 'Skivevej', '')
                assert len(address_list) == 52
                await assert_add_list(gc, address_list)
                address_list = await gc._api.get_address_list('7500', 'Skivevej', '4')
                assert len(address_list) == 14

            async def get_data(*args, **kwargs):
                return openexp_data
            monkeypatch.setattr(gc._api, "get_garbage_data", get_data)

            pickups = await gc.get_pickup_data(add['address_id'])
            update_and_compare('Holstebro', pickups, UPDATE)
            print('done: ', gc._municipality)


@pytest.mark.asyncio
@freeze_time("2025-05-20")
async def test_Affaldonline(capsys, monkeypatch):
    with capsys.disabled():
        async with ClientSession(trust_env=True) as session:
            gc = GarbageCollection('Vejle', session=session, fail=True)
            print('start: ', gc._municipality)

            add = {
                'uid': 'Vejle_1261533|490691026|0', 'address_id': '1261533|490691026|0',
                'kommunenavn': 'Vejle', 'address': 'Klostergade 2a'}
            if True:
                address_list = await gc.get_address_list('7100', 'Klostergade', '2A')
                address = await gc.get_address(address_list[0])
                # print(address.__dict__)
                assert address.__dict__ == add
                address_list = await gc._api.get_address_list('7100', 'Vestbanevej', '')
                assert len(address_list) == 52
                await assert_add_list(gc, address_list)
                address_list = await gc._api.get_address_list('7100', 'Vestbanevej', '1')
                assert len(address_list) == 12

            async def get_data(*args, **kwargs):
                return affaldonline_data
            monkeypatch.setattr(gc._api, "get_garbage_data", get_data)

            pickups = await gc.get_pickup_data(add['address_id'])
            update_and_compare('Vejle', pickups, UPDATE)
            print('done: ', gc._municipality)


@pytest.mark.asyncio
@freeze_time("2025-05-04")
async def test_PerfectWaste(capsys, monkeypatch):
    with capsys.disabled():
        async with ClientSession(trust_env=True) as session:
            gc = GarbageCollection('Køge', session=session, fail=True)
            print('start: ', gc._municipality)

            add = {
                'uid': 'Køge_27768', 'address_id': '27768',
                'kommunenavn': 'Køge', 'address': 'Torvet 1'}
            if True:
                address_list = await gc.get_address_list('4600', 'Torvet', '1')
                address = await gc.get_address(address_list[0])
                # print(address.__dict__)
                assert address.__dict__ == add
                address_list = await gc._api.get_address_list('4600', 'Oksbølvej', '')
                assert len(address_list) == 47
                await assert_add_list(gc, address_list)
                address_list = await gc._api.get_address_list('4600', 'Oksbølvej', '1')
                assert len(address_list) == 11

            async def get_data(*args, **kwargs):
                return koege_data["result"]
            monkeypatch.setattr(gc._api, "get_garbage_data", get_data)

            pickups = await gc.get_pickup_data(add['address_id'])
            update_and_compare('Koege', pickups, UPDATE)
            print('done: ', gc._municipality)


@pytest.mark.asyncio
@freeze_time("2025-05-04")
async def test_Renoweb(capsys, monkeypatch):
    with capsys.disabled():
        async with ClientSession(trust_env=True) as session:
            gc = GarbageCollection('Aalborg', session=session, fail=True)
            print('start: ', gc._municipality)

            add = {
                'uid': 'Aalborg_139322', 'address_id': '139322',
                'kommunenavn': 'Aalborg', 'address': 'Boulevarden 13'}
            if True:
                address_list = await gc.get_address_list('9000', 'Boulevarden', '13')
                address = await gc.get_address(address_list[0])
                # print(address.__dict__)
                assert address.__dict__ == add
                address_list = await gc._api.get_address_list('9000', 'Boulevarden', '')
                assert len(address_list) == 425
                await assert_add_list(gc, address_list)
                address_list = await gc._api.get_address_list('9000', 'Boulevarden', '1')
                assert len(address_list) == 21

            async def get_data(*args, **kwargs):
                return aalborg_data_gh
            monkeypatch.setattr(gc._api, "get_garbage_data", get_data)

            pickups = await gc.get_pickup_data(add['address_id'])
            update_and_compare('Aalborg_gh', pickups, UPDATE)
            print('done: ', gc._municipality)


@pytest.mark.asyncio
@freeze_time(FREEZE_TIME)
async def test_Odense(capsys, monkeypatch):
    with capsys.disabled():
        async with ClientSession(trust_env=True) as session:
            gc = GarbageCollection('Odense', session=session, fail=True)
            print('start: ', gc._municipality)

            add = {
                'uid': 'Odense_112970', 'address_id': '112970',
                'kommunenavn': 'Odense', 'address': 'Flakhaven 2'}
            if True:
                address_list = await gc.get_address_list('5000', 'Flakhaven', '2')
                address = await gc.get_address(address_list[0])
                # print(address.__dict__)
                assert address.__dict__ == add
                address_list = await gc._api.get_address_list('5230', 'Læssøegade', '')
                assert len(address_list) == 162
                await assert_add_list(gc, address_list)
                address_list = await gc._api.get_address_list('5230', 'Læssøegade', '1')
                assert len(address_list) == 95

            async def get_data(*args, **kwargs):
                return odense_ics_data
            monkeypatch.setattr(gc._api, "get_garbage_data", get_data)

            pickups = await gc.get_pickup_data(add['address_id'])
            update_and_compare('Odense', pickups, UPDATE)
            print('done: ', gc._municipality)


@pytest.mark.asyncio
@freeze_time(FREEZE_TIME)
async def test_Aarhus(capsys, monkeypatch):
    with capsys.disabled():
        async with ClientSession(trust_env=True) as session:
            gc = GarbageCollection('Aarhus', session=session, fail=True)
            print('start: ', gc._municipality)

            add = {
                'uid': 'Aarhus_9b9a6a18-ffb7-4ece-a7f1-5368812e4719',
                'address_id': '9b9a6a18-ffb7-4ece-a7f1-5368812e4719',
                'kommunenavn': 'Aarhus', 'address': 'Rådhuspladsen 2'}
            if True:
                address_list = await gc.get_address_list('8000', 'Rådhuspladsen', '2')
                address = await gc.get_address(address_list[0])
                # print(address.__dict__)
                assert address.__dict__ == add
                address_list = await gc._api.get_address_list('8000', 'Rådhuspladsen', '')
                assert len(address_list) == 7
                await assert_add_list(gc, address_list)
                address_list = await gc._api.get_address_list('8000', 'Rådhuspladsen', '2')
                assert len(address_list) == 6

            async def get_data(*args, **kwargs):
                return aarhus_data[0]["plannedLoads"]
            monkeypatch.setattr(gc._api, "get_garbage_data", get_data)

            pickups = await gc.get_pickup_data(add['address_id'])
            update_and_compare('Aarhus', pickups, UPDATE)
            print('done: ', gc._municipality)


@pytest.mark.asyncio
@freeze_time("2025-05-18")
async def test_VestFor(capsys, monkeypatch):
    with capsys.disabled():
        async with ClientSession(trust_env=True) as session:
            gc = GarbageCollection('Albertslund', session=session, fail=True)
            print('start: ', gc._municipality)

            add = {
                'uid': 'Albertslund_5d715e2a-126f-e511-80cd-005056be6a4c',
                'address_id': '5d715e2a-126f-e511-80cd-005056be6a4c',
                'kommunenavn': 'Albertslund', 'address': 'Nordmarks alle 1'}
            if not CI:
                address_list = await gc.get_address_list('2620', 'Nordmarks Alle', '1')
                address = await gc.get_address(address_list[0])
                # print(address.__dict__)
                assert address.__dict__ == add
                address_list = await gc._api.get_address_list('2620', 'Nordmarks Alle', '')
                assert len(address_list) == 100
                await assert_add_list(gc, address_list)
                address_list = await gc._api.get_address_list('2620', 'Nordmarks Alle', '2')
                assert len(address_list) == 2

            async def get_data(*args, **kwargs):
                return vestfor_data
            monkeypatch.setattr(gc._api, "get_garbage_data", get_data)

            pickups = await gc.get_pickup_data(add['address_id'])
            update_and_compare('Ballerup', pickups, UPDATE)
            print('done: ', gc._municipality)


@pytest.mark.asyncio
@freeze_time("2025-06-04")
async def test_Provas(capsys, monkeypatch):
    with capsys.disabled():
        async with ClientSession(trust_env=True) as session:
            gc = GarbageCollection('Haderslev', session=session, fail=True)
            print('start: ', gc._municipality)

            add = {
                'uid': 'Haderslev_UHJvcGVydHlUeXBlOjEwMTQzNDE=', 'address_id': 'UHJvcGVydHlUeXBlOjEwMTQzNDE=',
                'kommunenavn': 'Haderslev', 'address': "Christian x's vej 29"
                }
            if True:
                address_list = await gc.get_address_list('6100', "Christian X Vej", '29')
                address = await gc.get_address(address_list[0])
#                print(address.__dict__)
                assert address.__dict__ == add
                address_list = await gc._api.get_address_list('6100', 'Parkvej', '')
                assert len(address_list) == 53
                await assert_add_list(gc, address_list)
                address_list = await gc._api.get_address_list('6100', 'Parkvej', '2')
                assert len(address_list) == 9

            async def get_data(*args, **kwargs):
                return provas_data
            monkeypatch.setattr(gc._api, "get_garbage_data", get_data)

            pickups = await gc.get_pickup_data(add['address_id'])
            update_and_compare('Haderslev', pickups, UPDATE)
            print('done: ', gc._municipality)


@pytest.mark.asyncio
@freeze_time("2025-06-04")
async def test_RenoDjurs(capsys, monkeypatch):
    with capsys.disabled():
        async with ClientSession(trust_env=True) as session:
            gc = GarbageCollection('Norddjurs', session=session, fail=True)
            print('start: ', gc._municipality)

            add = {
                'uid': 'Norddjurs_40130', 'address_id': '40130',
                'kommunenavn': 'Norddjurs', 'address': 'Torvet 3'
                }
            if True:
                address_list = await gc.get_address_list('8500', 'Torvet', '3')
                address = await gc.get_address(address_list[0])
                # print(address.__dict__)
                assert address.__dict__ == add
                address_list = await gc._api.get_address_list('8500', 'Fuglsangparken', '')
                assert len(address_list) == 25
                await assert_add_list(gc, address_list)
                address_list = await gc._api.get_address_list('8500', 'Fuglsangparken', '1')
                assert len(address_list) == 16

            async def get_data(*args, **kwargs):
                return renodjurs_data
            monkeypatch.setattr(gc._api, "get_garbage_data", get_data)

            pickups = await gc.get_pickup_data(add['address_id'])
            update_and_compare('Norddjurs', pickups, UPDATE)
            print('done: ', gc._municipality)


@pytest.mark.asyncio
@freeze_time("2025-06-17")
async def test_Herning(capsys, monkeypatch):
    with capsys.disabled():
        async with ClientSession(trust_env=True) as session:
            gc = GarbageCollection('Herning', session=session, fail=True)
            print('start: ', gc._municipality)

            add = {
                'uid': 'Herning_8486', 'address_id': '8486',
                'kommunenavn': 'Herning', 'address': 'Torvet 5 (herning)'
                }
            if True:
                address_list = await gc.get_address_list('7400', 'Torvet', '5')
                address = await gc.get_address(address_list[0])
                # print(address.__dict__)
                assert address.__dict__ == add
                address_list = await gc._api.get_address_list('7400', 'Godthåbsvej', '')
                assert len(address_list) == 112
                await assert_add_list(gc, address_list)
                address_list = await gc._api.get_address_list('7400', 'Godthåbsvej', '1')
                assert len(address_list) == 24

            async def get_data(*args, **kwargs):
                if args[0] == 'newyear1':
                    return [{"fraction": "plast/metal", "day": "Tirsdag", 'weeks':  gc._api.get_weeks('Ugenumre: 24,1,10')}]
                if args[0] == 'newyear2':
                    return [{"fraction": "plast/metal", "day": "Tirsdag", 'weeks':  gc._api.get_weeks('Ugenumre: 2,10,20')}]
                return herning_data
            monkeypatch.setattr(gc._api, "get_garbage_data", get_data)

            pickups = await gc.get_pickup_data(add['address_id'])
            update_and_compare('Herning', pickups, UPDATE)

            # test over new year
            gc.today = None  # to force refetch...
            pickups = await gc.get_pickup_data('newyear1')
            assert pickups['next_pickup'].date .strftime('%d/%m/%y') == '30/12/25'

            gc.today = None  # to force refetch...
            pickups = await gc.get_pickup_data('newyear2')
            assert pickups['next_pickup'].date .strftime('%d/%m/%y') == '06/01/26'

            print('done: ', gc._municipality)


@pytest.mark.asyncio
@freeze_time(FREEZE_TIME)
async def test_Kbh(capsys, monkeypatch):
    with capsys.disabled():
        async with ClientSession(trust_env=True) as session:
            gc = GarbageCollection('København', session=session, fail=True)
            print('start: ', gc._municipality)

            add = {
                'uid': 'København_509b3952-857c-e911-bfa7-005056ad66a0',
                'address_id': '509b3952-857c-e911-bfa7-005056ad66a0',
                'kommunenavn': 'København', 'address': 'Rådhuspladsen 1'}
            if True:
                address_list = await gc.get_address_list('1550', 'Rådhuspladsen', '1')
                address = await gc.get_address(address_list[0])
                # print(address.__dict__)
                assert address.__dict__ == add
                address_list = await gc._api.get_address_list('2300', 'Irlandsvej', '')
                assert len(address_list) == 62
                await assert_add_list(gc, address_list)
                address_list = await gc._api.get_address_list('2300', 'Irlandsvej', '1')
                assert len(address_list) == 14


@pytest.mark.asyncio
@freeze_time("2026-01-06")
async def test_WasteWatch(capsys, monkeypatch):
    with capsys.disabled():
        async with ClientSession(trust_env=True) as session:
            gc = GarbageCollection('Tønder', session=session, fail=True)
            print('start: ', gc._municipality)

            add = {
                'uid': 'Tønder_a976f9e9-8136-46fb-a54c-ce8331522834', 'address_id': 'a976f9e9-8136-46fb-a54c-ce8331522834',
                'kommunenavn': 'Tønder', 'address': 'Håndværkervej 4'
                }
            if True:
                address_list = await gc.get_address_list('6261', 'Håndværkervej', '4')
                address = await gc.get_address(address_list[0])
                # print(address.__dict__)
                assert address.__dict__ == add
                address_list = await gc._api.get_address_list('6270', 'Ulriksalle', '')
                assert len(address_list) == 166
                await assert_add_list(gc, address_list)
                address_list = await gc._api.get_address_list('6270', 'Ulriksalle', '2')
                assert len(address_list) == 18

            async def get_data(*args, **kwargs):
                return tønder_data
            monkeypatch.setattr(gc._api, "get_garbage_data", get_data)

            pickups = await gc.get_pickup_data(add['address_id'])
            update_and_compare('Tønder', pickups, UPDATE)
            print('done: ', gc._municipality)


def test_split_housenumber(capsys):
    with capsys.disabled():
        assert split_housenumber('12E') == (12, 'E')
        assert split_housenumber('12') == (12, '')
        assert split_housenumber('12, 2.tv') == (12, '2.tv')


@pytest.mark.asyncio
async def test_affaldonline_pdf_cache(capsys, monkeypatch):
    with capsys.disabled():
        async with ClientSession() as session:
            gc = GarbageCollection('Sorø', session=session)
            calls = []

            async def get_pdf_calendar(address_id, year):
                calls.append(year)
                return {dt.date(year, 1, 5): {'Restaffald'}}
            monkeypatch.setattr(gc._api, "get_pdf_calendar", get_pdf_calendar)

            with freeze_time("2026-10-01"):
                assert len(await gc._api.get_garbage_data('x')) == 2
                await gc._api.get_garbage_data('x')
                assert calls == [2026, 2027]
            with freeze_time("2026-10-07"):
                await gc._api.get_garbage_data('x')
                assert calls == [2026, 2027]
            with freeze_time("2026-10-08"):
                await gc._api.get_garbage_data('x')
                assert calls == [2026, 2027, 2026, 2027]
            with freeze_time("2027-01-02"):
                await gc._api.get_garbage_data('x')
                assert calls[-2:] == [2027, 2028]


@pytest.mark.asyncio
async def test_affaldonline_pdf_unescapes_calendar_link(capsys, monkeypatch):
    """showInfo.php HTML-escapes the calendar link (issue #479).

    Sorø's showInfo.php returns showToemCal.php?year=2026&amp;forbid=...&amp;altid=0.
    Passing that through parse_qsl unchanged yields the keys 'amp;forbid' etc.,
    and showToemCal.php answers 200 with a generic "no pickup dates" PDF, so the
    calendar came back empty.
    """
    with capsys.disabled():
        async with ClientSession() as session:
            api = AffaldOnlinePdfAPI('soroe', session=session)

            show_info_html = (
                '<a href="showToemCal.php?year=2026&amp;forbid=3222&amp;altid=0'
                '&amp;type=1&amp;pnr=0">Kalender</a>'
            )

            async def post_request(url, para=None, **kwargs):
                return show_info_html
            monkeypatch.setattr(api, 'async_postform_request', post_request)

            requested = {}

            class FakeResponse:
                status = 200

                async def read(self):
                    return b'%PDF-1.4 fake'

            class FakeRequestContext:
                async def __aenter__(self):
                    return FakeResponse()

                async def __aexit__(self, *args):
                    return False

            class FakeSession:
                def get(self, url, params=None, **kwargs):
                    requested.update(params)
                    return FakeRequestContext()

            api.session = FakeSession()
            monkeypatch.setattr('custom_components.affalddk.pyaffalddk.interface'
                                '.parse_affaldonline_pdf',
                                lambda pdf, year: {dt.date(year, 1, 5): {'Restaffald'}})
            calendar = await api.get_pdf_calendar('Alleen|3||||4180|Sorø|', 2026)

            assert requested == {'year': '2026', 'forbid': '3222', 'altid': '0',
                                 'type': '1', 'pnr': '0'}
            assert calendar == {dt.date(2026, 1, 5): {'Restaffald'}}


@pytest.mark.asyncio
async def test_kolding_garbage_data(capsys, monkeypatch):
    """InfovisionAPI.get_garbage_data flattens the grouped container response."""
    with capsys.disabled():
        async with ClientSession() as session:
            api = InfovisionAPI('kolding', session=session)

            def container(fraction, dates):
                return {
                    'containerType': {'fraction': {'description': fraction}},
                    'collectCalendar': [{'collectDate': d} for d in dates],
                }

            def mock_request(payload):
                async def get(*args, **kwargs):
                    return payload
                return get

            # Grouped response: every section flattened, multiple chains per
            # section, and a chain with missing/null containerDetails.
            grouped = {
                'chainDetailsOwn': [
                    {'containerDetails': [container('Rest/Madaffald', [20260907])]},
                    {'containerDetails': [
                        container('Glas/Metal', [20260908]),
                        container('Papir/Pap', [20260908]),
                    ]},
                ],
                'chainDetailsZero': [{'containerDetails': None}],
                'chainDetailsUse': [
                    {'containerDetails': [container('Plast og mad- og drikkekartoner', [])]},
                ],
            }
            monkeypatch.setattr(api, 'async_get_request', mock_request(grouped))
            result = await api.get_garbage_data('some-guid')
            assert [c['containerType']['fraction']['description'] for c in result] == [
                'Rest/Madaffald', 'Glas/Metal', 'Papir/Pap',
                'Plast og mad- og drikkekartoner',
            ]

            # A grouped response with no chains yields an empty list.
            monkeypatch.setattr(
                api, 'async_get_request',
                mock_request({'chainDetailsOwn': [], 'chainDetailsZero': None}))
            assert await api.get_garbage_data('some-guid') == []


@pytest.mark.asyncio
@freeze_time("2026-10-28")
async def test_affaldonlineweb_address_and_garbage(capsys, monkeypatch):
    """Silkeborg's affaldonline install returns full addresses in one step and
    nests a table inside the fraction cell of showInfo.php."""
    with capsys.disabled():
        async with ClientSession() as session:
            api = AffaldOnlineWeb('silkeborg', session=session)

            # Newer install: acCal.php returns full address entries directly.
            # The street search is capped and drops "Vestergade 3 1", so it is
            # only found once the query is narrowed by house number.
            broad_style = [
                {'value': 'Vestergade 4 (8600 Silkeborg)',
                 'values': 'Vestergade|4||||8600|Silkeborg|71431359|797735|0'},
                {'value': 'Vestergade 1 (5500 Middelfart)',
                 'values': 'Vestergade|1||||5500|Middelfart|1|2|0'},
            ]
            narrow_style = [
                {'value': 'Vestergade 3 1 (8600 Silkeborg)',
                 'values': 'Vestergade|3||1||8600|Silkeborg|71446184|2012361|0'},
            ]

            async def new_request(url, para=None, **kwargs):
                if 'husnrCal' in url:
                    raise AssertionError('husnrCal.php should not be called')
                return json.dumps(narrow_style if para['term'] == 'Vestergade 3' else broad_style)
            monkeypatch.setattr(api, 'async_get_request', new_request)

            address_list = await api.get_address_list('8600', 'Vestergade', '3')
            assert address_list == ['Vestergade 3 1 (8600 Silkeborg)']
            assert api.address_list['Vestergade 3 1 (8600 Silkeborg)']['id'] == \
                'Vestergade|3||1||8600|Silkeborg|71446184|2012361|0'

            # Without a house number only the (capped) street hits are returned.
            address_list = await api.get_address_list('8600', 'Vestergade', '')
            assert address_list == ['Vestergade 4 (8600 Silkeborg)']

            # Older install: streets only, house numbers via husnrCal.php.
            old_style = [{'value': 'Vestergade (5500 Middelfart)', 'vejnavn': 'Vestergade',
                          'postnr': '5500', 'Bynavn': 'Middelfart'}]
            husnr_html = (
                '<select id="SelHusNr">'
                '<option value="Vestergade|1|B|||5500||14597918|6507092|0">1 B</option>'
                '<option value="Vestergade|2|A|||5500||14597919|6505298|0">2 A</option>'
                '</select>'
            )

            async def old_request(url, para=None, **kwargs):
                if 'husnrCal' in url:
                    return husnr_html
                return json.dumps(old_style)
            monkeypatch.setattr(api, 'async_get_request', old_request)

            address_list = await api.get_address_list('5500', 'Vestergade', '1')
            assert address_list == ['Vestergade 1 B']
            assert api.address_list['Vestergade 1 B']['id'] == \
                'Vestergade|1|B|||5500||14597918|6507092|0'

            # showInfo.php nests a table in the fraction cell; only the outer
            # table's direct rows carry the date/fraction pairs.
            show_info_html = (
                '<table>'
                '<tr><td colspan="2">OKTOBER</td></tr>'
                '<tr><td>02-11</td><td><table><tr>'
                '<td><img src="img/icons/MADAFFALD.jpg"></td><td>Mad-/Rest</td>'
                '</tr></table></td></tr>'
                '<tr><td>23-11</td><td><table><tr>'
                '<td><img src="img/icons/MADAFFALD.jpg"></td>'
                '<td>Mad-/Rest, Plast/MDK/Glas/Metal/Papir/Pap</td>'
                '</tr></table></td></tr>'
                '</table>'
            )

            async def post_request(url, para=None, **kwargs):
                return show_info_html
            monkeypatch.setattr(api, 'async_postform_request', post_request)

            result = await api.get_garbage_data('Vestergade|3||1||8600|Silkeborg|71446184|2012361|0')
            assert result == [
                {'Materiel': 'Mad-/Rest', 'Tømningsdag': dt.date(2026, 11, 2)},
                {'Materiel': 'Mad-/Rest', 'Tømningsdag': dt.date(2026, 11, 23)},
                {'Materiel': 'Plast/MDK/Glas/Metal/Papir/Pap', 'Tømningsdag': dt.date(2026, 11, 23)},
            ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ('today', 'dates', 'expected'),
    [
        ('2026-12-11', '22-12, 7-1, 21-1', dt.date(2026, 12, 22)),
        ('2026-12-11', '22-12*, 7-1, 21-1', dt.date(2026, 12, 22)),
        ('2026-12-11', '22-12**', dt.date(2026, 12, 22)),
        ('2026-12-11', '20-12**** , 12-1, 2-2', dt.date(2026, 12, 20)),
        ('2026-12-11', ' 22-12 *  , 7-1 ', dt.date(2026, 12, 22)),
        ('2026-12-11', '11-12*', dt.date(2026, 12, 11)),
        ('2026-12-11', '7-1, 21-1', dt.date(2027, 1, 7)),
        ('2026-12-11', '21-1, 7-1, 22-12*', dt.date(2026, 12, 22)),
        ('2026-12-11', ' , 22-12*, , ', dt.date(2026, 12, 22)),
        ('2027-12-11', '29-2*', dt.date(2028, 2, 29)),
        ('2028-02-28', '29-2**', dt.date(2028, 2, 29)),
    ],
    ids=[
        'plain', 'one-star', 'two-stars', 'four-stars', 'spaced-stars',
        'same-day', 'next-year', 'unsorted', 'empty-separators',
        'leap-day-next-year', 'leap-day-current-year',
    ],
)
async def test_ikastbrande_upcoming_dates(today, dates, expected):
    """The holiday footnote stars must not hide the nearest collection date."""
    async with ClientSession() as session:
        with freeze_time(today):
            api = IkastBrandeAPI('ikastbrande', session=session)
            assert api.get_next_upcoming_date(dates) == expected


@pytest.mark.asyncio
@pytest.mark.parametrize('dates', ['***', '', '   ', ', , ', 'unreadable, 7-1'])
async def test_ikastbrande_unreadable_dates_are_skipped(capsys, dates):
    """An unknown footnote form keeps the row, and the other rows keep working."""
    with capsys.disabled():
        async with ClientSession() as session:
            with freeze_time('2026-12-11'):
                api = IkastBrandeAPI('ikastbrande', session=session)
                result = api.get_next_upcoming_date(dates)
                if '7-1' in dates:
                    assert result == dt.date(2027, 1, 7)
                else:
                    assert result is None


@pytest.mark.asyncio
@freeze_time('2026-12-11')
async def test_ikastbrande_garbage_data(capsys, monkeypatch):
    """Ikast-Brande tables: holiday stars and the extra restaffald row."""
    with capsys.disabled():
        async with ClientSession() as session:
            api = IkastBrandeAPI('ikastbrande', session=session)

            async def post_request(url, para=None, **kwargs):
                return ikastbrande_1
            monkeypatch.setattr(api, 'async_post_request', post_request)
            result = await api.get_garbage_data('test-address')
            assert result == [
                {'Materiel': '240 L Dobbelt Genbrugsbeholder - Ekstra',
                 'Tømningsdag': dt.date(2026, 12, 20)},
                {'Materiel': '240 L Dobbeltbeholder Mad og Rest ( Vis vejninger )',
                 'Tømningsdag': dt.date(2026, 12, 22)},
                {'Materiel': '240 L Enkeltbeholder - Ekstra - Restaffald ( Vis vejninger )',
                 'Tømningsdag': dt.date(2026, 12, 22)},
                {'Materiel': '240 L Genbrugsbeholder, genbrugsplads, miljøøer m.v.',
                 'Tømningsdag': dt.date(2026, 12, 20)},
            ]

            async def post_request_skelordning(url, para=None, **kwargs):
                return ikastbrande_2
            monkeypatch.setattr(api, 'async_post_request', post_request_skelordning)
            result = await api.get_garbage_data('test-address')
            assert result == [
                {'Materiel': 'Skelordning 240 L Dobbeltbeholder - Mad og Rest ( Vis vejninger )',
                 'Tømningsdag': dt.date(2026, 12, 21)},
                {'Materiel': 'Skelordning 240 L Enkeltbeholder - Ekstra - Restaffald ( Vis vejninger )',
                 'Tømningsdag': dt.date(2026, 12, 21)},
                {'Materiel': 'Skelordning 240 L Genbrugsbeholder, genbrugsplads, miljøøer m.v.',
                 'Tømningsdag': dt.date(2026, 12, 21)},
            ]


@pytest.mark.asyncio
@freeze_time('2026-12-11')
async def test_ikastbrande_extra_restaffald_is_a_fraction(capsys, monkeypatch):
    """The extra residual-waste container must reach the sensors."""
    with capsys.disabled():
        async with ClientSession() as session:
            gc = GarbageCollection('Ikast-Brande', session=session, fail=True)

            async def get_data(address_id):
                return [
                    {'Materiel': 'Skelordning 240 L Dobbeltbeholder - Mad og Rest ( Vis vejninger )',
                     'Tømningsdag': dt.date(2026, 12, 21)},
                    {'Materiel': 'Skelordning 240 L Enkeltbeholder - Ekstra - Restaffald ( Vis vejninger )',
                     'Tømningsdag': dt.date(2026, 12, 21)},
                    {'Materiel': 'Skelordning 240 L Genbrugsbeholder, genbrugsplads, miljøøer m.v.',
                     'Tømningsdag': dt.date(2026, 12, 21)},
                ]
            monkeypatch.setattr(gc._api, 'get_garbage_data', get_data)
            pickups = await gc.get_pickup_data('test-address')

            assert set(pickups) == {'restaffaldmadaffald', 'restaffald', 'plastmdkglasmetal', 'next_pickup'}
            assert pickups['restaffald'].date == dt.date(2026, 12, 21)
            assert pickups['restaffald'].description == \
                'Skelordning 240 L Enkeltbeholder - Ekstra - Restaffald ( Vis vejninger )'
            assert pickups['next_pickup'].date == dt.date(2026, 12, 21)
            assert pickups['next_pickup'].group == ['plastmdkglasmetal', 'restaffald', 'restaffaldmadaffald']


@pytest.mark.asyncio
async def test_retry_keeps_caller_session(capsys):
    """A retry must not close the caller's session (issue #467).

    The Home Assistant coordinator passes its own aiohttp session; closing
    and replacing it on a failed request makes HA log a frame warning.
    """
    with capsys.disabled():
        class FakeResponse:
            status = 200

            async def json(self):
                return {'ok': True}

        class FakeRequestContext:
            def __init__(self, session):
                self.session = session

            async def __aenter__(self):
                self.session.calls += 1
                if self.session.calls == 1:
                    raise asyncio.TimeoutError
                return FakeResponse()

            async def __aexit__(self, *args):
                return False

        class FakeSession:
            def __init__(self):
                self.calls = 0
                self.closed = False

            def request(self, *args, **kwargs):
                return FakeRequestContext(self)

            async def close(self):
                self.closed = True

        session = FakeSession()
        api = AffaldDKAPIBase('test', session=session)
        result = await api.async_get_request('https://example.invalid/data')

        assert result == {'ok': True}
        assert session.calls == 2            # first attempt timed out, second succeeded
        assert session.closed is False       # caller's session left open
        assert api.session is session


@pytest.mark.asyncio
@freeze_time("2026-05-20")
@pytest.mark.parametrize("name, address, address_id, fixture, expected", [
    ('Hedensted', ('8723', 'Skolegade', '1'), '17658', 'hedensted_skolegade_2026.pdf',
     {'genbrug', 'restaffaldmadaffald', 'storskrald', 'next_pickup'}),
    ('Ringsted', ('4100', 'Sct Bendtsgade', '1'), '25833', 'ringsted_raadhus_2026.pdf',
     {'plastmadkarton', 'restaffald', 'madaffald', 'pappapir', 'metalglas', 'next_pickup'}),
])
async def test_RenowebPdf(capsys, monkeypatch, name, address, address_id, fixture, expected):
    with capsys.disabled():
        async with ClientSession(trust_env=True) as session:
            gc = GarbageCollection(name, session=session, fail=True)
            address_list = await gc.get_address_list(*address)
            assert address_id in [gc._api.address_list[a]['id'] for a in address_list]
            await assert_add_list(gc, address_list)

            async def get_pdf_calendar(address_id, year):
                return parse_renoweb_pdf((datadir/fixture).read_bytes(), year) if year == 2026 else {}
            monkeypatch.setattr(gc._api, "get_pdf_calendar", get_pdf_calendar)

            pickups = await gc.get_pickup_data(address_id)
            assert set(pickups) == expected
            update_and_compare(f'{name}_renowebpdf', pickups, UPDATE)


class FakePdfSession:
    """Answers the GETs with the given bodies, and then keeps repeating the last."""
    def __init__(self, *bodies):
        self.bodies = list(bodies)
        self.status = 200

    def get(self, url, params=None, timeout=None):
        self.url, self.params = url, params
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def read(self):
        return self.bodies.pop(0) if len(self.bodies) > 1 else self.bodies[0]


@pytest.mark.asyncio
@freeze_time("2026-05-20")
async def test_renoweb_pdf_download(monkeypatch):
    async def no_sleep(delay):
        pass
    monkeypatch.setattr(asyncio, 'sleep', no_sleep)
    busy = b'%PDF-1.4'  # a "Teknisk fejl" PDF has no calendar in it
    session = FakePdfSession(busy, busy, (datadir/'hedensted_skolegade_2026.pdf').read_bytes())
    api = RenowebPdfAPI('hedensted', session=session)
    assert len(await api.get_pdf_calendar('17658', 2026)) == 26  # dates
    assert session.url == 'https://hedensted.renoweb.dk/Legacy/upload/calenderOut.aspx'
    assert session.params == {'adrid': '17658', 'year': '2026'}

    # An error must not end up as an empty calendar in the cache
    for error in (b'<!DOCTYPE html>', busy):
        api = RenowebPdfAPI('hedensted', session=FakePdfSession(error))
        with pytest.raises(AffaldDKNoConnection):
            await api.get_garbage_data('0000')
        assert api.pdf_cache == {}

    # Next year's calendar isn't published yet: keep this year's pickups
    this_year = (datadir/'hedensted_skolegade_2026.pdf').read_bytes()
    api = RenowebPdfAPI('hedensted', session=FakePdfSession(this_year, busy))
    assert len(await api.get_garbage_data('17658')) == 43


@pytest.mark.asyncio
async def test_renoweb_pdf_address_search(monkeypatch):
    api = RenowebPdfAPI('hedensted', session=object())
    searches = []

    async def post(url, para=None):
        searches.append(para['searchterm'])
        items = [{'value': '24192', 'label': 'Vestergade 5 D, 8723 Løsning (Ejd.nr. 1, BFE.nr. 2)'},
                 {'value': '1', 'label': 'Vestergade 5 D, 7171 Uldum (Ejd.nr. 1, BFE.nr. 2)'}]
        if 'Findes' in para['searchterm'] or para['searchterm'] == 'Kirkevej 5 D, 8723':
            items = [{'value': '0000', 'label': 'Ingen adresser fundet!'}]
        return {'d': json.dumps({'list': items})}
    monkeypatch.setattr(api, 'async_post_request', post)

    assert await api.get_address_list('8723', 'Vestergade', '5d') == ['Vestergade 5 D']
    assert await api.get_address('Vestergade 5 D') == ('24192', 'Vestergade 5 D')
    assert await api.get_address_list('8723', 'Findes ikke', '1') == []
    assert await api.get_address_list('8723', 'Kirkevej', '5D') == ['Vestergade 5 D']
    assert searches == ['Vestergade 5 d, 8723', 'Findes ikke 1, 8723', 'Findes ikke 1',
                        'Kirkevej 5 D, 8723', 'Kirkevej 5 D']
