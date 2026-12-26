# OpsDeck SBOM

Generated on 2026-12-26 with Syft 1.58.0 and npm (`npm sbom`).

| File | Scope | Tool |
|---|---|---|
| `opsdeck-image.cdx.json` | Built runtime image `mi9-control/dashboard:latest` (Python, Alpine base, binaries/files) | `syft scan docker:mi9-control/dashboard:latest -o cyclonedx-json` |
| `opsdeck-frontend.cdx.json` | Frontend npm dependency tree from `frontend/package-lock.json` (241 packages, including dev tooling) | `npm sbom --sbom-format=cyclonedx` |
| `opsdeck-source.cdx.json` | Source-tree manifests only (direct dependencies) | `syft scan dir:.` with vendor/cache exclusions |
| `THIRD_PARTY_INVENTORY.md` | Human-readable dependency/license inventory derived from the SBOMs | generated script |

License texts and copyright notices are under `../licenses/`.
`SHA256SUMS` contains checksums of the SBOM files in this directory.
