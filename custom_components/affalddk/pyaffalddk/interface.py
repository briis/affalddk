import aiohttp
import asyncio
import base64
import datetime as dt
import logging
import re
import json
from html import unescape
from urllib.parse import urlparse, parse_qsl, quote
from bs4 import BeautifulSoup

from .affaldonline_pdf import parse_affaldonline_pdf
from .const import AV_ADRESSER, AV_ADRESSER_SOEG, AV_TOKEN, GH_API, DANISH_MONTHS
from .renoweb_pdf import parse_renoweb_pdf
MAX_RETRIES = 5
REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=30)

_LOGGER = logging.getLogger(__name__)


def clean_name(name):
    # removes everything from the last comma if postalcode in last part
    return re.sub(r',\s*\d{4}.*$', '', name)


def split_housenumber(s):
    if ',' in s:
        num, char = s.split(',')
        return int(num), char.strip()
    match = re.match(r'^(\d+)([a-zA-Z]*)$', s)
    if match:
        num = int(match.group(1))
        char = match.group(2)
        return num, char
    return int(s), ''


def en_month(date_str):
    for dk_month, en_month in DANISH_MONTHS.items():
        if dk_month in date_str:
            return date_str.replace(dk_month, en_month)
    return date_str


class AffaldDKNotSupportedError(Exception):
    """Raised when the municipality is not supported."""


class AffaldDKNotValidAddressError(Exception):
    """Raised when the address is not found."""


class AffaldDKNoConnection(Exception):
    """Raised when no data is received."""


class AffaldDKGarbageTypeNotFound(Exception):
    """Raised when new garbage type is detected."""


class AffaldDKAPIBase:
    """Base class for the API."""

    def __init__(self, municipality_id, session=None) -> None:
        """Initialize the class."""
        self.municipality_id = municipality_id
        self.session = session
        self.address_list = {}
        if self.session is None:
            self.session = aiohttp.ClientSession()

    @property
    def today(self) -> dt.date:
        """Today - the provider outlives the day it was created, so do not cache it."""
        return dt.date.today()

    @property
    def year(self) -> int:
        """Current year, see today."""
        return self.today.year

    async def get_address(self, address_name):
        if address_name in self.address_list:
            return self.address_list[address_name]['id'], address_name
        return None, None

    async def get_av_address_list(self, zipcode, street, house_number, code=None):
        """Address search through Klimadatastyrelsens Adressevælger.

        Replaces the retired DAWA service. The AV search is relevance-based
        and caps at 200 hits (maksimum), so a street-wide search returns the
        most relevant addresses rather than every address on the street.
        """
        para = {
            'vejnavn': street,
            'postnummer': str(zipcode),
            'maksimum': '200',
            'token': AV_TOKEN,
        }
        if house_number:
            para['husnummer'] = house_number
        if code is not None:
            para['kommunekode'] = f'{code:04d}'
        data = await self.async_get_request(AV_ADRESSER_SOEG, para=para)
        self.address_list = {}
        for item in data.get('fund', []):
            if item.get('type') != 'adresse':
                continue
            self.update_address_list(item, 'titel', 'id')
        return list(self.address_list.keys())

    async def get_av_item(self, address_id):
        """Look up one DAR adresse by id through the Adressevælger."""
        url = f'{AV_ADRESSER}/{address_id}'
        data = await self.async_get_request(url, para={'token': AV_TOKEN})
        return data.get('adresse', {})

    async def get_av_kvhx(self, address_id):
        """Build the 19-char kvhx key from Adressevælger id-lookup fields.

        Layout: kommunekode(4) vejkode(4) husnr(4) etage(3) doer(4),
        right-justified in each field with '_' padding, blank fields empty.
        """
        adresse = await self.get_av_item(address_id)
        husnummer = adresse.get('husnummer', {}) or {}
        komdel = husnummer.get('navngivenvejkommunedel', {}) or {}
        kode = komdel.get('kommune') or ''
        vejkode = komdel.get('vejkode') or ''
        husnr = husnummer.get('husnummertekst') or ''
        etage = adresse.get('etagebetegnelse') or ''
        doer = adresse.get('doerbetegnelse') or ''
        return (f'{kode:_>4}{vejkode:_>4}{husnr:_>4}{etage:_>3}{doer:_>4}'), adresse

    async def get_item(self, code, address_id):
        """Address attributes by id, via the Adressevælger.

        Returns the flat keys the provider backends expect (DAWA mini
        naming): husnr, vejnavn, postnr.
        """
        adresse = await self.get_av_item(address_id)
        husnummer = adresse.get('husnummer', {}) or {}
        postnummer = husnummer.get('postnummer', {}) or {}
        return {
            'husnr': husnummer.get('husnummertekst'),
            'vejnavn': husnummer.get('vejnavn'),
            'postnr': postnummer.get('postnr'),
        }

    async def get_kvhx(self, code, address_name):
        """Build the kvhx key for an address name, via the Adressevælger."""
        item = self.address_list.get(address_name)
        if item:
            kvhx, _adresse = await self.get_av_kvhx(item['id'])
            return kvhx, address_name

    def update_address_list(self, item, name_key, id_key):
        name = clean_name(item[name_key])
        if name in self.address_list:
            name += ' *'
            while name in self.address_list:
                name += '*'
        self.address_list[name] = {'id': item[id_key], 'fullname': item[name_key]}

    async def async_get_request(self, url, headers=None, pre_headers={}, para=None, as_json=True, new_session=False):
        return await self.async_api_request('GET', url, headers, pre_headers, para, as_json, new_session)

    async def async_post_request(self, url, headers={"Content-Type": "application/json"}, pre_headers={}, para=None, as_json=True, new_session=False):
        return await self.async_api_request('POST', url, headers, pre_headers, para, as_json, new_session)

    async def async_postform_request(self, url, headers={"Content-Type": "application/x-www-form-urlencoded"}, pre_headers={}, para=None, as_json=True, new_session=False):
        return await self.async_api_request('POSTform', url, headers, pre_headers, para, as_json, new_session)

    async def async_api_request(self, method, url, headers, pre_headers={}, para=None, as_json=True, new_session=False):
        """Make an API request."""

        if new_session:
            session = aiohttp.ClientSession()
        else:
            session = self.session

        data = None
        if method == 'POST':
            json_input = para
            data_input = None
            params_input = None
        elif method == 'POSTform':
            method = 'POST'
            json_input = None
            data_input = para
            params_input = None
        else:
            json_input = None
            data_input = None
            params_input = para

        if pre_headers:
            async with session.request('OPTIONS', url, headers=pre_headers, timeout=REQUEST_TIMEOUT) as response:
                response.raise_for_status()

        retry_count = 0
        initial_delay = 0.1
        while retry_count < MAX_RETRIES:
            try:
                async with session.request(method, url, headers=headers, json=json_input, params=params_input, data=data_input, timeout=REQUEST_TIMEOUT) as response:
                    if response.status == 200:
                        data = await response.json() if as_json else await response.text()
                        if new_session:
                            await session.close()
                        return data

                    if response.status == 400:
                        if new_session:
                            await session.close()
                        raise AffaldDKNotSupportedError(
                            "Municipality not supported")

                    if response.status == 404:
                        if new_session:
                            await session.close()
                        raise AffaldDKNotSupportedError(
                            "Municipality not supported")

                    if response.status == 503:
                        raise AffaldDKNoConnection(
                            "System API is currently not available")

                    raise AffaldDKNoConnection(
                        f"Error {response.status} from {url}")

            except (AffaldDKNoConnection, asyncio.TimeoutError):
                if retry_count < MAX_RETRIES - 1:
                    delay = initial_delay * (2 ** retry_count)  # Exponential backoff
                    _LOGGER.warning(f"Retry {retry_count + 1}/{MAX_RETRIES} in {delay:.2f} seconds...")
                    await asyncio.sleep(delay)
                    retry_count += 1
                    if new_session:
                        await session.close()
                        session = aiohttp.ClientSession()
                else:
                    if new_session:
                        await session.close()
                    raise  # Re-raise the last exception if all retries fail

        if new_session:
            await session.close()


