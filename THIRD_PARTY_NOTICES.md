# Third-Party Notices — OpsDeck

**DRAFT FOR LEGAL REVIEW — NOT LEGAL ADVICE.** This notice summarizes
third-party components used by OpsDeck. It does not replace the full license
texts: before any distribution, include a `licenses/` directory containing the
exact license and notice files shipped by each dependency. Versions are those
verified in the build/test environment on 2026-12-26; regenerate this file
when dependencies are updated.

OpsDeck original code is licensed separately under the OpsDeck Source-Available
Personal License 1.0 (see LICENSE).
Third-party components remain under their own licenses and are not relicensed by
OpsDeck's license.

Attribution package (generated 2026-12-26):
- `sbom/opsdeck-image.cdx.json` — CycloneDX SBOM of the built Alpine runtime image
  (54 Python packages including pinned pip 26.3.1 and psutil 7.2.2, 40 Alpine packages, binaries/files).
- `sbom/opsdeck-frontend.cdx.json` — CycloneDX SBOM of the frontend lockfile
  (241 npm packages, including dev/test tooling).
- `sbom/opsdeck-source.cdx.json` — source-manifest SBOM (direct dependencies).
- `sbom/THIRD_PARTY_INVENTORY.md` — human-readable component/license
  inventory generated from the SBOMs.
- `licenses/python-npm-license-texts.txt` — per-package license metadata and
  collected notices (295 sections).
- `licenses/npm-missing-licenses.txt` — upstream notices for the four npm
  entries without bundled license files (`@esbuild/linux-x64`, `saxes`,
  `victory-vendor`, `dlv`; dlv uses package metadata + standard MIT text
  because upstream ships no LICENSE file).
- `licenses/container-image-notices.txt` — Node.js 22.24.0, Docker CLI
  29.10.2/Compose v5.8.1 and `tecnativa/docker-socket-proxy`/HAProxy 3.4.10
  notices and license texts.
- `licenses/alpine-license-texts.txt` — standard license texts for licenses used
  by Alpine/Python packages in the runtime image (SPDX license-list-data).
- `licenses/common-license-texts.txt` — canonical GPL/LGPL/Apache/BSD/CC texts.

## Python dependencies (`backend/requirements.txt`)

| Component | Version | License | Notes |
|---|---:|---|---|
| FastAPI | 0.168.5 | MIT | Upgraded from 0.115.6 for Starlette security fixes |
| Uvicorn | 0.34.0 | BSD-3-Clause | |
| pydantic-settings | 2.7.1 | MIT | |
| psutil | 7.2.2 | BSD-3-Clause | Alpine/musl wheel-compatible; API-compatible with 6.x usage |
| docker (Python SDK) | 7.1.0 | Apache-2.0 | Include Apache-2.0 text/NOTICE if present |
| httpx | 0.28.1 | BSD-3-Clause | |
| PyJWT | 2.15.1 | MIT | |
| pytest | 9.2.0 | MIT | Test-only |
| asyncssh | 2.25.0 | **EPL-2.0 OR GPL-2.0-or-later** | Use under **EPL-2.0**; keep unmodified, retain notices, make EPL source available. Do not use GPL option in proprietary distributions |
| cryptography | 51.0.1 | Apache-2.0 OR BSD-3-Clause | |
| APScheduler | 3.11.0 | MIT | |
| python-multipart | 0.0.37 | Apache-2.0 | |
| mcp | 2.3.0 | MIT | |

Complete runtime Python license inventory (54 packages) is in
`sbom/THIRD_PARTY_INVENTORY.md`. Notable transitive packages: MIT (anyio,
pydantic, PyYAML, urllib3, watchfiles, etc.), BSD-3-Clause (starlette 1.11.2, click,
httpcore, idna, python-dotenv, websockets, etc.), Apache-2.0 (requests,
packaging, opentelemetry-api), **certifi 2026.11.20 — MPL-2.0** (file-level
copyleft: keep unmodified, retain MPL license, make certifi source available),
typing_extensions — PSF-2.0. No GPL/AGPL/SSPL runtime dependency other than the
dual-licensed asyncssh option (select EPL-2.0).

## Frontend dependencies (`frontend/package.json`)

