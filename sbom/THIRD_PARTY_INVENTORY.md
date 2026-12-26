# OpsDeck Third-Party Dependency Inventory

Generated automatically from the CycloneDX SBOM files in `sbom/` (updated 2026-12-26).
Treat this inventory as a technical attribution aid, not legal advice; the legal drafts in the
repository remain pending legal review.

## Runtime Python packages (from opsdeck-image.cdx.json)

| Package | Version | License |
|---|---:|---|
| annotated-doc | 0.0.7 | MIT |
| annotated-types | 0.8.0 | MIT |
| anyio | 4.16.0 | MIT |
| apscheduler | 3.11.0 | MIT |
| asyncssh | 2.25.0 | EPL-2.0 OR GPL-2.0-or-later |
| attrs | 26.1.0 | MIT |
| certifi | 2026.11.20 | MPL-2.0 |
| cffi | 2.1.1 | MIT-0 |
| charset-normalizer | 3.5.3 | MIT |
| click | 8.5.1 | BSD-3-Clause |
| cryptography | 51.0.1 | Apache-2.0 OR BSD-3-Clause |
| docker | 7.1.0 | Apache-2.0 |
| fastapi | 0.168.5 | MIT |
| h11 | 0.16.0 | MIT |
| httpcore | 1.0.9 | BSD-3-Clause |
| httpcore2 | 2.18.2 | BSD-3-Clause |
| httptools | 0.9.0 | MIT |
| httpx | 0.28.1 | BSD-3-Clause |
| httpx2 | 2.18.2 | BSD-3-Clause |
| idna | 3.22 | BSD-3-Clause |
| iniconfig | 2.3.1 | MIT |
| jsonschema | 4.26.0 | MIT |
| jsonschema-specifications | 2025.9.1 | MIT |
| mcp | 2.3.0 | MIT |
| mcp-types | 2.3.0 | MIT |
| opentelemetry-api | 1.46.2 | Apache-2.0 |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause |
| pip | 26.3.1 | MIT |
| pluggy | 1.7.0 | MIT |
| psutil | 7.2.2 | BSD-3-Clause |
| pycparser | 3.12 | BSD-3-Clause |
| pydantic | 2.14.4 | MIT |
| pydantic-core | 2.50.5 | MIT |
| pydantic-settings | 2.7.1 | MIT |
| pygments | 2.21.1 | BSD-2-Clause |
| pyjwt | 2.15.1 | MIT |
| pytest | 9.2.0 | MIT |
| python-dotenv | 1.2.5 | BSD-3-Clause |
| python-multipart | 0.0.37 | Apache-2.0 |
| pyyaml | 6.0.5 | MIT |
| referencing | 0.37.0 | MIT |
| requests | 2.34.2 | Apache-2.0 |
| rpds-py | 2026.12.2 | MIT |
| sse-starlette | 4.0.3 | BSD-3-Clause |
| starlette | 1.11.2 | BSD-3-Clause |
| truststore | 0.10.5 | MIT |
| typing-extensions | 4.16.0 | PSF-2.0 |
| typing-inspection | 0.4.5 | MIT |
| tzlocal | 5.4.5 | MIT |
| urllib3 | 2.8.1 | MIT |
| uvicorn | 0.34.0 | BSD-3-Clause |
| uvloop | 0.24.0 | MIT License |
| watchfiles | 1.3.0 | MIT |
| websockets | 17.4 | BSD-3-Clause |

## Alpine base image packages (from opsdeck-image.cdx.json)