class AffaldKKAPI(AffaldDKAPIBase):
    # affald.kk.dk API
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.url_data = 'https://affald.kk.dk/din-kalender'
        self.url_search = 'https://datascience.kk.dk/affaldkbh/adresse/address'

    async def get_address_list(self, zipcode, street, house_number):
        para = {'searchQuery': f'{street} {house_number}'}
        data = await self.async_postform_request(self.url_search, para=para)
        self.address_list = {}
        for item in data['addresses']:
            if item['postalCode'] is None or str(zipcode) in item['postalCode']:
                self.update_address_list(item, 'searchQuery', 'searchQuery')
        return list(self.address_list.keys())

    async def get_address(self, address_name):
        para = {'searchQuery': address_name + ' '}
        data = await self.async_postform_request(self.url_search, para=para)
        item = data['addresses'][0]
        return item['id'], item['searchQuery'].strip()

    async def get_garbage_data(self, address_id):
        para = {'address_id': address_id}
        htm = await self.async_get_request(self.url_data, para=para, as_json=False)

        soup = BeautifulSoup(htm, 'html.parser')
        calendar_waste_dates = soup.find_all('div', class_='calendar-waste-date')
        data = []
        for date_div in calendar_waste_dates:
            text = date_div.find('div', class_='date').get_text(strip=False)
            lines = [line.strip() for line in text.split('\n') if line.strip()]
            date_str = en_month(lines[0].split(',')[1].strip().lower())
            for fraction in lines[1:]:
                data.append({'date': date_str, 'fraction': fraction})
        return data


