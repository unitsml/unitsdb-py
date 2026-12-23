import hashlib
import importlib.resources
import json
import unittest

import unitsdb

EXPECTED_TABLES = {
    "units": 445,
    "prefixes": 33,
    "dimensions": 93,
    "quantities": 202,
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
                         "8f87f143f51c01096add553401904c8bb8697e16")
        self.assertEqual(manifest["data_release"]["tag"], "v2.2.7")
        self.assertEqual(manifest["data_release"]["schema_version"], "2.2.0")
        self.assertEqual(data["repository"], "https://github.com/unitsml/unitsdb")
        self.assertEqual(data["commit"], "8f87f143f51c01096add553401904c8bb8697e16")
        self.assertEqual(data["tag"], "v2.2.7")
        self.assertEqual(data["schema_version"], "2.2.0")
        # The upstream release file digests pin the exact unitsdb v2.2.7 data.
        self.assertEqual(data["files"]["units.yaml"],
                         "sha256:871fac96c4a80e064558c58b23419dc035f3093981833fa16721adc9acba6490")
        self.assertEqual(data["files"]["quantities.yaml"],
                         "sha256:821769aff084c7d6d4269195106961da63c43cf977e5a811ec14a42da6b014a6")
        self.assertEqual(data["files"]["unit_systems.yaml"],
                         "sha256:be235beedc5c372f7fd47407e631af8750d2547c5e32a3c5e1c636ea9879d669")
        self.assertEqual(unitsdb.provenance()["generator"]["script"],
                         "scripts/build-dataset.py")

    def test_final_unitsdb_data_revision(self):
        # UnitsDB b210137 defined the US hundredweight as hecto-pound; v2.2.7
        # keeps that definition.
        cwt = unitsdb.find("unit_id", "NISTu230")
        self.assertEqual(cwt["root_units"], [{
            "power": 1, "unit_reference": {"id": "NISTu201"}, "prefix_reference": {"id": "NISTp10_2"},
        }])
        # v2.2.7 restores the degK compatibility symbol on kelvin; the
        # current unit wins the symbol lookup over the historic realization.
        kelvin = unitsdb.find("unit_symbol", "degK")
        self.assertIn({"type": "nist", "id": "NISTu5"}, kelvin["identifiers"])
        self.assertIn({"type": "unitsml", "id": "u:kelvin"}, kelvin["identifiers"])
        self.assertIsNone(kelvin.get("status"))
        self.assertIn("degK", [symbol["id"] for symbol in kelvin["symbols"]])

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
