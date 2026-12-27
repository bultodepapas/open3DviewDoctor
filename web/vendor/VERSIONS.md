# Vendored libraries

Fetched on 2026-12-26 from the npm registry, once. Nothing here is loaded from the network at
run time. `tests/web/test_vendor.py` compares every file with the hashes below.

| Library | Version | Licence | Source | SHA-256 of the package |
| --- | --- | --- | --- | --- |
| three.js | 0.187.0 (2026-10-30) | MIT | <https://registry.npmjs.org/three/-/three-0.187.0.tgz> | `ff540832ded0cfe919764d24a3d88f3e2a05f23303f876423e4f893841e90728` |
| NiiVue | 0.69.0 (2026-05-20) | BSD-2-Clause | <https://registry.npmjs.org/@niivue/niivue/-/niivue-0.69.0.tgz> | `6e9a6a471b428eb3b258a0086beca9187d95e43a781a39e8a519c6da246af485` |

Both archives also matched the SHA-512 integrity value the registry publishes.

**Why these versions.** three.js 0.188.0 was five days old on the fetch date; 0.187.0 is the
release before it. NiiVue 0.69.0 is the current stable release; 1.0.0 was still a release
candidate (rc.355).

## Files

| File | Taken from | SHA-256 | Changed |
| --- | --- | --- | --- |
| `three/three.module.js` | `build/three.module.js` | `104f56145899722094556490d787aae0617cc2fc3382f31df02d724ea1aee341` | no |
| `three/three.core.js` | `build/three.core.js` | `613e370f76638fdef83926642bf256dc9615684922de1ce1f63a8583e5d78578` | no |
| `three/addons/loaders/GLTFLoader.js` | `examples/jsm/loaders/GLTFLoader.js` | `eedeafc3e90a360570045e72005333a2abde65f96bc332be1b05a19d0241460d` | import path |
| `three/addons/controls/OrbitControls.js` | `examples/jsm/controls/OrbitControls.js` | `ab8eee754d1c92e54353ef104827d63eb716ca5ebe33797702091b48fa847c39` | import path |
| `three/addons/utils/BufferGeometryUtils.js` | `examples/jsm/utils/BufferGeometryUtils.js` | `dba1b5dccc418f494eae6f1e731ec82734b2eaf3321b1db04c4321b16c1ea549` | import path |
| `three/addons/utils/SkeletonUtils.js` | `examples/jsm/utils/SkeletonUtils.js` | `28017bf37d0ecb0c4be6048db759ff14df729a562464830b064d4cc239c5af17` | import path |
| `niivue/niivue.js` | `dist/index.js` | `d6c2be4feb1ad53b2ac76b4196da8d8fd2263b662b511c55ca0fd127eb6a6532` | no |

"Import path" is one line per file: `from 'three'` became `from '../../three.module.js'`. A bare
module name needs an import map, which is an inline script, and the page's
Content-Security-Policy allows none.

## What NiiVue's file contains

`niivue.js` is one bundle. Its licences are in `niivue/licences/`.

| Package | Version | Licence |
| --- | --- | --- |
| fflate | 0.8.x (`^0.8.2`) | MIT |
| gl-matrix | 3.4.x (`^3.4.3`) | MIT |
| nifti-reader-js | 0.8.x (`^0.8.0`) | MIT |
| array-equal | 1.0.x (`^1.0.2`) | MIT |
| @lukeed/uuid | 2.0.x (`^2.0.1`) | MIT |
| zarrita, @zarrita/storage | 0.5.x (`^0.5.0`), 0.1.x | MIT |
| @ungap/structured-clone | 1.x (`^1.2.0`) | ISC |
| numcodecs (wraps c-blosc, lz4, zstd as WebAssembly) | not stated in the bundle | MIT; c-blosc BSD-3-Clause, lz4 BSD-2-Clause, zstd BSD-3-Clause (offered under BSD or GPL-2.0; BSD chosen) |
| Roboto font (glyph image) | – | Apache-2.0 |

The bundle does not record the exact versions of these packages, so the table gives the ranges in
NiiVue's `package.json`. The WebAssembly codecs are for Zarr images; this viewer never starts them
and its policy does not allow WebAssembly.