class NemAffaldAPI(AffaldDKAPIBase):
    # NemAffaldService API
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._token = None
        self._id = None
        self.street = None
        self.base_url = f'https://nemaffaldsservice.{self.municipality_id}.dk'

    @property
    async def token(self):
        if self._token is None:
            await self._get_token()
        return self._token

    async def _get_token(self):
        data = ''
        async with self.session.get(self.base_url) as response:
            data = await response.text()

        if data:
            match = re.search(
                r'name="__RequestVerificationToken"\s+[^>]*value="([^"]+)"', data)
            if match:
                self._token = match.group(1)

    async def get_address_list(self, zipcode, street, house_number):
        url = self.base_url + '/WasteHome/AddressByTerm'
        para = {'term': f'{street} {house_number}'.strip(), 'limit': 100}
        data = await self.async_get_request(url, para=para, as_json=False)
        data = json.loads(data)
        self.address_list = {}
        for item in data:
            self.update_address_list(item, 'label', 'Id')
        return list(self.address_list.keys())

    async def get_address(self, address_name):
        url = f"{self.base_url}/WasteHome/SearchCustomerRelation"
        data = {'__RequestVerificationToken': await self.token, 'SearchTerm': address_name}
        async with self.session.post(url, data=data) as response:
            if len(response.history) > 1:
                o = urlparse(response.history[1].headers['Location'])
                id = dict(parse_qsl(o.query))['customerId']
                return id, address_name
        return None, None

    async def async_get_ical_data(self, customerid):
        ics_data = ''
        data = {'customerId': customerid, 'type': 'ics'}
        async with self.session.get(f"{self.base_url}/Calendar/GetICaldendar", data=data) as response:
            ics_data = await response.text()
        return ics_data

    async def get_garbage_data(self, address_id):
        return await self.async_get_ical_data(address_id)


class VestForAPI(AffaldDKAPIBase):
    # Vest Forbrænding API
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.baseurl = "https://selvbetjening.vestfor.dk"
        self.url_data = self.baseurl + "/Home/MinSide"
        self.url_search = self.baseurl + "/Adresse/AddressByName"

    async def get_address_list(self, zipcode, street, house_number):
        para = {'term': f'{street} {house_number}'.strip(), 'numberOfResults': 100}
        data = await self.async_get_request(self.url_search, para=para)
        self.address_list = {}
        for item in data:
            if str(zipcode) in item['Postnr']:
                self.update_address_list(item, 'FuldtVejnavn', 'Id')
        return list(self.address_list.keys())

    async def get_garbage_data(self, address_id):
        para = {'address-selected-id': address_id}
        _ = await self.async_get_request(self.url_data, para=para, as_json=False)
        url = 'https://selvbetjening.vestfor.dk/Adresse/ToemmeDates'
        para = {
            'start': str(self.today + dt.timedelta(days=-1)),
            'end': str(self.today + dt.timedelta(days=6*30))
            }
        data = await self.async_get_request(url, para=para)
        return data


class PerfectWasteAPI(AffaldDKAPIBase):
    # Perfect Waste API
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.baseurl = "https://europe-west3-perfect-waste.cloudfunctions.net"
        self.url_data = self.baseurl + "/getAddressCollections"
        self.url_search = self.baseurl + "/searchExternalAddresses"

    async def get_address_list(self, zipcode, street, house_number):
        para = {'data': {
            "query": f"{street} {house_number}".strip(),
            "municipality": self.municipality_id,
            "page": 1, "onlyManual": False
            }}

        page = await self.async_post_request(self.url_search, para=para)
        data = page['result']
        while len(page['result']) == 30:
            para['data']['page'] += 1
            page = await self.async_post_request(self.url_search, para=para)
            data += page['result']
        self.address_list = {}
        for item in data:
            if str(zipcode) in item['displayName']:
                self.update_address_list(item, 'displayName', 'addressID')
        return list(self.address_list.keys())

    async def save_to_db(self, address_id):
        url = self.baseurl + '/fetchAddressAndSaveToDb'
        para = {"data": {
            "addressID": address_id, "municipality": self.municipality_id,
            "caretakerCode": None, "isCaretaker": None}}
        await self.async_post_request(url, para=para)

    async def get_garbage_data(self, address_id):
        body = {"data": {
            "addressID": address_id,
            "municipality": self.municipality_id
            }}
        data = await self.async_post_request(self.url_data, para=body)
        return data["result"]


class RenowebghAPI(AffaldDKAPIBase):
    # Renoweb servicegh API
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.url_data = "https://servicesgh.renoweb.dk/v1_13/"
        self.uuid = base64.b64decode(GH_API).decode('utf-8')
        self.headers = {'Accept-Encoding': 'gzip'}

    async def get_address_list(self, zipcode, street, house_number):
        road_id = await self.get_road(zipcode, street)
        if road_id:
            url = self.url_data + 'GetJSONAdress.aspx'
            para = {'apikey': self.uuid, 'municipalitycode': self.municipality_id, 'roadid': road_id}
            if house_number:
                para['streetBuildingIdentifier'] = house_number
            data = await self.async_get_request(url, para=para, headers=self.headers)
            self.address_list = {}
            for item in data['list']:
                if str(zipcode) in item['presentationString']:
                    self.update_address_list(item, 'presentationString', 'id')
            return list(self.address_list.keys())
        return []

    async def get_road(self, zipcode, street):
        url = self.url_data + 'GetJSONRoad.aspx'
        data = {
            'apikey': self.uuid, 'municipalitycode': self.municipality_id,
            'roadname': street
        }
        js = await self.async_get_request(url, para=data, headers=self.headers)
        for item in js['list']:
            if str(zipcode) in item['name']:
                return item['id']
        return None

    async def get_garbage_data(self, address_id, fullinfo=0, shared=0):
        url = self.url_data + 'GetJSONContainerList.aspx'
        data = {
            'apikey': self.uuid, 'municipalitycode': self.municipality_id,
            'adressId': address_id, 'fullinfo': fullinfo, 'supportsSharedEquipment': shared,
            }
        js = await self.async_get_request(url, para=data, headers=self.headers)
        if js:
            return js['list']
        return []


