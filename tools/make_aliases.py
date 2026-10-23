"""Writes analyst/aliases_data.py: groups of names that mean the same thing (countries from ISO 3166 via
pycountry, plus Indian states and cities, US states, months, weekdays, yes/no, gender). Run once, when a list
needs to grow: the result is plain data, so the analyst itself needs nothing installed.

    pip install pycountry && python tools/make_aliases.py
"""
from __future__ import annotations

import pprint
from pathlib import Path

import pycountry

EXTRA_COUNTRY = {   # common names ISO doesn't list
    "US": ["USA", "U.S.A.", "U.S.", "United States of America", "America", "United States", "the US", "the USA",
           "the United States", "United States Of America"],
    "GB": ["UK", "U.K.", "Britain", "Great Britain", "United Kingdom", "the UK", "England, UK",
           "United Kingdom of Great Britain & Northern Ireland"],
    "KR": ["South Korea", "S Korea", "S. Korea", "Korea, South", "Republic of Korea", "Korea"],
    "KP": ["North Korea", "N Korea", "N. Korea", "Korea, North"],
    "RU": ["Russia", "Russian Federation"], "IR": ["Iran"], "SY": ["Syria"], "VN": ["Vietnam", "Viet Nam"],
    "LA": ["Laos"], "BO": ["Bolivia"], "VE": ["Venezuela"], "TZ": ["Tanzania"], "MD": ["Moldova"],
    "TW": ["Taiwan", "Taiwan, Republic of China", "Taiwan_ Republic of China (ROC)", "Republic of China"],
    "CZ": ["Czech Republic", "Czechia"], "AE": ["UAE", "U.A.E.", "United Arab Emirates", "Emirates"],
    "NL": ["Netherlands", "The Netherlands", "Holland"], "CI": ["Ivory Coast", "Cote d'Ivoire", "Côte d'Ivoire", "Cote D_ivoire"],
    "MK": ["Macedonia", "North Macedonia"], "SZ": ["Swaziland", "Eswatini"], "MM": ["Burma", "Myanmar"],
    "CD": ["DR Congo", "DRC", "Congo, Democratic Republic", "Democratic Republic of the Congo", "Congo-Kinshasa"],
    "CG": ["Congo", "Republic of the Congo", "Congo-Brazzaville"], "VA": ["Vatican", "Holy See"],
    "PS": ["Palestine"], "BN": ["Brunei"], "CV": ["Cape Verde", "Cabo Verde"], "TL": ["East Timor", "Timor-Leste"],
    "HK": ["Hong Kong", "Hong Kong SAR"], "MO": ["Macau", "Macao"], "TR": ["Turkey", "Türkiye", "Turkiye"],
    "IN": ["India", "Bharat"], "NZ": ["New Zealand", "Aotearoa", "Aotearoa New Zealand", "New Zealand Aotearoa"],
}
INDIA = [
    ["Odisha", "Orissa"], ["Puducherry", "Pondicherry", "Union Territory of Puducherry"],
    ["Uttarakhand", "Uttaranchal"], ["Telangana", "Telengana", "Telangana***"],
    ["Jammu and Kashmir", "Jammu & Kashmir", "J&K", "Union Territory of Jammu and Kashmir"],
    ["Ladakh", "Union Territory of Ladakh"], ["Chandigarh", "Union Territory of Chandigarh"],
    ["Delhi", "NCT of Delhi", "National Capital Territory of Delhi"], ["Andaman and Nicobar Islands", "Andaman & Nicobar Islands", "Andaman & Nicobar"],
    ["Dadra and Nagar Haveli and Daman and Diu", "Dadra & Nagar Haveli and Daman & Diu"],
    ["Mumbai", "Bombay"], ["Chennai", "Madras"], ["Kolkata", "Calcutta"], ["Bengaluru", "Bangalore"],
    ["Gurugram", "Gurgaon"], ["Pune", "Poona"], ["Vadodara", "Baroda"], ["Thiruvananthapuram", "Trivandrum"],
    ["Kochi", "Cochin"], ["Mysuru", "Mysore"], ["Varanasi", "Benares", "Banaras"], ["Prayagraj", "Allahabad"],
    ["Mangaluru", "Mangalore"], ["Belagavi", "Belgaum"], ["Kozhikode", "Calicut"], ["Puri", "Jagannath Puri"],
]
STATE_CODES = {"AN": "Andaman and Nicobar Islands", "AP": "Andhra Pradesh", "AR": "Arunachal Pradesh", "AS": "Assam",
               "BR": "Bihar", "CG": "Chhattisgarh", "CH": "Chandigarh", "DL": "Delhi", "GA": "Goa", "GJ": "Gujarat",
               "HP": "Himachal Pradesh", "HR": "Haryana", "JH": "Jharkhand", "JK": "Jammu and Kashmir", "KA": "Karnataka",
               "KL": "Kerala", "LA": "Ladakh", "MH": "Maharashtra", "ML": "Meghalaya", "MN": "Manipur", "MP": "Madhya Pradesh",
               "MZ": "Mizoram", "NL": "Nagaland", "OD": "Odisha", "PB": "Punjab", "PY": "Puducherry", "RJ": "Rajasthan",
               "SK": "Sikkim", "TN": "Tamil Nadu", "TR": "Tripura", "TS": "Telangana", "UK": "Uttarakhand",
               "UP": "Uttar Pradesh", "WB": "West Bengal"}
US = {s.code.split("-")[1]: s.name for s in pycountry.subdivisions.get(country_code="US")}
MONTHS = [["January", "Jan"], ["February", "Feb"], ["March", "Mar"], ["April", "Apr"], ["May"], ["June", "Jun"],
          ["July", "Jul"], ["August", "Aug"], ["September", "Sep", "Sept"], ["October", "Oct"], ["November", "Nov"],
          ["December", "Dec"]]
DAYS = [["Monday", "Mon"], ["Tuesday", "Tue", "Tues"], ["Wednesday", "Wed"], ["Thursday", "Thu", "Thur", "Thurs"],
        ["Friday", "Fri"], ["Saturday", "Sat"], ["Sunday", "Sun"]]
YESNO = [["Yes", "Y", "True", "T"], ["No", "N", "False", "F"]]
GENDER = [["Male", "M", "Man", "Men"], ["Female", "F", "Woman", "Women"]]


def countries():
    out = []
    for c in pycountry.countries:
        names = {c.name, c.alpha_2, c.alpha_3, getattr(c, "common_name", None), getattr(c, "official_name", None)}
        names |= set(EXTRA_COUNTRY.get(c.alpha_2, []))
        out.append(sorted(n for n in names if n))
    return out


if __name__ == "__main__":
    data = {
        "country": countries(),
        "india": INDIA + [[name, code] for code, name in STATE_CODES.items()],
        "us_state": [[name, code] for code, name in sorted(US.items())],
        "month": MONTHS, "weekday": DAYS, "yesno": YESNO, "gender": GENDER,
    }
    avoid = ["Telengana", "Orissa", "Uttaranchal"]     # misspelt or old: never the name kept
    path = Path(__file__).resolve().parents[1] / "analyst" / "aliases_data.py"
    path.write_text('"""Names that mean the same thing, by kind. Written by tools/make_aliases.py; plain data."""\n\n'
                    "GROUPS = " + pprint.pformat(data, width=118, compact=True) + "\n\n"
                    "AVOID = " + pprint.pformat(avoid, width=118) + "\n", encoding="utf-8")
    print("wrote", path, {k: len(v) for k, v in data.items()})
