import argparse
import json
from pathlib import Path

import pandas as pd

from pipelines.sources import digest, raw_path, read_json, retrieve, write_json

DATA = Path(__file__).resolve().parents[1] / "data"
PANEL_START, PANEL_END = 1990, 2024
INDICATORS = {
    "net": "SM.POP.NETM",
    "population": "SP.POP.TOTL",
    "gdp": "NY.GDP.PCAP.CD",
    "unemployment": "SL.UEM.TOTL.ZS",
}


def build_panel(*, refresh=False):
    lock_path = DATA / "annual.lock.json"
    pinned = read_json(lock_path)

    countries = read_json(DATA / "sources.lock.json")["sources"]["wb_countries"]
    source = raw_path(DATA.parent, countries).read_bytes()
    if digest(source) != countries["sha256"]:
        raise ValueError("Country metadata checksum mismatch")
    codes = {r["id"] for r in json.loads(source)[1] if r["region"]["id"] != "NA"}
    panel = pd.DataFrame(
        index=pd.MultiIndex.from_product(
            [sorted(codes), range(PANEL_START, PANEL_END + 1)], names=["iso3", "year"]
        )
    )
    lock = {}
    for name, code in INDICATORS.items():
        url = (
            f"https://api.worldbank.org/v2/country/all/indicator/{code}"
            f"?format=json&date={PANEL_START}:{PANEL_END}&per_page=20000&source=2"
        )
        path = DATA / "raw" / f"{code}.json"
        expected = pinned["sources"][name]
        cached = path.parent / expected["sha256"] / path.name
        if cached.exists():
            path = cached
        download = refresh or not path.exists()
        content = retrieve(url)[0] if download else path.read_bytes()
        if not refresh and (expected["url"] != url or expected["sha256"] != digest(content)):
            raise ValueError(f"{code} differs from the pinned annual source")
        meta, rows = json.loads(content)
        if (
            meta["pages"] != 1
            or meta["total"] != len(rows)
            or any(row["indicator"]["id"] != code for row in rows)
        ):
            raise ValueError(f"Unexpected response for {code}")
        values = {
            (r["countryiso3code"], int(r["date"])): r["value"]
            for r in rows
            if r["countryiso3code"] in codes
        }
        if set(values) != set(panel.index) or len(values) != sum(
            r["countryiso3code"] in codes for r in rows
        ):
            raise ValueError(f"Incomplete or duplicate country-year grid for {code}")
        if download:
            target = DATA / "raw" / digest(content) / path.name if refresh else path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
        panel[name] = pd.Series(values)
        lock[name] = dict(url=url, sha256=digest(content), updated=meta["lastupdated"])
    csv = panel.to_csv(float_format="%.12g").encode()
    if not refresh and digest(csv) != pinned["sha256"]:
        raise ValueError("Rebuilt annual panel differs from the pinned release")
    temp = DATA / "annual.csv.tmp"
    temp.write_bytes(csv)
    temp.replace(DATA / "annual.csv")
    if refresh:
        write_json(lock_path, dict(sources=lock, sha256=digest(csv)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--refresh", action="store_true", help="Download and replace annual pins")
    build_panel(refresh=parser.parse_args().refresh)
