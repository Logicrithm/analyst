"""Place names and codes for Step 3b, from GeoNames (CC-BY 4.0) when it has been
downloaded (python tools/fetch_benchmarks.py geonames), else a small built-in list.

Everything is read from files on this computer; nothing is looked up online.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from analyst.vocab import PLACES as BUILT_IN

REFERENCE = Path(__file__).resolve().parents[1] / "external" / "reference"

# Short codes GeoNames doesn't use: Australian and Canadian state/province abbreviations.
EXTRA_CODES = {"nsw", "vic", "qld", "wa", "sa", "tas", "act", "nt",
               "on", "qc", "bc", "ab", "mb", "sk", "ns", "nb", "nl", "pe", "yt", "nu"}


@lru_cache(maxsize=1)
def place_names() -> frozenset[str]:
    """Lower-case names of countries, states/provinces and cities of 15,000+ people."""
    names = set(BUILT_IN)
    cities = REFERENCE / "cities15000" / "cities15000.txt"
    if cities.exists():
        with open(cities, encoding="utf-8") as fh:
            for line in fh:
                parts = line.split("\t")
                names.add(parts[1].lower())
                names.add(parts[2].lower())
    admin1 = REFERENCE / "admin1CodesASCII.txt"
    if admin1.exists():
        with open(admin1, encoding="utf-8") as fh:
            for line in fh:
                parts = line.split("\t")
                if len(parts) > 2:
                    names.add(parts[1].lower())
                    names.add(parts[2].lower())
    countries = REFERENCE / "countryInfo.txt"
    if countries.exists():
        with open(countries, encoding="utf-8") as fh:
            for line in fh:
                if not line.startswith("#"):
                    parts = line.split("\t")
                    if len(parts) > 4:
                        names.add(parts[4].lower())
    names.discard("")
    return frozenset(names)


@lru_cache(maxsize=1)
def major_place_names() -> frozenset[str]:
    """Countries and states/provinces only. Far fewer clashes with ordinary words than
    city names ('Male' is also the capital of the Maldives)."""
    from analyst.vocab import COUNTRIES, INDIAN_STATES

    names = set(COUNTRIES) | set(INDIAN_STATES)
    admin1 = REFERENCE / "admin1CodesASCII.txt"
    if admin1.exists():
        with open(admin1, encoding="utf-8") as fh:
            for line in fh:
                parts = line.split("\t")
                if len(parts) > 2:
                    names.update({parts[1].lower(), parts[2].lower()})
    countries = REFERENCE / "countryInfo.txt"
    if countries.exists():
        with open(countries, encoding="utf-8") as fh:
            for line in fh:
                if not line.startswith("#"):
                    parts = line.split("\t")
                    if len(parts) > 4:
                        names.add(parts[4].lower())
    return frozenset(names)


@lru_cache(maxsize=1)
def place_codes() -> frozenset[str]:
    """Lower-case ISO country codes (2 and 3 letters) and state codes such as TX, CA, QLD."""
    codes = set(EXTRA_CODES)
    countries = REFERENCE / "countryInfo.txt"
    if countries.exists():
        with open(countries, encoding="utf-8") as fh:
            for line in fh:
                if not line.startswith("#"):
                    parts = line.split("\t")
                    if len(parts) > 1:
                        codes.update({parts[0].lower(), parts[1].lower()})
    admin1 = REFERENCE / "admin1CodesASCII.txt"
    if admin1.exists():
        with open(admin1, encoding="utf-8") as fh:
            for line in fh:
                code = line.split("\t")[0]
                if code.startswith("US."):
                    codes.add(code[3:].lower())  # US states by postal code: TX, CA, NY
    return frozenset(codes)
