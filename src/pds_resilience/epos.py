"""Reads shop quantities from the public offtake report of the Kerala ePOS portal.

The portal is https://epos.kerala.gov.in. Its offtake report has one table per supply office and
month: one row per shop, and seven stock columns for each scheme and commodity.
"""

from __future__ import annotations

import re
import time
from html import unescape
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import numpy as np
import pandas as pd

REPORT_URL = "https://epos.kerala.gov.in/Offtake_Report.jsp"
DISTRICT_CODE = "21"  # Kozhikode

OFFICE_CODES = {"57": "CNK", "58": "CSK", "59": "TKD", "60": "KYD", "61": "VDK", "78": "TSY"}
"""ePOS code of each supply office and the depot that serves it."""

STOCK_COLUMNS = ("OB", "RECEIPT", "EXTRA", "MOVED", "TOTAL", "ISSUE", "CB")
_GRAIN = re.compile(r"RICE|CMR|WHEAT|\bRR\b|\bBR\b")
_SHOP_NUMBER = re.compile(r"\d{7}")


class ReportError(ValueError):
    """Raised when a report does not have the expected layout."""


def _cells(row: str) -> list[str]:
    cells = re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row, flags=re.S | re.I)
    return [re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", "", cell))).strip() for cell in cells]


def parse_offtake(html: str) -> pd.DataFrame:
    """Return the rice and wheat issued by, and delivered to, each shop in one report.

    Atta, sugar, pulses and kerosene are left out. The ``TOTAL`` commodity repeats the unfortified
    rice of the same scheme, so it is left out as well.
    """
    rows = [_cells(row) for row in re.findall(r"<tr.*?</tr>", html, flags=re.S | re.I)]
    header = next((i for i, row in enumerate(rows) if row[:1] == ["RAW RICE"]), None)
    if header is None or tuple(rows[header + 1][:7]) != STOCK_COLUMNS:
        raise ReportError("The offtake report does not have the expected columns.")
    width = len(STOCK_COLUMNS)
    grain = [i for i, name in enumerate(rows[header]) if _GRAIN.search(name.upper())]
    records = []
    for row in rows[header + 2 :]:
        if len(row) < 2 or not _SHOP_NUMBER.fullmatch(row[1]):
            continue
        values = np.array([float(cell or 0) for cell in row[2:]])
        stock = values[: len(values) // width * width].reshape(-1, width)[grain]
        issued = stock[:, STOCK_COLUMNS.index("ISSUE")].sum()
        delivered = stock[:, [1, 2]].sum()
        records.append((row[1], round(float(issued), 3), round(float(delivered), 3)))
    if not records:
        raise ReportError("The offtake report lists no shops.")
    return pd.DataFrame(records, columns=["epos_id", "issued_kg", "delivered_kg"])


def fetch_offtake(office: str, period: str, attempts: int = 6) -> pd.DataFrame:
    """Download and read the report of one supply office for one month (``YYYY-MM``)."""
    year, month = period.split("-")
    form = {"month": int(month), "year": year, "dist_code": DISTRICT_CODE, "tso_id": office}
    request = Request(REPORT_URL, data=urlencode(form).encode())
    for attempt in range(1, attempts + 1):
        try:
            with urlopen(request, timeout=200) as response:
                html = response.read().decode("utf-8", errors="replace")
        except HTTPError:
            raise  # The portal answered with a refusal, so asking again would not help.
        except (OSError, HTTPException):
            if attempt == attempts:
                raise
            time.sleep(5)  # The portal often drops connections.
        else:
            return parse_offtake(html).assign(office_code=office, period=period)
    raise AssertionError("unreachable")
