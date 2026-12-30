#!/usr/bin/env python3
"""Project a unitsml/unitsdb data release into the bundled unitsdb-py dataset.

Usage:
    python scripts/build-dataset.py --data-dir PATH [--rev REV] [--out-dir DIR]

`--data-dir` is a checkout of github.com/unitsml/unitsdb.  When `--rev` is
given the YAML and schema files are read from that git revision (for example
`v2.2.10`) without changing the working tree; otherwise the working tree is
read and its HEAD commit is recorded.

The script writes three files into `--out-dir` (default
`src/unitsdb/data/`):

* `unitsdb.json` — the canonical projection: units, prefixes, dimensions,
  quantities, unit_systems, currencies, scales, and a `provenance` block;
* `lookup-index.json` — exact lookup tables into `unitsdb.json`, each value a
  `[collection, index]` location;
* `manifest.json` — asset SHA-256 seals, table and lookup inventories.

The projection follows the canonical unitsdb-ts projection for the six
original collections and adds `unit_systems` from `unit_systems.yaml`:
`ids`, `names`, `refs` keep only the projected fields, decimal conversion
factors stay exact strings, and a missing `primary` flag stays absent (never
inferred).  The output is deterministic: rebuilding from the same data
release is byte-identical and carries no timestamps.

Requires PyYAML (`python -m pip install pyyaml`) to read the release YAML.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

try:
    import yaml
except ImportError:  # pragma: no cover - documented build-time requirement
    sys.exit("build-dataset.py requires PyYAML (python -m pip install pyyaml)")

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "src/unitsdb/data"
GENERATOR_SCRIPT = "scripts/build-dataset.py"
REPOSITORY = "https://github.com/unitsml/unitsdb"

DATA_FILES = (
    "currencies.yaml",
    "dimensions.yaml",
    "prefixes.yaml",
    "quantities.yaml",
    "scales.yaml",
    "unit_systems.yaml",
    "units.yaml",
)
COLLECTION_ORDER = (
    "units",
    "prefixes",
    "dimensions",
    "quantities",
    "unit_systems",
    "currencies",
    "scales",
)
DIMENSION_ATTRIBUTES = (
    "length",
    "mass",
    "time",
    "electric_current",
    "thermodynamic_temperature",
    "amount_of_substance",
    "luminous_intensity",
    "plane_angle",
)


class ProjectionError(Exception):
    """The data release could not be projected without guessing."""


def git(data_dir, *args):
    try:
        return subprocess.check_output(
            ["git", "-C", str(data_dir), *args], text=True, stderr=subprocess.PIPE
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def text_digest(data):
    """sha256 of the file text with CRLF normalized to LF (the git blob text)."""
    return "sha256:" + sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def raw_digest(data):
    return sha256(data).hexdigest()


def read_file(data_dir, relpath, rev):
    if rev:
        result = subprocess.run(
            ["git", "-C", str(data_dir), "show", f"{rev}:{relpath}"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        if result.returncode:
            raise ProjectionError(f"cannot read {relpath} at {rev}: {result.stderr.decode().strip()}")
        return result.stdout
    path = Path(data_dir) / relpath
    if not path.is_file():
        raise ProjectionError(f"missing {path}")
    return path.read_bytes()


def schema_files(data_dir, rev):
    if rev:
        listing = git(data_dir, "ls-tree", "-r", "--name-only", rev, "schemas")
        if listing is None:
            raise ProjectionError(f"cannot list schemas at {rev}")
        names = sorted(name for name in listing.splitlines() if name.endswith(".yaml"))
    else:
        names = sorted(f"schemas/{path.name}" for path in (Path(data_dir) / "schemas").glob("*.yaml"))
    if not names:
        raise ProjectionError(f"no schema files found in {data_dir}")
    return names


def data_files(data_dir, rev):
    if rev:
        listing = git(data_dir, "ls-tree", "--name-only", rev)
        if listing is None:
            raise ProjectionError(f"cannot list {data_dir} at {rev}")
        names = sorted(
            name for name in listing.splitlines()
            if name.endswith(".yaml") and "/" not in name
        )
    else:
        names = sorted(path.name for path in Path(data_dir).glob("*.yaml"))
    missing = [name for name in DATA_FILES if name not in names]
    if missing:
        raise ProjectionError(f"data release is missing {missing}")
    return names


def ids(items):
    if items is None:
        return None
    return [{"type": item.get("type"), "id": item.get("id")} for item in items]


def names(items):
    if items is None:
        return None
    return [{"lang": item.get("lang"), "value": item.get("value")} for item in items]


def refs(items):
    if items is None:
        return None
    return [
        {"type": item.get("type"), "authority": item.get("authority"), "uri": item.get("uri")}
        for item in items
    ]


def ref_id(ref):
    return None if ref is None else {"id": ref.get("id")}


def unit_symbol(symbol):
    return {
        "id": symbol.get("id"),
        "ascii": symbol.get("ascii"),
        "unicode": symbol.get("unicode"),
        "latex": symbol.get("latex"),
        "html": symbol.get("html"),
        "mathml": symbol.get("mathml"),
    }


def prefix_symbol(symbol):
    return {
        "id": symbol.get("id"),
        "ascii": symbol.get("ascii"),
        "unicode": symbol.get("unicode"),
        "latex": symbol.get("latex"),
        "html": symbol.get("html"),
    }


def quantity_reference(ref):
    projected = {"id": ref.get("id")}
    if ref.get("primary") is not None:
        projected["primary"] = ref.get("primary")
    return projected


def unit_ref_pair(item):
    unit_reference = item.get("unit_reference") or {}
    return {
        "power": item.get("power"),
        "unit_reference": {"id": unit_reference.get("id")},
        "prefix_reference": ref_id(item.get("prefix_reference")),
    }


def compact(mapping):
    return {key: value for key, value in mapping.items() if value is not None}


def require_required(collection, record, fields):
    label = ",".join(str(item.get("type")) + ":" + str(item.get("id"))
                     for item in (record.get("identifiers") or [])) or repr(record)[:80]
    for field in fields:
        if record.get(field) in (None, "", []):
            raise ProjectionError(f"{collection} {label}: schema-required {field} is missing")


def project_unit(unit):
    require_required("units", unit, ("identifiers", "names"))
    projected = {
        "identifiers": ids(unit.get("identifiers")),
        "names": names(unit.get("names")),
        "symbols": None if unit.get("symbols") is None
        else [unit_symbol(symbol) for symbol in unit["symbols"]],
        "unit_system_reference": ids(unit.get("unit_system_reference")),
        "si_derived_bases": None if unit.get("si_derived_bases") is None else [
            {
                "unit_reference": {"id": (base.get("unit_reference") or {}).get("id")},
                "prefix_reference": ref_id(base.get("prefix_reference")),
                "power": base.get("power"),
            }
            for base in unit["si_derived_bases"]
        ],
        "dimension_reference": ref_id(unit.get("dimension_reference")),
        "quantity_references": None if unit.get("quantity_references") is None
        else [quantity_reference(ref) for ref in unit["quantity_references"]],
    }
    conversion = unit.get("canonical_conversion")
    if conversion is not None:
        if conversion.get("factor") is None or conversion.get("root_units") is None:
            raise ProjectionError(
                "units: canonical_conversion requires factor and root_units"
            )
        canonical = {"factor": str(conversion["factor"])}
        if conversion.get("offset") is not None:
            canonical["offset"] = str(conversion["offset"])
        canonical["root_units"] = [
            compact(unit_ref_pair(item)) for item in conversion["root_units"]
        ]
        projected["canonical_conversion"] = canonical
    logarithmic = unit.get("logarithmic_conversion")
    if logarithmic is not None:
        for field in ("base", "kind", "coefficient"):
            if logarithmic.get(field) in (None, ""):
                raise ProjectionError(
                    "units: logarithmic_conversion requires base, kind and coefficient"
                )
        projected_logarithmic = {
            "base": str(logarithmic["base"]),
            "kind": str(logarithmic["kind"]),
            "coefficient": str(logarithmic["coefficient"]),
        }
        if logarithmic.get("reference_unit") is not None:
            projected_logarithmic["reference_unit"] = ref_id(
                logarithmic["reference_unit"]
            )
        if logarithmic.get("reference_value") is not None:
            projected_logarithmic["reference_value"] = str(
                logarithmic["reference_value"]
            )
        projected["logarithmic_conversion"] = projected_logarithmic
    projected["short"] = unit.get("short")
    projected["status"] = unit.get("status")
    projected["root"] = unit.get("root")
    projected["prefixed"] = unit.get("prefixed")
    projected["root_units"] = None if unit.get("root_units") is None else [
        unit_ref_pair(item) for item in unit["root_units"]
    ]
    scale = unit.get("scale_reference")
    projected["scale_reference"] = None if scale is None else {
        "type": scale.get("type"), "id": scale.get("id"),
    }
    projected["references"] = refs(unit.get("references"))
    return projected


def project_prefix(prefix):
    require_required("prefixes", prefix, ("identifiers", "names"))
    return {
        "identifiers": ids(prefix.get("identifiers")),
        "names": names(prefix.get("names")),
        "symbols": None if prefix.get("symbols") is None
        else [prefix_symbol(symbol) for symbol in prefix["symbols"]],
        "base": prefix.get("base"),
        "power": prefix.get("power"),
        "short": prefix.get("short"),
        "references": refs(prefix.get("references")),
    }


def project_dimension(dimension):
    require_required("dimensions", dimension, ("identifiers", "names"))
    projected = {
        "id": next(
            (item["id"] for item in dimension.get("identifiers") or [] if item.get("type") == "nist"),
            None,
        )
    }
    for attribute in DIMENSION_ATTRIBUTES:
        details = dimension.get(attribute)
        if details is None:
            continue
        projected[attribute] = {
            "symbol": details.get("symbol"),
            "power": details.get("power"),
            "symbols": None if details.get("symbols") is None else [
                {
                    "id": symbol.get("id"),
                    "ascii": symbol.get("ascii"),
                    "unicode": symbol.get("unicode"),
                    "latex": symbol.get("latex"),
                    "html": symbol.get("html"),
                    "mathml": symbol.get("mathml"),
                }
                for symbol in details["symbols"]
            ],
        }
    return projected


def project_quantity(quantity):
    require_required("quantities", quantity, ("identifiers", "names"))
    identifiers = quantity.get("identifiers") or []
    primary = next((item for item in identifiers if item.get("type") == "nist"), None)
    if primary is None and identifiers:
        primary = identifiers[0]
    return {
        "id": None if primary is None else primary.get("id"),
        "identifiers": ids(identifiers),
        "names": names(quantity.get("names")),
        "dimension_reference": ref_id(quantity.get("dimension_reference")),
        "quantity_type": quantity.get("quantity_type"),
        "equivalence_class": quantity.get("equivalence_class"),
        "unit_references": None if quantity.get("unit_references") is None else [
            {"id": item.get("id")} for item in quantity["unit_references"]
        ],
        "short": quantity.get("short"),
        "references": refs(quantity.get("references")),
    }


def project_unit_system(system):
    require_required("unit_systems", system, ("identifiers", "names"))
    return {
        "identifiers": ids(system.get("identifiers")),
        "names": names(system.get("names")),
        "short": system.get("short"),
        "acceptable": system.get("acceptable"),
        "references": refs(system.get("references")),
    }


def project_currency(currency):
    require_required("currencies", currency, ("identifiers", "names"))
    projected = {
        "identifiers": ids(currency.get("identifiers")),
        "names": names(currency.get("names")),
        "symbols": None if currency.get("symbols") is None else [
            {"id": symbol.get("id"), "ascii": symbol.get("ascii"), "unicode": symbol.get("unicode")}
            for symbol in currency["symbols"]
        ],
        "status": currency.get("status"),
        "unit_system_reference": ids(currency.get("unit_system_reference")),
        "quantity_references": None if currency.get("quantity_references") is None else [
            {"id": item.get("id")} for item in currency["quantity_references"]
        ],
        "notes": currency.get("notes"),
    }
    if currency.get("minor_unit_exponent") is not None:
        projected["minor_unit_exponent"] = currency.get("minor_unit_exponent")
    return projected


def project_scale(scale):
    require_required("scales", scale, ("identifiers", "names"))
    properties = scale.get("properties") or {}
    return {
        "identifiers": ids(scale.get("identifiers")),
        "names": names(scale.get("names")),
        "short": scale.get("short"),
        "properties": {
            "continuous": properties.get("continuous"),
            "ordered": properties.get("ordered"),
            "logarithmic": properties.get("logarithmic"),
            "interval": properties.get("interval"),
            "ratio": properties.get("ratio"),
        },
        "operations": scale.get("operations"),
    }


def project(data_dir, rev, commit, tag):
    documents = {}
    file_bytes = {}
    for name in data_files(data_dir, rev):
        if name not in DATA_FILES:
            raise ProjectionError(f"unexpected data file {name}")
        file_bytes[name] = read_file(data_dir, name, rev)
    for name in DATA_FILES:
        documents[name] = yaml.safe_load(file_bytes[name])
    schema_texts = {name: read_file(data_dir, name, rev) for name in schema_files(data_dir, rev)}

    versions = {name: document.get("schema_version") for name, document in documents.items()}
    if len(set(versions.values())) != 1:
        raise ProjectionError(f"schema_version disagreement: {versions}")
    schema_version = next(iter(versions.values()))

    units = [project_unit(item) for item in documents["units.yaml"]["units"]]
    prefixes = [project_prefix(item) for item in documents["prefixes.yaml"]["prefixes"]]
    dimensions = [project_dimension(item) for item in documents["dimensions.yaml"]["dimensions"]]
    quantities = [project_quantity(item) for item in documents["quantities.yaml"]["quantities"]]
    unit_systems = [
        project_unit_system(item) for item in documents["unit_systems.yaml"]["unit_systems"]
    ]
    currencies = [project_currency(item) for item in documents["currencies.yaml"]["currencies"]]
    scales = [project_scale(item) for item in documents["scales.yaml"]["scales"]]

    scale_ids = [item["id"] for scale in scales for item in scale["identifiers"]]
    for unit in units:
        scale = unit.get("scale_reference")
        if scale is None or scale.get("id") not in scale_ids:
            raise ProjectionError(
                "units " + ",".join(item["id"] for item in unit["identifiers"])
                + f": scale_reference {scale!r} is not in scales.yaml"
            )

    counts = {
        "units": len(units),
        "prefixes": len(prefixes),
        "dimensions": len(dimensions),
        "quantities": len(quantities),
        "unit_systems": len(unit_systems),
        "currencies": len(currencies),
        "scales": len(scales),
    }
    script_bytes = Path(__file__).resolve().read_bytes()
    provenance = {
        "data": {
            "repository": REPOSITORY,
            "commit": commit,
            "tag": tag,
            "schema_version": schema_version,
            "files": {name: text_digest(file_bytes[name]) for name in sorted(file_bytes)},
            "schemas": {
                Path(name).name: text_digest(schema_texts[name])
                for name in sorted(schema_texts, key=lambda item: Path(item).name)
            },
        },
        "generator": {
            "script": GENERATOR_SCRIPT,
            "script_digest": text_digest(script_bytes),
            "projection": "unitsdb v2.3.0 canonical projection with unit_systems",
        },
        "counts": counts,
    }
    dataset = {
        "units": units,
        "prefixes": prefixes,
        "dimensions": dimensions,
        "quantities": quantities,
        "unit_systems": unit_systems,
        "currencies": currencies,
        "scales": scales,
        "provenance": provenance,
    }
    return dataset, counts


def first_wins(table, pairs):
    result = {}
    for index, keys in pairs:
        for key in keys:
            if key is not None and key not in result:
                result[key] = [table, index]
    return result


def last_wins(table, pairs):
    result = {}
    for index, keys in pairs:
        for key in keys:
            if key is not None:
                result[key] = [table, index]
    return result


def lookup_index(dataset):
    units = dataset["units"]
    # Historic realizations carry the symbol of the unit in force; the units
    # in force are written last so they win the symbol lookup.
    historic_first = [
        (index, unit) for index, unit in enumerate(units) if unit.get("status") == "historic"
    ] + [
        (index, unit) for index, unit in enumerate(units) if unit.get("status") != "historic"
    ]
    index = {}
    index["unit_symbol"] = last_wins(
        "units", [(i, [s.get("id") for s in (u.get("symbols") or [])]) for i, u in historic_first]
    )
    index["unit_id"] = first_wins(
        "units", [(i, [x.get("id") for x in (u.get("identifiers") or [])]) for i, u in enumerate(units)]
    )
    index["unit_uri"] = first_wins(
        "units", [(i, [r.get("uri") for r in (u.get("references") or [])]) for i, u in enumerate(units)]
    )
    index["prefix_symbol"] = last_wins(
        "prefixes",
        [(i, [s.get("ascii") for s in (p.get("symbols") or [])])
         for i, p in enumerate(dataset["prefixes"])],
    )
    index["prefix_id"] = first_wins(
        "prefixes",
        [(i, [x.get("id") for x in (p.get("identifiers") or [])])
         for i, p in enumerate(dataset["prefixes"])],
    )
    index["dimension_id"] = last_wins(
        "dimensions", [(i, [d.get("id")]) for i, d in enumerate(dataset["dimensions"])]
    )
    index["quantity_id"] = last_wins(
        "quantities",
        [(i, [q.get("id")] + [x.get("id") for x in (q.get("identifiers") or [])])
         for i, q in enumerate(dataset["quantities"])],
    )
    index["unit_system_id"] = first_wins(
        "unit_systems",
        [(i, [x.get("id") for x in (s.get("identifiers") or [])])
         for i, s in enumerate(dataset["unit_systems"])],
    )
    index["unit_system_short"] = first_wins(
        "unit_systems",
        [(i, [s.get("short")]) for i, s in enumerate(dataset["unit_systems"])],
    )
    index["currency_code"] = first_wins(
        "currencies",
        [(i, [x.get("id") for x in (c.get("identifiers") or []) if x.get("type") == "iso4217"])
         for i, c in enumerate(dataset["currencies"])],
    )
    index["currency_numeric"] = first_wins(
        "currencies",
        [(i, [x.get("id") for x in (c.get("identifiers") or [])
              if x.get("type") == "iso4217_numeric"])
         for i, c in enumerate(dataset["currencies"])],
    )
    index["scale_id"] = last_wins(
        "scales",
        [(i, [x.get("id") for x in (s.get("identifiers") or [])] + [s.get("short")])
         for i, s in enumerate(dataset["scales"])],
    )
    record_pairs = []
    for table in ("units", "prefixes", "dimensions", "quantities", "unit_systems", "currencies"):
        for i, record in enumerate(dataset[table]):
            keys = [x.get("id") for x in (record.get("identifiers") or [])]
            if table in ("dimensions", "quantities") and record.get("id"):
                keys.append(record["id"])
            record_pairs.append((table, i, keys))
    # Cross-collection identifier lookup: units win over prefixes on the
    # shared UCUM codes ("m" is both the metre and the milli prefix), matching
    # the unitsdb-ts findById order (units, prefixes, dimensions, quantities,
    # currencies; first record wins on collisions).
    record_id = {}
    for table, i, keys in record_pairs:
        for key in keys:
            if key is not None and key not in record_id:
                record_id[key] = [table, i]
    index["record_id"] = record_id
    return {key: {name: index[key][name] for name in sorted(index[key])} for key in index}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--data-dir", required=True, type=Path,
                        help="unitsml/unitsdb checkout")
    parser.add_argument("--rev", help="git revision to read (e.g. v2.2.10); default: working tree")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)

    data_dir = args.data_dir.resolve()
    if args.rev:
        commit = git(data_dir, "rev-parse", f"{args.rev}^{{commit}}")
        tag = git(data_dir, "describe", "--tags", "--exact-match", commit) if commit else None
    else:
        commit = git(data_dir, "rev-parse", "HEAD")
        tag = git(data_dir, "describe", "--tags", "--exact-match", "HEAD")
    if not commit or len(commit) != 40:
        raise ProjectionError(
            f"cannot establish the data commit of {data_dir}: use a git checkout or --rev"
        )
    if tag == "":
        tag = None

    dataset, counts = project(data_dir, args.rev, commit, tag)
    index = lookup_index(dataset)

    dataset_bytes = json.dumps(dataset, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    index_bytes = (json.dumps(index, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
    script_bytes = Path(__file__).resolve().read_bytes()
    manifest = {
        "schema": "unitsdb.canonical-projection/1",
        "producer": {
            "repository": "https://github.com/unitsml/unitsdb-py",
            "script": GENERATOR_SCRIPT,
            "script_digest": text_digest(script_bytes),
        },
        "data_release": {
            "repository": REPOSITORY,
            "commit": commit,
            "tag": tag,
            "schema_version": dataset["provenance"]["data"]["schema_version"],
        },
        "asset_sha256": {
            "unitsdb.json": raw_digest(dataset_bytes),
            "lookup-index.json": raw_digest(index_bytes),
        },
        "tables": counts,
        "lookup_keys": {key: len(index[key]) for key in index},
    }
    manifest_bytes = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8")

    out = args.out_dir
    out.mkdir(parents=True, exist_ok=True)
    (out / "unitsdb.json").write_bytes(dataset_bytes)
    (out / "lookup-index.json").write_bytes(index_bytes)
    (out / "manifest.json").write_bytes(manifest_bytes)
    print(" ".join(f"{key}={value}" for key, value in counts.items()))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ProjectionError as error:
        print(f"projection failed: {error}", file=sys.stderr)
        sys.exit(1)
