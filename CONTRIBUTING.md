# Contributing

Contributions to `unitsdb-py` are welcome.

## Development

```sh
python -m venv .venv && . .venv/bin/activate
python scripts/ci.py install-wheel   # build the wheel and install it in .ci-venv
python scripts/ci.py test-installed  # replay the installed tests
```

`tests/test_localized_names.py` holds function-style tests; run it with
`pytest` when available. `python scripts/check_provenance.py` checks the
bundled dataset seals, counts, release pin and workflow pin syntax without
network access.

The bundled dataset in `src/unitsdb/data/` is generated from a unitsdb
release with PyYAML installed:

```sh
python -m pip install pyyaml
python scripts/build-dataset.py --data-dir ../unitsdb --rev v2.2.13 --out-dir src/unitsdb/data
```

Regenerate the dataset whenever `scripts/build-dataset.py` changes or the
pinned unitsdb release moves; the provenance block records the script
digest and the release file digests.

## Pull Requests

- Branch from `main`; never commit or push directly to `main`.
- Keep changes focused and add or update tests for behavior changes.
- Run the relevant tests and `python scripts/check_provenance.py`.
- Do not change dependency requirements or version numbers without
  maintainer agreement.

By contributing, you agree to follow the project's
[Code of Conduct](CODE_OF_CONDUCT.md).
