import hashlib
import importlib.resources
import json
import unittest

import unitsdb

EXPECTED_TABLES = {
    "units": 487,
    "prefixes": 33,
    "dimensions": 95,
    "quantities": 206,
    "unit_systems": 8,
    "currencies": 178,
    "scales": 5,
}


class InstalledDataTests(unittest.TestCase):
    def test_packaged_bytes_match_sealed_manifest(self):
        assets = importlib.resources.files("unitsdb").joinpath("data")
        manifest = json.loads(assets.joinpath("manifest.json").read_text(encoding="utf-8"))
        for name in ("unitsdb.json", "lookup-index.json"):
            with self.subTest(asset=name):
                digest = hashlib.sha256(assets.joinpath(name).read_bytes()).hexdigest()
                self.assertEqual(manifest["asset_sha256"][name], digest)
        self.assertEqual(unitsdb.dataset_bytes(), assets.joinpath("unitsdb.json").read_bytes())

    def test_every_lookup_resolves_its_sealed_record(self):
        assets = importlib.resources.files("unitsdb").joinpath("data")
        dataset = json.loads(assets.joinpath("unitsdb.json").read_bytes())
        index = json.loads(assets.joinpath("lookup-index.json").read_bytes())
        for kind, entries in index.items():
            for key, (collection, offset) in entries.items():
                with self.subTest(kind=kind, key=key):
                    self.assertEqual(unitsdb.find(kind, key), dataset[collection][offset])
        for collection in unitsdb.Collection:
            self.assertEqual(unitsdb.records(collection), dataset[collection.value])

    def test_manifest_inventories_match_the_dataset(self):
        manifest = unitsdb.manifest()
        provenance = unitsdb.provenance()
        self.assertEqual(manifest["tables"], EXPECTED_TABLES)
        self.assertEqual(provenance["counts"], EXPECTED_TABLES)
        assets = importlib.resources.files("unitsdb").joinpath("data")
        index = json.loads(assets.joinpath("lookup-index.json").read_bytes())
        self.assertEqual(manifest["lookup_keys"],
                         {kind: len(entries) for kind, entries in index.items()})
        for collection, count in EXPECTED_TABLES.items():
            self.assertEqual(len(unitsdb.records(collection)), count)

    def test_unitsdb_release_pin_and_file_checksums(self):
        manifest = unitsdb.manifest()
        data = unitsdb.provenance()["data"]
        self.assertEqual(manifest["schema"], "unitsdb.canonical-projection/1")
        self.assertEqual(manifest["producer"]["repository"],
                         "https://github.com/unitsml/unitsdb-py")
        self.assertEqual(manifest["producer"]["script"], "scripts/build-dataset.py")
        self.assertEqual(manifest["data_release"]["commit"],
                         "75613c91e1562deae2767b3331447b3222cf32b1")
        self.assertEqual(manifest["data_release"]["tag"], "v2.2.12")
        self.assertEqual(manifest["data_release"]["schema_version"], "2.3.0")
        self.assertEqual(data["repository"], "https://github.com/unitsml/unitsdb")
        self.assertEqual(data["commit"], "75613c91e1562deae2767b3331447b3222cf32b1")
        self.assertEqual(data["tag"], "v2.2.12")
        self.assertEqual(data["schema_version"], "2.3.0")
        # The upstream release file digests pin the exact unitsdb v2.2.12 data.
        self.assertEqual(data["files"]["units.yaml"],
                         "sha256:0e1e7365f5527596656d550628c96e4b1153587d4cff029abaf08944e01421b9")
        self.assertEqual(data["files"]["quantities.yaml"],
                         "sha256:32e68f2a87ed6d909fce5fa56bfa6e33360eebed9c478fdf5b5a57a4aa94e42b")
        self.assertEqual(data["files"]["unit_systems.yaml"],
                         "sha256:a6a1490501744402129cffb96e9bbad47952dfe7a486964c3efc56696657a851")
        self.assertEqual(unitsdb.provenance()["generator"]["script"],
                         "scripts/build-dataset.py")

    def test_final_unitsdb_data_revision(self):
        # UnitsDB b210137 defined the US hundredweight as hecto-pound; v2.2.10
        # keeps that definition.
        cwt = unitsdb.find("unit_id", "NISTu230")
        self.assertEqual(cwt["root_units"], [{
            "power": 1, "unit_reference": {"id": "NISTu201"}, "prefix_reference": {"id": "NISTp10_2"},
        }])
        # v2.2.8 restores the degK compatibility symbol on kelvin; the
        # current unit wins the symbol lookup over the historic realization.
        kelvin = unitsdb.find("unit_symbol", "degK")
        self.assertIn({"type": "nist", "id": "NISTu5"}, kelvin["identifiers"])
        self.assertIn({"type": "unitsml", "id": "u:kelvin"}, kelvin["identifiers"])
        self.assertIsNone(kelvin.get("status"))
        self.assertIn("degK", [symbol["id"] for symbol in kelvin["symbols"]])

    def test_schema_2_3_0_logarithmic_conversions(self):
        units = unitsdb.records(unitsdb.Collection.UNITS)
        logarithmic = {unit["short"]: unit["logarithmic_conversion"]
                       for unit in units if "logarithmic_conversion" in unit}
        self.assertEqual(set(logarithmic), {
            "neper", "bel", "decibel", "decibel_milliwatt",
            "decibel_watt", "decibel_volt", "decibel_microvolt",
        })
        # A ratio level keeps only base, kind and coefficient; a referenced
        # level adds the reference unit id and the exact reference value.
        self.assertEqual(logarithmic["neper"],
                         {"base": "e", "kind": "field", "coefficient": "1"})
        self.assertEqual(logarithmic["decibel"],
                         {"base": "10", "kind": "power", "coefficient": "10"})
        self.assertEqual(logarithmic["decibel_milliwatt"], {
            "base": "10", "kind": "power", "coefficient": "10",
            "reference_unit": {"id": "NISTu14"}, "reference_value": "0.001",
        })
        self.assertEqual(logarithmic["decibel_microvolt"], {
            "base": "10", "kind": "field", "coefficient": "20",
            "reference_unit": {"id": "NISTu16"}, "reference_value": "0.000001",
        })
        # The three units added with schema 2.3.0 are addressable.
        for unit_id in ("u:decibel_watt", "u:decibel_volt", "u:decibel_microvolt"):
            self.assertIn(unit_id, [item["id"] for item in unitsdb.find("unit_id", unit_id)["identifiers"]])
        # canonical_conversion reaches every unit with a linear conversion path.
        self.assertEqual(sum(1 for unit in units if "canonical_conversion" in unit), 448)
        self.assertNotIn("canonical_conversion", unitsdb.find("unit_id", "u:neper"))

    def test_schema_2_3_0_identifier_types(self):
        units = unitsdb.records(unitsdb.Collection.UNITS)
        prefixes = unitsdb.records(unitsdb.Collection.PREFIXES)
        self.assertEqual(sum(1 for unit in units
                             for item in unit["identifiers"] if item["type"] == "iec-62720"), 347)
        self.assertEqual(sum(1 for unit in units
                             for item in unit["identifiers"] if item["type"] == "ucum"), 148)
        self.assertEqual(sum(1 for prefix in prefixes
                             for item in prefix["identifiers"] if item["type"] == "ucum"), 24)
        meter = unitsdb.find(unitsdb.Lookup.UNIT_ID, "NISTu1")
        self.assertEqual(meter["identifiers"], [
            {"type": "nist", "id": "NISTu1"},
            {"type": "unitsml", "id": "u:meter"},
            {"type": "ucum", "id": "m"},
            {"type": "iec-62720", "id": "0112/2///62720#UAA726"},
        ])
        # Every identifier type is a lookup key.
        self.assertEqual(unitsdb.find("unit_id", "0112/2///62720#UAA726"), meter)
        self.assertEqual(unitsdb.find("record_id", "0112/2///62720#UAA726"), meter)
        self.assertEqual([item["id"] for item in unitsdb.find("prefix_id", "u")["identifiers"]],
                         ["NISTp10_-6", "p:micro", "u"])

    def test_record_id_resolves_shared_ucum_codes_to_the_unit(self):
        # "m" is the UCUM code of both the metre and the milli prefix. The
        # per-collection lookups keep them apart, and the cross-collection
        # record_id lookup resolves the unit first.
        self.assertEqual(unitsdb.find("unit_id", "m")["short"], "meter")
        self.assertEqual(unitsdb.find("prefix_id", "m")["short"], "milli")
        self.assertEqual(unitsdb.find("record_id", "m")["short"], "meter")
        self.assertEqual(unitsdb.find("record_id", "p:milli")["short"], "milli")
        self.assertEqual(unitsdb.find("record_id", "NISTp10_-3")["short"], "milli")

    def test_unit_systems_are_bundled_and_addressable(self):
        systems = unitsdb.records(unitsdb.Collection.UNIT_SYSTEMS)
        self.assertEqual(len(systems), 8)
        si_base = unitsdb.find(unitsdb.Lookup.UNIT_SYSTEM_SHORT, "si-base")
        self.assertEqual(si_base["identifiers"], [
            {"type": "nist", "id": "SI_base"},
            {"type": "unitsml", "id": "us:si-base"},
        ])
        self.assertTrue(si_base["acceptable"])
        self.assertEqual(unitsdb.find(unitsdb.Lookup.UNIT_SYSTEM_ID, "us:si-base"), si_base)
        iso = unitsdb.find("unit_system_short", "iso-4217")
        self.assertEqual(iso["identifiers"], [{"type": "unitsml", "id": "us:iso-4217"}])
        self.assertFalse(iso["acceptable"])
        self.assertEqual(unitsdb.find("unit_system_id", "us:iso-4217"), iso)
        self.assertIsNone(unitsdb.find("unit_system_short", "not-a-system-827364"))
        # Unit records still reference their unit systems.
        metre = unitsdb.find("unit_id", "NISTu1")
        self.assertEqual(metre["unit_system_reference"],
                         [{"type": "unitsml", "id": "si-base"}])

    def test_lookup_case_unknown_and_invalid_kinds(self):
        self.assertEqual(unitsdb.find("currency_code", "usd"),
                         unitsdb.find("currency_code", "USD"))
        self.assertIsNone(unitsdb.find("unit_symbol", "not-a-unit-827364"))
        with self.assertRaises(ValueError):
            unitsdb.find("not-a-kind", "m")
        with self.assertRaises(ValueError):
            unitsdb.records("not-a-collection")

    def test_returned_records_are_detached(self):
        original = unitsdb.find("unit_symbol", "m")
        self.assertIsNotNone(original)
        changed = unitsdb.find("unit_symbol", "m")
        changed["caller_mutation"] = True
        self.assertEqual(unitsdb.find("unit_symbol", "m"), original)
        records = unitsdb.records("units")
        records.clear()
        self.assertTrue(unitsdb.records("units"))