| Package | Version | License(s) |
|---|---:|---|
| .python-rundeps | 20261216.025244 | N/A |
| alpine-baselayout | 3.8.0-r0 | GPL-2.0-only |
| alpine-baselayout-data | 3.8.0-r0 | GPL-2.0-only |
| alpine-keys | 2.6-r0 | MIT |
| alpine-release | 3.25.1-r0 | MIT |
| apk-tools | 3.0.15-r0 | GPL-2.0-only |
| busybox | 1.38.0-r13 | GPL-2.0-only |
| busybox-binsh | 1.38.0-r13 | GPL-2.0-only |
| ca-certificates | 20261020-r0 | MPL-2.0 AND MIT |
| ca-certificates-bundle | 20261020-r0 | MPL-2.0 AND MIT |
| gdbm | 1.26-r0 | GPL-3.0-or-later |
| keyutils-libs | 1.6.3-r4 | GPL-2.0-or-later AND LGPL-2.0-or-later |
| krb5-conf | 1.0-r2 | MIT |
| krb5-libs | 1.22.5-r0 | MIT |
| libapk | 3.0.15-r0 | GPL-2.0-only |
| libbz2 | 1.0.8-r6 | bzip2-1.0.6 |
| libcom_err | 1.47.4-r0 | GPL-2.0-or-later AND LGPL-2.0-or-later AND BSD-3-Clause AND MIT |
| libcrypto3 | 3.5.10-r0 | Apache-2.0 |
| libffi | 3.8.3-r0 | MIT |
| libgcc | 15.2.0-r9 | GPL-2.0-or-later AND LGPL-2.1-or-later |
| libintl | 1.0-r0 | LGPL-2.1-or-later |
| libncursesw | 6.6_p20261114-r0 | X11 |
| libnsl | 2.0.1-r2 | LGPL-2.0-or-later |
| libpanelw | 6.6_p20261114-r0 | X11 |
| libssl3 | 3.5.10-r0 | Apache-2.0 |
| libstdc++ | 15.2.0-r9 | GPL-2.0-or-later AND LGPL-2.1-or-later |
| libtirpc | 1.3.5-r1 | BSD-3-Clause |
| libtirpc-conf | 1.3.5-r1 | BSD-3-Clause |
| libuuid | 2.42.4-r3 | BSD-3-Clause |
| libverto | 0.3.2-r2 | MIT |
| musl | 1.2.6-r7 | MIT |
| musl-utils | 1.2.6-r7 | MIT AND BSD-2-Clause AND GPL-2.0-or-later |
| ncurses-terminfo-base | 6.6_p20261114-r0 | X11 |
| readline | 8.3.3-r1 | GPL-3.0-or-later |
| scanelf | 1.3.11-r0 | GPL-2.0-only |
| sqlite-libs | 3.54.1-r1 | blessing |
| ssl_client | 1.38.0-r13 | GPL-2.0-only |
| tzdata | 2026f-r0 | Public-Domain |
| xz-libs | 5.8.5-r0 | 0BSD, GPL-2.0-or-later, LGPL-2.1-or-later, AND, Public-Domain |
| zlib | 1.4-r0 | Zlib |

## Frontend npm packages (from opsdeck-frontend.cdx.json, includes build/test tooling)

