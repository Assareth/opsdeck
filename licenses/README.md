# Third-party license texts

Generated on 2026-12-26 from the pinned Alpine build environment, the built
runtime image and the SBOMs in `../sbom/`. These files are attribution artifacts,
not a substitute for legal review.

- `python-npm-license-texts.txt`: 54 Python distributions in the runtime image
  (including pinned pip 26.3.1, psutil 7.2.2 and requests 2.34.2) and 241
  installed npm entries, with license metadata and collected notices (295 sections).
- `npm-missing-licenses.txt`: upstream texts/notices for the four npm entries
  without bundled license files (`@esbuild/linux-x64`, `saxes`,
  `victory-vendor`, `dlv`; dlv uses package metadata + standard MIT text
  because upstream ships no LICENSE file).
- `alpine-license-texts.txt`: SPDX standard texts for licenses used by the 40
  Alpine/Python packages in the runtime image (MIT, GPL/LGPL, Apache-2.0, MPL-2.0,
  BSD, ISC, PSF-2.0, X11, Zlib, 0BSD, bzip2, etc.).
- `common-license-texts.txt`: canonical GPL/LGPL/Apache/BSD/CC license texts.
- `container-image-notices.txt`: Node.js 22.24.0 license, Docker CLI
  29.10.2/Compose v5.8.1 LICENSE/NOTICE, `tecnativa/docker-socket-proxy`
  Apache-2.0 license and HAProxy 3.4.10 GPL-2.0-or-later text.
- `../sbom/opsdeck-image.cdx.json`, `../sbom/opsdeck-frontend.cdx.json`,
  `../sbom/opsdeck-source.cdx.json`: CycloneDX SBOM files.
- `../sbom/THIRD_PARTY_INVENTORY.md`: component/license inventory.

Before distributing a built container image or binary, keep these notice files
alongside the distribution and refresh them when dependencies change. In
particular, `asyncssh` (EPL-2.0) and `certifi` (MPL-2.0) must stay unmodified;
if they are ever patched, publish the modifications under the respective
license. `caniuse-lite` (CC-BY-4.0) attribution is included in the frontend
inventory and license texts.