Production dependencies: `react` and `react-dom` (MIT), `lucide-react` (ISC),
`@xterm/xterm` and `@xterm/addon-fit` (MIT), `recharts` (MIT, with d3
subpackages ISC/BSD). Lockfile tree (241 packages, `npm sbom` CycloneDX) was scanned as:
MIT 199, ISC 23, Apache-2.0 10, BSD-3-Clause 4, BSD-2-Clause 2, CC-BY-4.0 1
(`caniuse-lite`), `lru-cache` (BlueOak-1.0.0), `victory-vendor` (MIT AND ISC). Development tools include TypeScript and
Playwright (Apache-2.0), Vite (MIT), Vitest (MIT), Tailwind CSS (MIT),
Testing Library (MIT), jsdom (MIT). `caniuse-lite` requires attribution under
CC-BY-4.0; include its notice in distributed frontend artifacts.

## Container images referenced by `docker-compose.yml`

- `python:3.12-alpine@sha256:3ed2...` (Alpine 3.25 base) — includes musl,
  BusyBox, OpenSSL, Python and other Alpine packages under MIT/GPL/LGPL/BSD/
  Apache/MPL/PSF/X11/Zlib/0BSD licenses; distributing the built image requires
  preserving notices and satisfying GPL/LGPL source availability obligations
  for those components.
- `node:22-bookworm-slim@sha256:c887...` — frontend build stage.
- `node:22-alpine@sha256:83d9...` — runtime Node.js 22.24.0 binary and npm
  copied into the image (license included in
  `licenses/container-image-notices.txt`).
- `docker:29-cli@sha256:cc8d...` — Docker CLI 29.10.2 binary, Apache-2.0.
- Docker Compose v5.8.1 — rebuilt in the Dockerfile from the upstream v5.8.1
  source using `golang:1.27.5-alpine` with Go 1.27.5 and patched Go modules
  (`golang.org/x/net 0.64.0`, `golang.org/x/crypto 0.60.0`, OpenTelemetry
  1.47.0). Upstream LICENSE/NOTICE are included in
  `licenses/container-image-notices.txt`.
- `tecnativa/docker-socket-proxy@sha256:2cfd...` — project license Apache-2.0;
  image also contains HAProxy 3.4.10 (GPL-2.0-or-later) and Alpine packages.
  Used as a separate container over the Docker socket; if redistributing the
  image, preserve its notices and comply with HAProxy/Alpine obligations.
- `nginx:alpine` (used by AIOStreams stack outside this repo) — BSD-2-Clause.

## Actions before publication

- [x] Generate CycloneDX SBOMs (`sbom/`) and dependency inventory
  (`sbom/THIRD_PARTY_INVENTORY.md`) for Python, npm and Alpine base packages
  (2026-12-26).
- [x] Add `licenses/` with available per-package Python/npm notice texts, Alpine/Python
  SPDX license texts and common license texts (2026-12-26).
- [x] Resolved npm entries without bundled texts (`licenses/npm-missing-licenses.txt`)
  and added upstream notices for Node.js, Docker CLI/Compose and the proxy/HAProxy
  (`licenses/container-image-notices.txt`).
- [x] Resolve container-image advisories: replaced the Debian base with Alpine
  + `apk upgrade`, patched/updated Python packages, upgraded Docker CLI and
  rebuilt Docker Compose with Go 1.27.5/patched modules (131 unique advisories
  in the previous image -> 1 residual advisory `GO-2026-4610`, Windows-only,
  from the local Compose build marked `(devel)`; documented in
  `docs/SECURITY-ADVISORIES-2026-12-26.md`). Dependency lockfiles remain
  OSV-clean; residual container findings must be monitored on each base/tool
  update.
- [x] Confirm no dependency source has been modified; `asyncssh` and `certifi`
  are used unmodified (EPL-2.0 and MPL-2.0 obligations remain as above).
- [ ] Re-run OSV/SCA and refresh SBOMs/inventory in CI on every dependency
  update; include the `licenses/` and `sbom/` directories in any binary/source
  distribution and re-verify before publishing legal documents.
- [ ] Legal review of license drafts (`LICENSE`, `COMMERCIAL-LICENSE.md`,
  `CLA.md`) and completion of placeholders before publication.
