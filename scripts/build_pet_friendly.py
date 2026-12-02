"""Generate SmartPet's catalog and batch imports from two source workbooks."""

import argparse
import csv
import html
import json
import re
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
BOUNDS = {"moscow": "55.13,36.85,56.03,38.15", "petersburg": "59.68,29.60,60.24,31.04"}
ROAD_TYPES = {
    "ул": "улица", "пер": "переулок", "пл": "площадь", "б-р": "бульвар",
    "пр-т": "проспект", "пр": "проспект", "наб": "набережная",
    "ш": "шоссе", "пр-д": "проезд",
}
LEGAL_SOURCE = "© OpenStreetMap contributors, https://www.openstreetmap.org/copyright"
PARK_NAMES = {
    "Парк Мещерский": ("Мещёрский парк", "Мещерский парк"),
    "Парк Братеевская пойма": ("Братеевская пойма",),
}


def tidy(value):
    return " ".join(str(value or "").split())


def normalize(value):
    return tidy(value).lower().replace("ё", "е").replace("–", "-").replace("—", "-")


def street_key(value):
    value = normalize(value)
    value = re.sub(r"\bв\.?\s*о\.?(?!\w)", "васильевского острова", value)
    value = re.sub(r"\bп\.?\s*с\.?(?!\w)", "петроградской стороны", value)
    for abbreviation, name in ROAD_TYPES.items():
        value = re.sub(rf"(?<!\w){abbreviation}(?:\.(?!\w)|(?=\s|$))", name, value)
    return tuple(sorted(re.findall(r"[\w-]+", value)))


def house_key(value):
    value = normalize(value).translate(str.maketrans("ackm", "аскм"))
    for names, short in ((r"корп(?:ус)?|к", "к"), (r"стр(?:оение)?|с", "с"),
                         (r"лит(?:ера)?|л", "л"), (r"соор(?:ужение)?", "соор")):
        value = re.sub(rf"(?<=[\s,\d])(?:{names})\.?\s*(?=[\dа-я])", short, value)
    return re.sub(r"[\s,]+", "", value)


def address_parts(value):
    address = re.sub(r"\([^)]*\)", "", value).strip()
    address = re.sub(r",\s*(?:вход|\d+ этаж|комн\.).*$", "", address, flags=re.I)
    match = re.search(r"([^,]+),\s*(\d.*)$", address)
    if not match or ";" in address:
        return None
    street, house = match.groups()
    if not re.fullmatch(r"\d+[а-яa-z]{0,3}(?:[-–/]\d+[а-яa-z]{0,3})*(?:\s*,?\s*(?:корп(?:ус)?|к|стр(?:оение)?|с|лит(?:ера)?|соор(?:ужение)?)\.?\s*[а-яa-z\d]+)*", house, re.I):
        return None
    return street.strip(), house


def parse_address(value):
    parts = address_parts(value)
    return (street_key(parts[0]), house_key(parts[1])) if parts else None


def street_spellings(value):
    for abbreviation, name in ROAD_TYPES.items():
        value = re.sub(rf"(?<!\w){abbreviation}(?:\.(?!\w)|(?=\s|$))", name, value, flags=re.I)
    expanded = re.sub(r"\bВ\.\s*О\.", "Васильевского острова", value)
    expanded = re.sub(r"\bП\.\s*С\.", "Петроградской стороны", expanded)
    spellings = {value, expanded, value.replace("В.О.", "В. О.").replace("П.С.", "П. С.")}
    value = expanded
    for kind in ROAD_TYPES.values():
        match = re.search(rf"\b{kind}\b", value, re.I)
        if not match:
            continue
        rest = tidy(value[:match.start()] + " " + value[match.end():])
        spellings.update({f"{kind} {rest}", f"{rest} {kind}"})
        if rest.startswith(("Большой ", "Малый ", "Средний ")):
            first, remainder = rest.split(" ", 1)
            spellings.add(f"{first} {kind} {remainder}")
        break
    return spellings | {value.replace("ё", "е").replace("Ё", "Е") for value in spellings}


def read_catalog(path):
    workbook = load_workbook(path, data_only=True)
    headers, *rows = workbook["Места"].iter_rows()
    fields = {tidy(cell.value): i for i, cell in enumerate(headers)}
    result = []
    for cells in rows:
        def cell(name):
            return cells[fields[name]]

        if cell("№").value is None:
            continue
        source = cell("Ссылка")
        link = source.hyperlink.target if source.hyperlink else tidy(source.value)
        result.append({
            "id": int(cell("№").value),
            "name": tidy(cell("Название").value),
            "category": tidy(cell("Категория").value),
            "address": tidy(cell("Адрес").value),
            "description": tidy(cell("Описание").value),
            "source": link if urlparse(link).scheme in {"http", "https"} and urlparse(link).netloc else "",
        })
    workbook.close()
    if len({place["id"] for place in result}) != len(result):
        raise ValueError(f"Duplicate place IDs in {path}")
    return result


