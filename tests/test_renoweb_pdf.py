"""Tests for the RenoWeb PDF calendar parser."""
import datetime as dt
import zlib
from collections import Counter
from pathlib import Path

import pytest

from custom_components.affalddk.pyaffalddk.renoweb_pdf import parse_renoweb_pdf

datadir = Path(__file__).parent / 'data'


def _pdf(content):
    """One page with a single content stream."""
    return (b'%PDF-1.4\n1 0 obj\n<< /Type/Page /Contents[2 0 R] >>\nendobj\n'
            b'2 0 obj\n<< /Filter/FlateDecode >>\nstream\n'
            + zlib.compress(content.encode('cp1252')) + b'\nendstream\nendobj\n%%EOF\n')


# Monday 5 and Tuesday 6 January 2026, with week number 2 after the Monday
GRID = ('BT 66 124 Td (Januar) Tj ET BT 24 197 Td (M) Tj 15 0 Td (5) Tj 101 0 Td (2) Tj '
        '-116 13.5 Td (T) Tj 14 0 Td (6) Tj ET\n')


def _icon(name, x, y):
    return f'q 11.3 0 0 -11.3 {x} {y} cm /{name} Do Q\n'


def test_parse_hedensted():
    calendar = parse_renoweb_pdf((datadir / 'hedensted_skolegade_2026.pdf').read_bytes(), 2026)
    assert Counter(f for fractions in calendar.values() for f in fractions) == {
        'Mad/rest': 26, 'Genbrug': 13, 'Storskrald': 4}
    assert min(calendar).month == 1 and max(calendar).month == 12


def test_parse_ringsted():
    """Several icons per date, a small legend and escaped parentheses."""
    calendar = parse_renoweb_pdf((datadir / 'ringsted_raadhus_2026.pdf').read_bytes(), 2026)
    assert Counter(f for fractions in calendar.values() for f in fractions) == {
        'Plast & Maddrikkekartoner': 27, 'Restaffald': 53, 'Papir/Pap': 26, 'Madaffald': 26,
        'Storskrald (kræver tilmelding)': 26, 'Glas/Metal': 4}


def test_wrong_year():
    with pytest.raises(ValueError, match='Weekday mismatch'):
        parse_renoweb_pdf((datadir / 'hedensted_skolegade_2026.pdf').read_bytes(), 2025)


def test_icon_names_come_from_the_legend(capsys):
    icons = _icon('I0', 20, 88) + _icon('I1', 125, 199.7) + _icon('I2', 112, 199.7) + _icon('I1', 125, 213.2)
    for first, second in [('Rest', 'Glas'), ('Glas', 'Rest')]:
        legend = (_icon('I1', 20, 573) + f'BT 37 570 Td ({first}) Tj ET\n'
                  + _icon('I2', 80, 573) + f'BT 97 570 Td ({second}) Tj ET\n')
        assert parse_renoweb_pdf(_pdf(GRID + legend + icons), 2026) == {
            dt.date(2026, 1, 5): {first, second}, dt.date(2026, 1, 6): {first}}
    assert capsys.readouterr().out == ''


def test_unknown_icon_is_reported(capsys):
    assert parse_renoweb_pdf(_pdf(GRID + _icon('I9', 125, 199.7)), 2026) == {}
    assert capsys.readouterr().out == 'missing: icon I9 is not defined by the legend in the RenoWeb PDF\n'


def test_no_calendar():
    assert parse_renoweb_pdf(_pdf('BT 20 99 Td (Afhentningskalender) Tj ET'), 2026) is None