class AffaldOnlineAPI(AffaldDKAPIBase):
    # Affald online / Renoweb API
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.url_base = "https://www.affaldonline.dk/api/address/"
        uuid = base64.b64decode(self.municipality_id).decode('utf-8')
        self.headers = {
            'X-Client-Provider': uuid,
            'X-Client-Type': 'Kunde app',
            'X-Client-Version': '22',
        }

    async def get_address_list(self, zipcode, street, house_number):
        para = {'q': f'{street} {house_number}'.strip(), 'page': 1}
        page = await self.async_get_request(self.url_base + 'search', para=para, headers=self.headers)
        data = page['results']
        while len(page['results']) == 50:
            para['page'] += 1
            page = await self.async_get_request(self.url_base + 'search', para=para, headers=self.headers)
            data += page['results']
        self.address_list = {}
        for item in data:
            if str(zipcode) in item['displayName']:
                self.update_address_list(item, 'displayName', 'addressId')
        return list(self.address_list.keys())

    async def get_garbage_data(self, address_id):
        para = {'groupBy': 'date', 'addressId': address_id}
        data = await self.async_get_request(self.url_base + 'collections', para=para, headers=self.headers)
        return data


class OpenExperienceAPI(AffaldDKAPIBase):
    # Open Experience API
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.url_base = f"https://{self.municipality_id}"

    async def get_address_list(self, zipcode, street, house_number):
        address = f'{street} {house_number}'.strip()
        url = self.url_base + f'search/address/{quote(address)}/limit/200'
        data = await self.async_get_request(url)
        self.address_list = {}
        for item in sorted(data['results'], key=lambda x: int(x["addressId"])):
            if str(zipcode) in item['displayName']:
                self.update_address_list(item, 'displayName', 'addressId')
        return list(self.address_list.keys())

    async def get_garbage_data(self, address_id):
        url = self.url_base + f'address/{address_id}/collections'
        data = await self.async_get_request(url)
        return data


class OpenExperienceLiveAPI(AffaldDKAPIBase):
    # Open Experience API
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.url_base = "https://live.affaldsapi.dk/"
        uuid = base64.b64decode(self.municipality_id[1:]).decode('utf-8')
        self.headers = {'X-Auth-Token': uuid}
        self.mid = self.municipality_id[0]

    async def get_address_list(self, zipcode, street, house_number):
        address = f'{street} {house_number}'.strip()
        url = self.url_base + f'address/v1/search/{self.mid}/{quote(address)}/100'
        data = await self.async_get_request(url, headers=self.headers)
        self.address_list = {}
        for item in sorted(data, key=lambda x: int(x["id"])):
            if str(zipcode) in item['name']:
                self.update_address_list(item, 'name', 'id')
        return list(self.address_list.keys())

    async def get_garbage_data(self, address_id):
        url = self.url_base + f'arrangements/v1/collections/calendar/{self.mid}/{address_id}'
        data = await self.async_get_request(url, headers=self.headers)
        return data


class ProvasAPI(AffaldDKAPIBase):
    # Provas API (Haderslev)
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.url_base = "https://platform-api.wastehero.io/api-crm-portal/v1/"
        self._token = None
        self.pre_headers = {
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "x-api-key",
            "Referer": "https://provas-portal.wastehero.io/",
            "Origin": "https://provas-portal.wastehero.io",
        }

    @property
    async def token(self):
        if not self._token:
            vars = {"username": "", "password": ""}
            url = self.url_base + 'company/provas-portal.wastehero.io/login'
            data = await self.async_post_request(url, para=vars)
            self._token = data.get('token')
        return self._token

    async def get_address_list(self, zipcode, street, house_number):
        headers = {'X-API-Key': await self.token}
        address = f'{street} {house_number}, {zipcode}'.strip()
        url = self.url_base + 'property/'
        data = await self.async_get_request(url, para={'search': address, 'limit': 100}, headers=headers, pre_headers=self.pre_headers)
        self.address_list = {}
        for item in data:
            item['name'] = item['location']['name']
            if str(zipcode) in item['name']:
                self.update_address_list(item, 'name', 'id')
        return list(self.address_list.keys())

    async def get_garbage_data(self, address_id):
        headers = {'X-API-Key': await self.token}
        url = self.url_base + f'property/{address_id}/collection_log'
        params = {
            'from_date': str(self.today + dt.timedelta(days=-1)),
            'to_date': str(self.today + dt.timedelta(days=60))
        }
        data = await self.async_get_request(url, para=params, headers=headers, pre_headers=self.pre_headers)
        return data


