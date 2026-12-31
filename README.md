# UnitsDB for Python

The wheel embeds the source-pinned UnitsDB dataset and its lookup tables,
projected from the UnitsDB v2.2.13 release (schema 2.3.0; 498 units, 33
prefixes, 96 dimensions, 208 quantities, 8 unit systems, 178 currencies and
5 scales). `unitsdb.manifest()` exposes the release pin, asset SHA-256 seals,
and collection and lookup inventories.

Use `unitsdb.records(unitsdb.Collection.UNITS)` to enumerate records and
`unitsdb.find(unitsdb.Lookup.UNIT_SYMBOL, "m")` to look up a unit. Records
keep conversion factors and other decimal strings as supplied by the source.
Unknown keys return `None`. Currency alpha codes ignore ASCII case, and
numeric codes use their three-digit strings.

## Collections

`unitsdb.Collection` enumerates `units`, `prefixes`, `dimensions`,
`quantities`, `unit_systems`, `currencies` and `scales`. The
`unit_systems` collection is projected from `unit_systems.yaml`:

```python
import unitsdb

systems = unitsdb.records(unitsdb.Collection.UNIT_SYSTEMS)
si_base = unitsdb.find(unitsdb.Lookup.UNIT_SYSTEM_SHORT, "si-base")
assert unitsdb.find(unitsdb.Lookup.UNIT_SYSTEM_ID, "us:si-base") == si_base
```

## Lookups

`unitsdb.Lookup` names the exact lookup tables: `unit_symbol`, `unit_id`,
`unit_uri`, `prefix_symbol`, `prefix_id`, `dimension_id`, `quantity_id`,
`unit_system_id`, `unit_system_short`, `currency_code`, `currency_numeric`,
`scale_id` and `record_id`. `find` returns a detached copy of the sealed
record, never the internal cached mapping.

## Dataset provenance and checksums

`src/unitsdb/data/` holds the bundled files:

* `unitsdb.json` — the canonical projection (record collections plus a
  `provenance` block recording the unitsdb release, per-file and per-schema
  digests and generator digest);
* `lookup-index.json` — exact lookup keys mapped to `[collection, index]`
  locations in `unitsdb.json`;
* `manifest.json` — asset SHA-256 seals, table counts and lookup inventory.

`unitsdb.provenance()` returns the provenance block and
`unitsdb.manifest()` returns the manifest. The dataset is pinned to
`unitsml/unitsdb` v2.2.13
(`789d42e0ffd7ab334b28ba3ac333b6675293e200`); the six original collections
match the canonical unitsdb-ts v2.2.13 projection and `unit_systems` is added
from `unit_systems.yaml`. Unit records carry the schema 2.3.0
`canonical_conversion` and `logarithmic_conversion` blocks (base, kind,
coefficient and optional reference unit/value) and every identifier type
supplied by the release, including `ucum` and `iec-62720`.

Regenerate the bundled files from a unitsdb checkout with PyYAML installed:

```sh
python scripts/build-dataset.py --data-dir ../unitsdb --rev v2.2.13 --out-dir src/unitsdb/data
```

The generator reads the YAML from the given revision without touching the
working tree, is deterministic (no timestamps; CRLF-normalized text
digests), and refuses missing schema-required fields. It records its own
script digest in the provenance block; `python scripts/check_provenance.py`
checks the bundled seals, counts, release pin and workflow pins, and runs in
CI. `ci/native-source.json` is the canonical provenance manifest for the
repository.
