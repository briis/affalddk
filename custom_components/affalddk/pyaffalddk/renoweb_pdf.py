"""Parser for the RenoWeb Afhentningskalender PDF.

RenowebPdfAPI in interface.py fetches the PDF; everything about the PDF's
internal structure lives here. A pickup is only shown as an icon in the row of
its date. The icon names (I1, I2, ...) are numbered per PDF, so they mean
different things from one address to the next, also within a municipality. The
legend below the calendar is therefore the only valid icon -> fraction mapping.
"""
import datetime as dt
import re
import zlib

PDF_MONTHS = ["januar", "februar", "marts", "april", "maj", "juni", "juli",
              "august", "september", "oktober", "november", "december"]
PDF_WEEKDAY_LETTERS = "MTOTFLS"
PDF_OBJECT = re.compile(rb"(?:^|[\r\n])(\d+) 0 obj\b(.*?)endobj", re.S)
PDF_STREAM = re.compile(rb"stream\r?\n(.*)endstream", re.S)
PDF_PAGE = re.compile(rb"/Type\s*/Page\b")
PDF_CONTENTS = re.compile(rb"/Contents\s*(?:\[([^\]]*)\]|(\d+ 0 R))")
PDF_OP = re.compile(
    r"(?P<begin>\bBT\b)"
    r"|(?P<dx>-?[\d.]+) (?P<dy>-?[\d.]+) Td\b"
    r"|\((?P<text>(?:\\.|[^\\()])*)\) Tj"
    r"|(?P<x>-?[\d.]+) (?P<y>-?[\d.]+) cm /(?P<icon>I\d+) Do\b", re.S)
PDF_ROW_TOLERANCE = 5  # pt; icons sit 2-3 pt below their row's baseline, rows are 13.5 pt apart
PDF_LEGEND_GAP = 20  # pt; a legend label starts 12-17 pt right of its icon
PDF_COLUMN_WIDTH = 134  # pt; one month


def _page_ops(objects, page):
    """Positioned texts and icons of one page: [(kind, x, y, value)]."""
    ops = []
    match = PDF_CONTENTS.search(page)
    refs = re.findall(rb"(\d+) 0 R", match.group(1) or match.group(2)) if match else []
    for ref in refs:
        stream = PDF_STREAM.search(objects.get(int(ref), b""))
        if not stream:
            continue
        content = zlib.decompressobj().decompress(stream.group(1)).decode("cp1252", "replace")
        x = y = 0.0
        for op in PDF_OP.finditer(content):
            if op["begin"]:
                x = y = 0.0
            elif op["dx"]:  # Td moves relative to the previous Td
                x, y = x + float(op["dx"]), y + float(op["dy"])
            elif op["icon"]:
                ops.append(("I", float(op["x"]), float(op["y"]), op["icon"]))
            else:
                ops.append(("T", x, y, re.sub(r"\\(.)", r"\1", op["text"]).strip()))
    return ops


def _page_days(ops, year):
    """Position of every date on the page: [(x, y, date)]."""
    days = []
    month = letter = None
    for kind, x, y, value in ops:
        if kind != "T":
            continue
        if value.lower() in PDF_MONTHS:
            month = PDF_MONTHS.index(value.lower()) + 1
        elif len(value) == 1 and value in PDF_WEEKDAY_LETTERS:
            letter = (x, y, value)
        elif value.isdigit() and letter and month:
            # Only the digits right after a weekday letter are a day, the
            # others are week numbers.
            date = dt.date(year, month, int(value))
            if PDF_WEEKDAY_LETTERS[date.weekday()] != letter[2]:
                raise ValueError(f"Weekday mismatch for {date} in RenoWeb PDF")
            days.append((letter[0], letter[1], date))
            letter = None
    return days


def parse_renoweb_pdf(pdf, year):
    """Parse a RenoWeb calenderOut.aspx PDF into {date: {fraction, ...}}.

    Returns None if the PDF has no calendar in it, which is how a server error
    looks ("Teknisk fejl ved oprettelse af kalender"). Icons without a legend entry, or outside the calendar,
    are reported as missing instead of silently dropped.
    """
    objects = {int(m.group(1)): m.group(2) for m in PDF_OBJECT.finditer(pdf)}
    result, found_days = {}, False
    for page in objects.values():
        if not PDF_PAGE.search(page.split(b"stream", 1)[0]):
            continue
        ops = _page_ops(objects, page)
        days = _page_days(ops, year)
        found_days = found_days or bool(days)

        legend, icons = {}, []
        for kind, x, y, icon in ops:
            if kind != "I":
                continue
            labels = [(tx, value) for tkind, tx, ty, value in ops
                      if tkind == "T" and value and 0 < tx - x < PDF_LEGEND_GAP
                      and abs(ty - y) < PDF_ROW_TOLERANCE]
            below_calendar = days and y > max(day[1] for day in days) + PDF_ROW_TOLERANCE
            if below_calendar and labels:
                legend.setdefault(icon, set()).add(min(labels)[1])
            elif days and y > min(day[1] for day in days) - PDF_ROW_TOLERANCE:
                icons.append((x, y, icon))  # anything above is the page banner

        warned = set()
        for x, y, icon in icons:
            row = [day for day in days if 0 < x - day[0] < PDF_COLUMN_WIDTH
                   and abs(day[1] - y) < PDF_ROW_TOLERANCE]
            if row and icon in legend:
                result.setdefault(row[0][2], set()).update(legend[icon])
            elif icon not in warned:
                warned.add(icon)
                reason = "is not defined by the legend" if row else "is not next to a date"
                print(f"missing: icon {icon} {reason} in the RenoWeb PDF")
    return dict(sorted(result.items())) if found_days else None