class RenoDjursAPI(AffaldDKAPIBase):
    # Reno Djurs API
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.url_base = "https://minside.renodjurs.dk"

    async def get_address_list(self, zipcode, street, house_number):
        address = f'{street} {house_number}*, {zipcode}'.strip()
        url = self.url_base + '/Default.aspx/GetAddress'
        data = await self.async_post_request(url, para={'address': address.strip()})
        self.address_list = {}
        for item in data['d']:
            if str(zipcode) in item['label']:
                self.update_address_list(item, 'label', 'value')
        return list(self.address_list.keys())

    async def get_garbage_data(self, address_id):
        url =  f'{self.url_base}/Ordninger.aspx?id={address_id}'
        data = await self.async_get_request(url, as_json=False)
        soup = BeautifulSoup(data, "html.parser")
        table = soup.find("table", class_="table--compact")

        headers = [th.get_text(strip=True) for th in table.find("thead").find_all("th")]
        rows = []
        for tr in table.find("tbody").find_all("tr"):
            td = tr.find_all("td")
            if len(td) == len(headers):
                row_data = {h: td.get_text(strip=True) for h, td in zip(headers, td, strict=True)}
                if row_data['Næste tømningsdag']:
                    rows.append(row_data)
        return rows


class AffaldWebAPI(AffaldDKAPIBase):
    # Herning API
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.url_base = "https://affaldsweb.net/affaldweb"
        self.url_search = "https://affaldsweb.net/dagrenovation/find_veje.php"

    async def get_address_list(self, zipcode, street, house_number):
        address = f'{street} {house_number}'.strip()
        letters_encoded = quote(address.encode('windows-1252'))

        url = f"{self.url_search}?getCountriesByLetters=1&letters={letters_encoded}"
        headers = {
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64; rv:139.0) Gecko/20100101 Firefox/139.0",
        }
        data = await self.async_post_request(url, headers=headers, as_json=False)
        self.address_list = {}
        for line in data.split('|'):
            if line:
                id, name = line.split('###')
                self.update_address_list({'name': name, 'id': id}, 'name', 'id')
        return list(self.address_list.keys())

    async def get_garbage_data(self, address_id):
        url = self.url_base + '/ruter.php'
        params = {"ejdnr": address_id}
        headers = {
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64; rv:139.0) Gecko/20100101 Firefox/139.0",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        }
        data = await self.async_get_request(url, para=params, headers=headers, as_json=False)

        soup = BeautifulSoup(data, "html.parser")
        route_cards = soup.find_all("div", class_="route-card")

        # Extract data from each card
        data = []
        for card in route_cards:
            fraction = card.find("div", class_="route-title").get_text(strip=True)
            day = card.find("div", class_="day-name").get_text(strip=True)
            week_info = card.find("div", class_="day-box").find("div", recursive=False).find_next_sibling("div").get_text(strip=True)
            data.append({'fraction': fraction, 'day': day, 'weeks': self.get_weeks(week_info)})
        return data

    def get_weeks(self, rest):
        weeks = []
        if 'Ugenumre:' in rest:
            # Week numbers are ISO weeks, so the year to pair with them is the ISO
            # year, not the calendar year - they differ around New Year (week 1 of
            # 2026 starts 29-12-2025 and week 53 of 2026 ends 03-01-2027).
            iso_year, this_week = self.today.isocalendar()[:2]
            for w in rest.split('Ugenumre:')[1].split(','):
                if int(w) < this_week:
                    weeks.append([int(w), iso_year + 1])
                else:
                    weeks.append([int(w), iso_year])
        elif 'ulige' in rest.lower():
            weeks.append([-1, self.year])
        else:
            weeks.append([-2, self.year])
        return weeks