| Package | Version | License |
|---|---:|---|
| @adobe/css-tools | 4.5.0 | MIT |
| @alloc/quick-lru | 5.3.0 | MIT |
| @babel/code-frame | 7.29.17 | MIT |
| @babel/compat-data | 7.29.17 | MIT |
| @babel/core | 7.29.17 | MIT |
| @babel/generator | 7.29.17 | MIT |
| @babel/helper-compilation-targets | 7.29.17 | MIT |
| @babel/helper-globals | 7.29.17 | MIT |
| @babel/helper-module-imports | 7.29.17 | MIT |
| @babel/helper-module-transforms | 7.29.17 | MIT |
| @babel/helper-plugin-utils | 7.29.17 | MIT |
| @babel/helper-string-parser | 7.29.17 | MIT |
| @babel/helper-validator-identifier | 7.29.17 | MIT |
| @babel/helper-validator-option | 7.29.17 | MIT |
| @babel/helpers | 7.29.17 | MIT |
| @babel/parser | 7.29.17 | MIT |
| @babel/plugin-transform-react-jsx-self | 7.29.7 | MIT |
| @babel/plugin-transform-react-jsx-source | 7.29.7 | MIT |
| @babel/runtime | 7.29.17 | MIT |
| @babel/template | 7.29.17 | MIT |
| @babel/traverse | 7.29.17 | MIT |
| @babel/types | 7.29.17 | MIT |
| @esbuild/linux-x64 | 0.25.12 | MIT |
| @exodus/bytes | 1.16.0 | MIT |
| @jridgewell/gen-mapping | 0.3.13 | MIT |
| @jridgewell/remapping | 2.3.5 | MIT |
| @jridgewell/resolve-uri | 3.1.3 | MIT |
| @jridgewell/sourcemap-codec | 1.6.0 | MIT |
| @jridgewell/trace-mapping | 0.3.31 | MIT |
| @nodelib/fs.scandir | 2.1.5 | MIT |
| @nodelib/fs.stat | 2.0.5 | MIT |
| @nodelib/fs.walk | 1.2.8 | MIT |
| @playwright/test | 1.65.2 | Apache-2.0 |
| @rolldown/pluginutils | 1.0.0-beta.27 | MIT |
| @rollup/rollup-linux-x64-gnu | 4.70.0 | MIT |
| @testing-library/dom | 10.4.2 | MIT |
| @testing-library/jest-dom | 8.0.0 | MIT |
| @testing-library/react | 16.3.3 | MIT |
| @types/aria-query | 5.0.4 | MIT |
| @types/babel__core | 7.20.5 | MIT |
| @types/babel__generator | 7.27.0 | MIT |
| @types/babel__template | 7.4.4 | MIT |
| @types/babel__traverse | 7.28.0 | MIT |
| @types/chai | 5.2.3 | MIT |
| @types/d3-array | 3.2.2 | MIT |
| @types/d3-color | 3.1.3 | MIT |
| @types/d3-ease | 3.0.2 | MIT |
| @types/d3-interpolate | 3.0.4 | MIT |
| @types/d3-path | 3.1.1 | MIT |
| @types/d3-scale | 4.0.9 | MIT |
| @types/d3-shape | 3.2.0 | MIT |
| @types/d3-time | 3.0.4 | MIT |
| @types/d3-timer | 3.0.2 | MIT |
| @types/deep-eql | 4.0.2 | MIT |
| @types/estree | 1.0.11 | MIT |
| @types/prop-types | 15.7.15 | MIT |
| @types/react | 18.3.32 | MIT |
| @types/react-dom | 18.3.7 | MIT |
| @vitejs/plugin-react | 4.7.0 | MIT |
| @vitest/mocker | 5.1.2 | MIT |
| @vitest/spy | 5.1.2 | MIT |
| @xterm/addon-fit | 0.10.0 | MIT |
| @xterm/xterm | 5.5.0 | MIT |
| ansi-regex | 5.0.1 | MIT |
| ansi-styles | 5.2.0 | MIT |
| any-promise | 1.3.0 | MIT |
| anymatch | 3.1.3 | ISC |
| arg | 5.0.2 | MIT |
| aria-query | 5.3.0 | Apache-2.0 |
| assertion-error | 2.0.1 | MIT |
| autoprefixer | 10.7.1 | MIT |
| baseline-browser-mapping | 2.11.42 | Apache-2.0 |
| bcp-47 | 2.1.2 | MIT |
| bcp-47-match | 2.0.3 | MIT |
| binary-extensions | 2.3.0 | MIT |
| braces | 3.0.3 | MIT |
| browserslist | 4.29.6 | MIT |
| camelcase-css | 2.0.1 | MIT |
| caniuse-lite | 1.0.30001830 | CC-BY-4.0 |
| chai | 6.3.0 | MIT |
| chokidar | 3.6.0 | MIT |
| clsx | 2.1.1 | MIT |
| commander | 4.1.1 | MIT |
| convert-source-map | 2.0.0 | MIT |
| css.escape | 1.5.1 | MIT |
| csstype | 3.2.4 | MIT |
| d3-array | 3.2.5 | ISC |
| d3-color | 3.1.1 | ISC |
| d3-ease | 3.0.2 | BSD-3-Clause |
| d3-format | 3.1.3 | ISC |
| d3-interpolate | 3.0.2 | ISC |
| d3-path | 3.1.1 | ISC |
| d3-scale | 4.0.3 | ISC |
| d3-shape | 3.2.1 | ISC |
| d3-time | 3.1.1 | ISC |
| d3-time-format | 4.1.1 | ISC |
| d3-timer | 3.0.2 | ISC |
| data-urls | 8.0.0 | MIT |
| debug | 4.4.3 | MIT |
| decimal.js | 10.6.0 | MIT |
| decimal.js-light | 2.5.1 | MIT |
| dequal | 2.0.3 | MIT |
| didyoumean | 1.2.2 | Apache-2.0 |
| dlv | 1.1.3 | MIT |
| dom-accessibility-api | 0.6.3 | MIT |
| dom-accessibility-api | 0.5.16 | MIT |
| dom-helpers | 5.2.1 | MIT |
| electron-to-chromium | 1.5.501 | ISC |
| entities | 9.0.0 | BSD-2-Clause |
| es-errors | 1.3.0 | MIT |
| es-module-lexer | 2.3.2 | MIT |
| esbuild | 0.25.12 | MIT |
| escalade | 3.2.0 | MIT |
| estree-walker | 3.0.3 | MIT |
| eventemitter3 | 4.0.7 | MIT |
| expect-type | 1.4.0 | Apache-2.0 |
| fast-equals | 5.4.7 | MIT |
| fast-glob | 3.3.3 | MIT |
| fastq | 1.20.3 | ISC |
| fdir | 6.5.0 | MIT |
| fdir | 6.5.0 | MIT |
| fill-range | 7.1.1 | MIT |
| fraction.js | 5.3.4 | MIT |
| function-bind | 1.1.2 | MIT |
| gensync | 1.0.0-beta.2 | MIT |
| glob-parent | 5.1.2 | ISC |
| glob-parent | 5.1.2 | ISC |
| glob-parent | 6.0.2 | ISC |
| hasown | 2.0.4 | MIT |
| html-encoding-sniffer | 7.0.0 | MIT |
| indent-string | 4.0.0 | MIT |
| internmap | 2.0.3 | ISC |
| is-alphabetical | 2.0.1 | MIT |
| is-alphanumerical | 2.0.1 | MIT |
| is-binary-path | 2.1.0 | MIT |
| is-core-module | 2.18.0 | MIT |
| is-decimal | 2.0.1 | MIT |
| is-extglob | 2.1.1 | MIT |
| is-glob | 4.0.3 | MIT |
| is-number | 7.0.0 | MIT |
| is-potential-custom-element-name | 1.0.1 | MIT |
| jiti | 1.21.7 | MIT |
| js-tokens | 4.0.0 | MIT |
| jsdom | 31.0.1 | MIT |
| jsesc | 3.1.0 | MIT |
| json5 | 2.2.3 | MIT |
| lilconfig | 3.1.5 | MIT |
| lines-and-columns | 1.2.4 | MIT |
| lodash | 4.18.1 | MIT |
| loose-envify | 1.4.0 | MIT |
| lru-cache | 11.5.4 | BlueOak-1.0.0 |
| lru-cache | 5.1.1 | ISC |
| lucide-react | 0.468.0 | ISC |
| lz-string | 1.5.0 | MIT |
| magic-string | 1.4.5 | MIT |
| merge2 | 1.4.1 | MIT |
| micromatch | 4.0.8 | MIT |
| min-indent | 1.0.1 | MIT |
| ms | 2.1.3 | MIT |
| mz | 2.7.0 | MIT |
| nanoid | 3.3.20 | MIT |
| node-releases | 2.0.67 | MIT |
| normalize-path | 3.0.0 | MIT |
| object-assign | 4.1.1 | MIT |
| object-hash | 3.0.0 | MIT |
| obug | 3.0.0 | MIT |
| parse5 | 8.1.1 | MIT |
| parse5-parser-stream | 8.1.1 | MIT |
| path-parse | 1.0.7 | MIT |
| picocolors | 1.1.1 | ISC |
| picomatch | 2.3.2 | MIT |
| picomatch | 4.0.7 | MIT |
| picomatch | 4.0.7 | MIT |
| picomatch | 4.0.7 | MIT |
| pirates | 4.0.7 | MIT |
| playwright | 1.65.2 | Apache-2.0 |
| playwright-core | 1.65.2 | Apache-2.0 |
| postcss | 8.5.34 | MIT |
| postcss-import | 15.1.0 | MIT |
| postcss-js | 4.1.0 | MIT |
| postcss-load-config | 6.0.1 | MIT |
| postcss-nested | 6.2.0 | MIT |
| postcss-selector-parser | 6.1.6 | MIT |
| postcss-value-parser | 4.2.0 | MIT |
| pretty-format | 27.5.1 | MIT |
| prop-types | 15.8.1 | MIT |
| punycode | 2.3.1 | MIT |
| queue-microtask | 1.2.3 | MIT |
| react | 18.3.1 | MIT |
| react-dom | 18.3.1 | MIT |
| react-is | 17.0.2 | MIT |
| react-is | 16.13.1 | MIT |
| react-is | 18.3.1 | MIT |
| react-refresh | 0.17.0 | MIT |
| react-smooth | 4.0.4 | MIT |
| react-transition-group | 4.4.5 | BSD-3-Clause |
| read-cache | 1.0.2 | MIT |
| readdirp | 3.6.0 | MIT |
| recharts | 2.15.4 | MIT |
| recharts-scale | 0.4.5 | MIT |
| redent | 3.0.0 | MIT |
| resolve | 1.22.14 | MIT |
| reusify | 1.1.0 | MIT |
| rollup | 4.70.0 | MIT |
| run-parallel | 1.2.0 | MIT |
| saxes | 6.0.0 | ISC |
| scheduler | 0.23.2 | MIT |
| semver | 6.3.2 | ISC |
| source-map-js | 1.3.0 | BSD-3-Clause |
| std-env | 4.3.0 | MIT |
| strip-indent | 3.0.0 | MIT |
| sucrase | 3.35.1 | MIT |
| supports-preserve-symlinks-flag | 1.0.0 | MIT |
| tailwindcss | 3.4.19 | MIT |
| thenify | 3.3.1 | MIT |
| thenify-all | 1.6.0 | MIT |
| tiny-invariant | 1.3.3 | MIT |
| tinybench | 6.2.5 | MIT |
| tinyexec | 1.5.0 | MIT |
| tinyglobby | 0.2.17 | MIT |
| tldts | 7.6.4 | MIT |
| tldts-core | 7.6.4 | MIT |
| to-regex-range | 5.0.1 | MIT |
| tough-cookie | 6.1.0 | BSD-3-Clause |
| tr46 | 7.0.0 | MIT |
| ts-interface-checker | 0.1.13 | Apache-2.0 |
| typescript | 5.9.3 | Apache-2.0 |
| undici | 8.14.1 | MIT |
| update-browserslist-db | 1.4.0 | MIT |
| util-deprecate | 1.0.2 | MIT |
| victory-vendor | 36.9.2 | MIT AND ISC |
| vite | 6.4.6 | MIT |
| vitest | 5.1.2 | MIT |
| w3c-xmlserializer | 6.0.0 | MIT |
| webidl-conversions | 8.0.1 | BSD-2-Clause |
| whatwg-mimetype | 5.0.0 | MIT |
| whatwg-url | 17.3.0 | MIT |
| why-is-node-running | 3.2.1 | MIT |
| xml-name-validator | 5.0.0 | Apache-2.0 |
| xmlchars | 2.2.0 | MIT |
| yallist | 3.1.1 | ISC |

## Notes

- Python runtime packages are installed in the Alpine runtime image (`python:3.12-alpine` + `backend/requirements.lock` with hashes, pip pinned to 26.3.1, psutil 7.2.2).
- Frontend inventory covers all entries in `frontend/package-lock.json` (`npm ci`), including dev/test tooling not shipped in the production image.
- Alpine packages are inherited from the pinned `python:3.12-alpine` image plus `apk upgrade --no-cache` and `libstdc++`; license texts are in `licenses/alpine-license-texts.txt` and `licenses/common-license-texts.txt`.
- Full license/notice texts for Python and npm packages are collected in `licenses/python-npm-license-texts.txt`.
- Node.js, Docker CLI/Compose and socket-proxy/HAProxy attributions are in `licenses/container-image-notices.txt`.
- `opsdeck-source.cdx.json` is the Syft source-tree SBOM (direct manifests); use the image/frontend SBOMs for complete runtime coverage.