def park_names(place):
    return (place["name"], *PARK_NAMES.get(place["name"], ()))


def load_osm(rows, city, endpoint, cache):
    cache.mkdir(parents=True, exist_ok=True)
    path = cache / f"{city}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))["elements"]
    streets = set()
    parks = set()
    for place in rows:
        address = address_parts(place["address"])
        if address:
            streets.update(street_spellings(address[0]))
        if place["category"].startswith("Парк"):
            parks.update(park_names(place))

    bounds = BOUNDS[city]
    selectors = [
        f'nwr["addr:street"={json.dumps(street, ensure_ascii=False)}]({bounds});'
        for street in sorted(streets)
    ]
    selectors.extend(
        f'nwr["name"={json.dumps(park, ensure_ascii=False)}]["leisure"~"^(park|garden|nature_reserve)$"]({bounds});'
        for park in sorted(parks)
    )
    elements = {}
    for offset in range(0, len(selectors), 75):
        query = "[out:json][timeout:30];(" + "".join(selectors[offset:offset + 75]) + ");out center;"
        request = Request(
            endpoint, data=urlencode({"data": query}).encode("ascii"),
            headers={"User-Agent": "SmartPetAddressCatalog/1.0 (+https://smartpet-care-service.ru)"},
        )
        with urlopen(request, timeout=42) as response:
            data = json.load(response)
        if data.get("remark"):
            raise RuntimeError(data["remark"])
        elements.update({(item["type"], item["id"]): item for item in data["elements"]})
    result = list(elements.values())
    if not result:
        raise RuntimeError(f"No OSM elements for {city}")
    path.write_text(json.dumps({"elements": result}, ensure_ascii=False), encoding="utf-8")
    return result


def match_pins(rows, elements):
    buildings, parks = defaultdict(list), defaultdict(list)
    for item in elements:
        position = item.get("center", item)
        if "lat" not in position or "lon" not in position:
            continue
        point = (position["lat"], position["lon"])
        tags = item.get("tags", {})
        if "addr:street" in tags and "addr:housenumber" in tags:
            buildings[street_key(tags["addr:street"]), house_key(tags["addr:housenumber"])].append(point)
        if tags.get("name") and tags.get("leisure") in {"park", "garden", "nature_reserve"}:
            parks[normalize(tags["name"])].append(point)
    pins = {}
    for place in rows:
        points = buildings.get(parse_address(place["address"]), [])
        if place["category"].startswith("Парк"):
            named_points = [point for name in park_names(place) for point in parks.get(normalize(name), [])]
            points = named_points or points
        if not points:
            continue
        lat, lon = points[0]
        if any(abs(other_lat - lat) > 0.00045 or abs(other_lon - lon) > 0.0008 for other_lat, other_lon in points):
            continue
        pins[place["id"]] = (lat, lon)
    return pins


def write_exports(directory, city, rows, pins):
    if pins:
        with (directory / f"{city}-yandex.csv").open("w", newline="", encoding="utf-8-sig") as file:
            writer = csv.writer(file)
            writer.writerow(["Latitude", "Longitude", "Description", "Label", "Placemark number"])
            for place in rows:
                if place["id"] in pins:
                    lat, lon = pins[place["id"]]
                    description = " | ".join(filter(None, (
                        place["category"], place["address"], place["description"], LEGAL_SOURCE,
                    )))
                    writer.writerow([lat, lon, html.escape(description, quote=False), place["name"], ""])

    with (directory / f"{city}-needs-coordinates.csv").open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.writer(file)
        writer.writerow(["№", "Название", "Адрес", "Категория", "Источник"])
        writer.writerows(
            [place[field] for field in ("id", "name", "address", "category", "source")]
            for place in rows if place["id"] not in pins
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--moscow", type=Path, required=True)
    parser.add_argument("--petersburg", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=ROOT / "docs/pet-friendly")
    parser.add_argument("--osm-endpoint")
    parser.add_argument("--osm-cache", type=Path)
    args = parser.parse_args()
    if args.osm_endpoint and not args.osm_cache:
        parser.error("--osm-endpoint requires --osm-cache")
    args.output.mkdir(parents=True, exist_ok=True)
    bundle_path = args.output / "pet-friendly-preview.json"
    maps = {city: None for city in BOUNDS}
    if bundle_path.is_file():
        maps.update(json.loads(bundle_path.read_text(encoding="utf-8")).get("maps", {}))
    bundle = {"maps": maps}
    for city in BOUNDS:
        rows = read_catalog(getattr(args, city))
        bundle[city] = rows
        if args.osm_endpoint:
            elements = load_osm(rows, city, args.osm_endpoint, args.osm_cache)
            pins = match_pins(rows, elements)
            write_exports(args.output, city, rows, pins)
            print(f"{city}: {len(rows)} places, {len(pins)} pins, {len(rows) - len(pins)} need coordinates")
        else:
            print(f"{city}: {len(rows)} places")
    bundle_path.write_text(
        json.dumps(bundle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
    )


if __name__ == "__main__":
    main()