class AffaldOnlineWeb(AffaldDKAPIBase):
    # Affald online / Renoweb web scraping API

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.url_base = f'https://www.affaldonline.dk/kalender/{self.municipality_id}'

    async def get_address_list(self, zipcode, street, house_number):
        self.address_list = {}
        url = f"{self.url_base}/acCal.php"
        addresses = json.loads(await self.async_get_request(url, para={'term': street.strip()}, as_json=False))

        if addresses and 'values' in addresses[0]:
            # Newer affaldonline installs return full address entries directly;
            # the pipe separated "values" field is the id posted to showInfo.php.
            # Layout: vejnavn|husnr|bogstav|etage|sidedør|postnr|postdist|...
            # The street search caps its hits, so narrow it by house number.
            if house_number:
                narrow = json.loads(await self.async_get_request(url, para={'term': f'{street} {house_number}'.strip()}, as_json=False))
                if narrow:
                    addresses = narrow
            for address in addresses:
                parts = address.get('values', '').split('|')
                if len(parts) < 7 or str(zipcode) not in str(parts[5]):
                    continue
                number = f'{parts[1]} {parts[2]}'.strip()
                if house_number and house_number not in number:
                    continue
                item = {'name': address['value'], 'id': address['values']}
                self.update_address_list(item, 'name', 'id')
            return list(self.address_list.keys())

        # Older installs list streets only, then house numbers via husnrCal.php.
        url = f"{self.url_base}/husnrCal.php"
        for street_item in addresses:
            if str(zipcode) not in str(street_item['postnr']):
                continue
            params = {
                'vejnavn': street_item['vejnavn'],
                'postnr': street_item['postnr'],
            }
            data = await self.async_get_request(url, para=params, as_json=False)
            soup = BeautifulSoup(data, "html.parser")
            for opt in soup.select("select#SelHusNr option"):
                number = opt.text.strip()
                if house_number in number:
                    item = {
                        'name': f"{street_item['vejnavn']} {number}, {street_item['postnr']} {street_item['Bynavn']}",
                        'id': opt["value"]
                    }
                    self.update_address_list(item, 'name', 'id')
        return list(self.address_list.keys())

    async def get_garbage_data(self, address_id):
        url = self.url_base + '/showInfo.php'
        data = await self.async_postform_request(url, para={'values': address_id}, as_json=False)

        soup = BeautifulSoup(data, "html.parser")
        table = soup.find("table")
        results = []
        # The fraction cell contains a nested table; only the outer table's
        # direct rows carry the date/fraction pair (recursive=False).
        for row in table.find_all("tr", recursive=False):
            cols = row.find_all("td", recursive=False)
            if len(cols) == 2:
                date = cols[0].get_text(strip=True)
                for desc in cols[1].get_text(strip=True).split(', '):
                    results.append({
                        'Materiel': desc.strip(),
                        'Tømningsdag': self.get_next_upcoming_date(date)
                        })
        return results

    def get_next_upcoming_date(self, date_str):
        current_year = self.today.year
        candidates = []

        for part in date_str.split(','):
            part = part.strip()
            try:
                # Parse as this year first
                dt_this_year = dt.datetime.strptime(f"{part}-{current_year}", "%d-%m-%Y").date()
                if dt_this_year >= self.today:
                    candidates.append(dt_this_year)
                else:
                    # If in the past, add with next year
                    dt_next_year = dt.datetime.strptime(f"{part}-{current_year + 1}", "%d-%m-%Y").date()
                    candidates.append(dt_next_year)
            except ValueError:
                continue
        return min(candidates) if candidates else None


class PdfCalendarMixin:
    """Garbage data for the providers whose only data source is a PDF per year.

    The PDF is made for print and rarely changes, so each parsed year is cached
    and only fetched again after PDF_REFRESH (the servers send no ETag/Last-Modified).
    Providers implement get_pdf_calendar(address_id, year) -> {date: {fraction}}.
    """
    PDF_REFRESH = dt.timedelta(days=7)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.pdf_cache = {}  # (address_id, year) -> (fetch date, {date: {fraction}})

    async def get_garbage_data(self, address_id):
        today = dt.date.today()
        results = []
        for year in [today.year, today.year + 1]:
            fetched, calendar = self.pdf_cache.get((address_id, year), (None, None))
            if fetched is None or today - fetched >= self.PDF_REFRESH:
                try:
                    calendar = await self.get_pdf_calendar(address_id, year)
                except (AffaldDKNoConnection, ValueError):
                    if year == today.year:
                        raise
                    calendar = {}  # next year's calendar is published late in the year
                self.pdf_cache[(address_id, year)] = (today, calendar)
            for date, fractions in calendar.items():
                for fraction in fractions:
                    results.append({'Materiel': fraction, 'Tømningsdag': date})
        return results


class AffaldOnlinePdfAPI(PdfCalendarMixin, AffaldOnlineWeb):
    # Affald online web calendar, where the only data source is a PDF per year.
    async def get_pdf_calendar(self, address_id, year):
        url = self.url_base + '/showInfo.php'
        data = await self.async_postform_request(url, para={'values': address_id}, as_json=False)
        match = re.search(r"showToemCal\.php\?([^'\"]+)", data)
        if not match:
            raise AffaldDKNoConnection("No calendar link in showInfo.php response")
        # The link is HTML-escaped in the page (&amp;forbid=...), and the escaped
        # names reach showToemCal.php as unknown parameters: it then answers
        # 200 with a generic "no pickup dates" PDF instead of this address's
        # calendar, so unescape before splitting the query.
        params = dict(parse_qsl(unescape(match.group(1))), year=str(year))
        async with self.session.get(self.url_base + '/showToemCal.php', params=params, timeout=REQUEST_TIMEOUT) as response:
            pdf = await response.read()
        if response.status != 200 or not pdf.startswith(b'%PDF'):
            _LOGGER.debug("No affaldonline calendar PDF for %s %s (status %s, %s bytes)",
                          address_id, year, response.status, len(pdf))
            return {}  # next year's calendar is published late in the year
        calendar = parse_affaldonline_pdf(pdf, year)
        if not calendar:
            _LOGGER.debug("Empty affaldonline calendar for %s %s (%s bytes)",
                          address_id, year, len(pdf))
        return calendar


