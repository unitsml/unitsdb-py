#!/usr/bin/env python3
"""Check the bundled dataset, manifest and canonical provenance manifest agree.

`ci/native-source.json` pins the unitsdb release and the projection script.
`src/unitsdb/data/manifest.json` seals the two bundled assets, and
`src/unitsdb/data/unitsdb.json` records the same release in its provenance
block. This script checks that:

* the manifest asset SHA-256 seals match the actual bundled files;
* the manifest table counts, provenance counts and bundled record counts
  agree, and the manifest lookup-key inventory matches the index;
* the provenance data pin and file/schema digests match the canonical
  manifest and the projection script digest matches `scripts/build-dataset.py`;
* the workflow actions are pinned to full commit SHAs with version comments.

Run from the repository root: ``python scripts/check_provenance.py``.
The script uses only the standard library and never touches the network.
"""
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
CANONICAL = ROOT / "ci/native-source.json"
DATA = ROOT / "src/unitsdb/data"
SCRIPT = ROOT / "scripts/build-dataset.py"
WORKFLOWS = ROOT / ".github/workflows"

EXPECTED_DATA_FILES = (
    "currencies.yaml",
    "dimensions.yaml",
    "prefixes.yaml",
    "quantities.yaml",
    "scales.yaml",
    "unit_systems.yaml",
    "units.yaml",
)


class CheckError(Exception):
    pass


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def require(condition, message):
    if not condition:
        raise CheckError(message)


def text_digest(data):
    return "sha256:" + sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def check_bundle(manifest):
    unitsdb_bytes = (DATA / "unitsdb.json").read_bytes()
    index_bytes = (DATA / "lookup-index.json").read_bytes()
    require(manifest["asset_sha256"]["unitsdb.json"] == sha256(unitsdb_bytes).hexdigest(),
            "manifest unitsdb.json seal differs from the bundled bytes")
    require(manifest["asset_sha256"]["lookup-index.json"] == sha256(index_bytes).hexdigest(),
            "manifest lookup-index.json seal differs from the bundled bytes")
    dataset = json.loads(unitsdb_bytes)
    index = json.loads(index_bytes)
    provenance = dataset["provenance"]
    counts = {
        "units": len(dataset["units"]),
        "prefixes": len(dataset["prefixes"]),
        "dimensions": len(dataset["dimensions"]),
        "quantities": len(dataset["quantities"]),
        "unit_systems": len(dataset["unit_systems"]),
        "currencies": len(dataset["currencies"]),
        "scales": len(dataset["scales"]),
    }
    require(manifest["tables"] == counts, "manifest tables differ from the bundled dataset")
    require(provenance["counts"] == counts, "provenance counts differ from the bundled dataset")
    require(manifest["lookup_keys"] == {kind: len(entries) for kind, entries in index.items()},
            "manifest lookup inventory differs from lookup-index.json")
    return dataset, provenance, index


def check_projection(manifest, dataset, index):
    canonical = load_json(CANONICAL)
    data = canonical["data"]
    provenance = dataset["provenance"]
    release = provenance["data"]
    require(release["repository"] == "https://github.com/" + data["repository"],
            "provenance data repository differs from the canonical manifest")
    require(release["commit"] == data["revision"],
            "provenance data commit differs from the canonical manifest")
    require(release["tag"] == data["tag"],
            "provenance data tag differs from the canonical manifest")
    require(release["schema_version"] == data["schema_version"],
            "provenance schema_version differs from the canonical manifest")
    require(manifest["data_release"]["commit"] == data["revision"],
            "manifest data_release commit differs from the canonical manifest")
    require(manifest["data_release"]["tag"] == data["tag"],
            "manifest data_release tag differs from the canonical manifest")

    script_digest = text_digest(SCRIPT.read_bytes())
    require(provenance["generator"]["script"] == "scripts/build-dataset.py",
            "provenance names an unexpected projection script")
    require(provenance["generator"]["script_digest"] == script_digest,
            "provenance script_digest differs from scripts/build-dataset.py; regenerate the dataset")
    require(manifest["producer"]["script_digest"] == script_digest,
            "manifest producer script_digest differs from scripts/build-dataset.py")
    require(manifest["producer"]["script"] == data["projection"]["script"],
            "manifest producer script differs from the canonical manifest")
    require(set(release["files"]) == set(EXPECTED_DATA_FILES),
            "provenance data files inventory is incomplete")
    require(len(release["schemas"]) == len(EXPECTED_DATA_FILES),
            "provenance schemas inventory is incomplete")
    for kind, entries in index.items():
        for key, (table, offset) in entries.items():
            require(table in dataset and 0 <= offset < len(dataset[table]),
                    f"lookup {kind}/{key} points outside the bundled dataset")


def check_workflows():
    pinned = re.compile(r"^[0-9a-f]{40}$")
    for path in sorted(WORKFLOWS.glob("*.yml")) + sorted(WORKFLOWS.glob("*.yaml")):
        text = path.read_text(encoding="utf-8")
        for line in text.splitlines():
            match = re.search(r"uses:\s*([^\s#]+)(?:\s+#\s*(.+))?$", line.strip())
            if not match:
                continue
            target = match.group(1)
            if target.startswith("./"):
                continue
            require("@" in target, f"{path.name}: unpinned action {target}")
            ref = target.rsplit("@", 1)[1]
            require(pinned.fullmatch(ref) is not None,
                    f"{path.name}: action {target} is not pinned to a full commit SHA")
            require(match.group(2), f"{path.name}: action {target} has no version comment")


def check_tests(canonical):
    for test in canonical.get("tests", []):
        require((ROOT / test).is_file(), f"canonical manifest names a missing test {test}")


def main():
    manifest = load_json(DATA / "manifest.json")
    canonical = load_json(CANONICAL)
    dataset, provenance, index = check_bundle(manifest)
    check_projection(manifest, dataset, index)
    check_workflows()
    check_tests(canonical)
    print("bundled dataset, manifest, provenance, canonical pin and workflow pins agree")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except CheckError as error:
        print(f"provenance check failed: {error}", file=sys.stderr)
        sys.exit(1)