class RenowebPdfAPI(PdfCalendarMixin, AffaldDKAPIBase):
    # RenoWeb municipalities that are closed in the servicesgh API (see
    # RenowebghAPI), but still publish the calendar PDF without MitID.
    # municipality_id is the renoweb.dk subdomain.
    PDF_ATTEMPTS = 4

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.url_base = f"https://{self.municipality_id}.renoweb.dk/Legacy"

    async def search_address(self, searchterm):
        url = self.url_base + '/JService.asmx/Adresse_SearchByString'
        data = await self.async_post_request(url, para={'searchterm': searchterm, 'addresswithmateriel': 0})
        # "Ingen adresser fundet!" is returned as an address with the id 0000
        return [item for item in json.loads(data['d']).get('list') or [] if item['value'] != '0000']

    async def get_address_list(self, zipcode, street, house_number):
        # The search needs a house number, with a space before the letter ("5 D")
        house_number = re.sub(r'^(\d+)\s*([a-zA-Z])', r'\1 \2', house_number or '')
        address = f'{street} {house_number}'.strip()
        self.address_list = {}
        # At most 20 addresses are returned, so let the server filter on zipcode.
        # That finds nothing at all for some streets, which do work without it.
        items = await self.search_address(f'{address}, {zipcode}') or await self.search_address(address)
        for item in items:
            if f', {zipcode} ' in item['label']:
                self.update_address_list(item, 'label', 'value')
        return list(self.address_list.keys())

    async def get_pdf_calendar(self, address_id, year):
        url = self.url_base + '/upload/calenderOut.aspx'
        params = {'adrid': address_id, 'year': str(year)}
        # Errors have status 200: an HTML page for an unknown address, and a PDF
        # saying "Teknisk fejl" when the server is busy, e.g. with another
        # request from us. Never return those as an empty calendar, as that
        # would be cached for PDF_REFRESH.
        for attempt in range(self.PDF_ATTEMPTS):
            if attempt:
                await asyncio.sleep(attempt)
            async with self.session.get(url, params=params, timeout=REQUEST_TIMEOUT) as response:
                pdf = await response.read()
            if response.status != 200 or not pdf.startswith(b'%PDF'):
                break
            calendar = parse_renoweb_pdf(pdf, year)
            if calendar is not None:
                return calendar
        raise AffaldDKNoConnection(
            f"No RenoWeb calendar PDF for {address_id} {year} (status {response.status}, {len(pdf)} bytes)")


class IkastBrandeAPI(AffaldDKAPIBase):
    # Ikast / Brande API
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.url_base = "https://skrald.ikast-brande.dk/Adresse"

    async def get_address_list(self, zipcode, street, house_number):
        address = f'{street} {house_number}'.strip()
        url = f"{self.url_base}/Typeahead"
        data = await self.async_post_request(url, para={'query': address.strip(), 'limit': 30000})
        self.address_list = {}
        for item in data:
            if str(zipcode) in item['Beliggenhed']:
                self.update_address_list(item, 'Beliggenhed', 'AdresseId')
        return list(self.address_list.keys())

    async def get_garbage_data(self, address_id):
        url = self.url_base + '/SubmitAdresse'
        params = {
            "hiddenPrevController": "Tomningsinfo",
            "hiddenPrevAction": "Index",
            "hiddenSiteType": "R",
            "hiddenId": address_id
        }

        data = await self.async_post_request(url, para=params, as_json=False)
        soup = BeautifulSoup(data, "html.parser")
        table = soup.find("table")
        header_row = table.find('tr')
        header_cells = header_row.find_all(['th', 'td'])
        headers = [cell.get_text(strip=True) for cell in header_cells]
        if headers[3] == 'Kommende tømninger':
            data = []
            for row in table.find_all('tr'):
                cells = row.find_all('td')
                if cells:
                    row_data = [cell.get_text(separator=' ', strip=True) for cell in cells]
                    if row_data[3]:
                        data.append({
                            'Materiel': row_data[0],
                            'Tømningsdag': self.get_next_upcoming_date(row_data[3])
                            })

            return data

    def get_next_upcoming_date(self, date_str):
        current_year = self.today.year
        candidates = []

        for part in date_str.split(','):
            # Ikast-Brande flags holiday collections with trailing asterisks
            # ("22-12*", "20-12****") - one star per affected pickup.
            part = part.strip().rstrip('*').strip()
            if not part:
                continue
            for year in (current_year, current_year + 1):
                try:
                    # Parse as this year first
                    candidate = dt.datetime.strptime(f"{part}-{year}", "%d-%m-%Y").date()
                except ValueError:
                    # 29-2 only exists in a leap year, so try the next one.
                    continue
                if candidate >= self.today:
                    candidates.append(candidate)
                    break
            else:
                _LOGGER.debug(f'Ikast-Brande: Cannot read collection date "{part}"')
        return min(candidates) if candidates else None


class RenoSydAPI(AffaldDKAPIBase):
    # Reno Syd API
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.url_base = "https://skoda-selvbetjeningsapi.renosyd.dk/api/v1"

    async def get_address_list(self, zipcode, street, house_number):
        return await self.get_av_address_list(zipcode, street, house_number)

    async def get_address(self, address_name):
        address_id = self.address_list.get(address_name, {}).get('id')
        if not address_id:
            return None, None
        kvhx, adresse = await self.get_av_kvhx(address_id)
        url = self.url_base + f'/adresser/{kvhx}/standpladser'
        data = await self.async_get_request(url)
        if data:
            return data[0]['nummer'], address_name
        return None, None

    async def get_garbage_data(self, address_id):
        url = f"{self.url_base}/toemmekalender?nummer={address_id}"
        data = await self.async_get_request(url)
        return data[0]["planlagtetømninger"]


class AarhusAffaldAPI(AffaldDKAPIBase):
    # Aarhus Forsyning API
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.url_data = "https://portal-api.kredslob.dk/api/calendar/address/"

    async def get_address_list(self, zipcode, street, house_number):
        return await self.get_av_address_list(zipcode, street, house_number)

    async def get_garbage_data(self, address_id):
        url = f"{self.url_data}{address_id}"
        data = await self.async_get_request(url)
        return data[0]["plannedLoads"]


class OdenseAffaldAPI(AffaldDKAPIBase):
    # Odense Renovation API
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.url_data = "https://mit.odenserenovation.dk/api/Calendar/GetICalCalendar?addressNo="
        self.url_search = "https://mit.odenserenovation.dk/api/Calendar/CommunicationHouseNumbers?addressString="

    async def get_address_list(self, zipcode, street, house_number):
        address = f'{street} {house_number}'.strip()
        url = f"{self.url_search}{quote(address)}"
        data = await self.async_get_request(url)
        self.address_list = {}
        for item in data:
            if str(zipcode) in item['PostCode']:
                self.update_address_list(item, 'FullAddress', 'AddressNo')
        return list(self.address_list.keys())

    async def async_get_ical_data(self, address_id):
        """Get data from iCal API."""
        url = f"{self.url_data}{address_id}"
        data = await self.async_get_request(url, as_json=False)
        return data

    async def get_garbage_data(self, address_id):
        return await self.async_get_ical_data(address_id)


class InfovisionAPI(AffaldDKAPIBase):
    # Kolding API
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.url_data = "https://koldingivapi.infovision.dk/api/publiccitizen/"
        self.headers = {
            'Accept': 'application/json, text/plain, */*',
            'publicAccessToken': '__NetDialogCitizenPublicAccessToken__',
            }

    async def get_address_list(self, zipcode, street, house_number):
        road_id = await self.get_road(zipcode, street)
        if road_id:
            url = self.url_data + f'address/info/road/{road_id}'
            data = await self.async_get_request(url, headers=self.headers)
            self.address_list = {}
            for item in data:
                if str(house_number) in item['addressString']:
                    self.update_address_list(item, 'addressString', 'addressGuid')
            return list(self.address_list.keys())
        return []

    async def get_road(self, zipcode, street):
        url = self.url_data + f'road/roadName/{quote(street)}'
        js = await self.async_get_request(url, headers=self.headers)
        for item in js:
            if str(zipcode) in item['postalCode']:
                return item['guid']
        return None

    async def get_garbage_data(self, address_id, fullinfo=0, shared=0):
        url = self.url_data + f'container/address/active/{address_id}'
        js = await self.async_get_request(url, headers=self.headers)
        # The endpoint groups containers per chain; flatten to the
        # per-container list the parser expects.
        containers = []
        for section in ('chainDetailsOwn', 'chainDetailsZero', 'chainDetailsUse'):
            for chain in (js or {}).get(section) or []:
                containers.extend(chain.get('containerDetails') or [])
        return containers


class WasteWatchAPI(AffaldDKAPIBase):
    # WasteWatch API (used by e.g. Tønder Forsyning).
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        waste_ids = {
            550: 'tonfor'
        }
        self.provider_id = waste_ids[self.municipality_id]
        self.url_base = f"https://wastewatch.forsyningonline.dk/prod/{self.provider_id}"

    async def get_address_list(self, zipcode, street, house_number):
        return await self.get_av_address_list(zipcode, street, house_number)

    async def get_address(self, address_name):
        address_id = self.address_list.get(address_name, {}).get('id')
        if not address_id:
            return None, None
        return address_id, address_name

    async def get_tonfor_url(self, road, number, letter, zipcode):
        url = 'https://www.tonfor.dk/affald/toemmedatoer/dine-toemmedatoer'
        params = {
            "postnr": zipcode, "vejnavn": road, "husnummer": number, "bogstav": letter,
            "Lavopslag": "Lav opslag"
        }
        data = await self.async_get_request(url, para=params, as_json=False)
        soup = BeautifulSoup(data, "html.parser")
        h2 = soup.find('h2')
        return h2.find_next('a', href=True)['href']

    async def get_garbage_data(self, address_id):
        item = await self.get_item(self.municipality_id, address_id)
        number, letter = split_housenumber(item['husnr'])
        road = item['vejnavn']
        zipcode = item['postnr']

        url = f"{self.url_base}?$filter=roadName eq '{road}' and houseNumber eq {number} and postCode eq '{zipcode}'"
        if letter:
            url += f"and Letter eq '{letter}'"
        data = await self.async_get_request(url, as_json=True)
        if not data.get("wastewatch", []) and self.provider_id == 'tonfor':
            url2 = await self.get_tonfor_url(road, number, '', zipcode) # seems to be an issue with tonfor.dk to get data from addresses with letters (Ludvig Andresensvej 12A for instance)
            if url != url2:
                data = await self.async_get_request(url2, as_json=True)
        return data.get("wastewatch", [])
