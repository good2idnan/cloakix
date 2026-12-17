# Phase 4 dependency and container review

17 December 2026 · Local checks · Windows host, Linux amd64 API image

This review compares the 16 December reports for `f7676efa8375` and the
universal Python resolution with a fresh build and dependency resolution.
A Debian finding counts one advisory on one installed binary package.
Multiple packages from one source can share a single advisory.

| Scope | Before | After |
|---|---:|---:|
| Python advisory matches across all extras | 48 | 0 |
| Debian package matches | 197 | 45 |
| Distinct Debian advisory IDs | 98 | 24 |
| High or critical Debian matches | 49 | 0 |
| Python package matches in the API container | 0 | 0 |

## Python dependencies

The original 48 matches came from Python 3.10 resolution branches.
The first all-extras `uv audit` after remediation checked 123 packages
and found zero matches. Updating the development test client added
httpx2 and httpcore2 2.14.0 for Python 3.10. The repeat audit checked
**125 packages with zero matches**.
The audit includes the framework stack and development extras. No advisory
IDs were suppressed. The table describes fresh installs. Check existing
environments independently because reinstalling a project can leave old
transitive packages installed.

| Original component | Matches | Review and action |
|---|---:|---|
| filelock 4.1.0 | 44 | Torch and Hugging Face Hub pulled this into the older NER environment. The findings cover shared-directory permissions, lock integrity and timeouts. The scanner listed fixes in 4.2.1 (17), 4.2.12 (1) and 4.3.0 (26). Require at least 4.3 and verify a resolution of 4.6.1. |
| orjson 3.13.0 | 4 | Older LangSmith and LangGraph SDK clients introduced this serializer. The records cover object key handling, decoding and output serialization. No fixed version appeared in the original scan. Require LangSmith 0.17+ and LangGraph SDK 0.4.17+ and verify that orjson is absent. |

The [fixed filelock line](https://pypi.org/project/filelock/4.3.0/) and
the updated framework clients need Python 3.11+. Cloakix still lets
Python 3.10 users run core rules. Use a maintained interpreter for deployment.
[Python 3.10 has reached end of life](https://www.python.org/downloads/release/python-31020/).
On Python 3.10, selecting `ner`, `frameworks` or `pdf` skips their optional
dependencies. Set `ner=True` when a rules-only fallback would be unsafe.

The tested clients use meteorjson 3.13.0. This is a temporary migration
dependency. Recheck the clients before the [maintenance window](https://pypi.org/project/meteorjson/)
ends on 31 May 2027. See the [maintainer's migration guidance](https://blog.trailofbits.com/2026/12/10/unpatched-critical-vulnerabilities-in-orjson/).

PyTorch 2.16.0+cpu rejected the pinned Arabic checkpoint's legacy format
during a clean Docker build. The image and NER extra keep the weights-only
loader and require PyTorch below 2.16. Retest a reviewed, pinned replacement
checkpoint before removing the upper bound.

## API container

The previous 197 Debian matches represented 98 distinct advisory IDs.
The distroless Python 3.13 base we evaluated had 256 OS matches before
adding the application. The selected image prepares CPython 3.12 and
the model dependencies in a separate stage and runs the text API on the
[Debian 13 distroless C++ base](https://github.com/GoogleContainerTools/distroless).
The [Dockerfile](../Dockerfile) preserves the Debian package records and
copyright files for the three additional libraries it copies. The final
container has no shell, package manager, mount tools or optional SQLite
extension. Use a full Python installation for the separate encrypted vault.

Trivy 0.77.0 inspected image `8aa1626f12d6` (`cloakix:phase4-review`).
It identified 17 Debian packages and 57 Python package entries. The scanner
reported **28 medium, 12 low and 5 unknown** Debian matches. It classified
43 as affected and two as deferred. None had a fixed version listed.
These results apply to the final image and exclude the build stage.

Of the original 197 package and advisory pairs, 159 disappeared and 38
remained. Seven additional matches came from libgomp1 in the new base.
Those seven IDs already affected other GCC runtime packages. All 49 original
high matches were associated with packages omitted from the final image.
Removing packages reduces exposure in this image. It does not patch other
installations of those packages.

### Remaining review

- **glibc and GCC runtime libraries.** These supply the C and C++ runtimes
  used by Python and CPU inference. The findings include regular expression,
  name resolution, string handling and memory safety concerns. Application
  tests cannot rule out issues in native code. Apply upstream runtime updates,
  keep API request limits enabled and restrict outbound network access.
- **Compression.** The bzip2 advisory describes the recovery utility, which
  is absent from the runtime. The xz entries concern encoding. The text API
  has no file upload or compression endpoint. Keep the matches visible because
  the libraries are present through Python and available to dependencies.
- **OpenSSL.** The service uses local HTTP in these tests. The image retains
  the TLS library and certificate bundle. Keep its two deferred findings
  under review even when TLS is terminated by an upstream proxy.

Rebuild when Debian or the distroless project ships fixes. Update the pinned
base digest after checking provenance, rescan and compare the remaining
advisory IDs. Recheck before exposing new formats or network paths.

### Debian inventory

| Debian source | Previous matches | Latest matches | High or critical remaining | Disposition |
|---|---:|---:|---:|---|
| [acl](https://security-tracker.debian.org/tracker/source-package/acl) | 2 | 0 | 0 | Removed from API image |
| [apt](https://security-tracker.debian.org/tracker/source-package/apt) | 2 | 0 | 0 | Removed from API image |
| [attr](https://security-tracker.debian.org/tracker/source-package/attr) | 1 | 0 | 0 | Removed from API image |
| [bash](https://security-tracker.debian.org/tracker/source-package/bash) | 1 | 0 | 0 | Removed from API image |
| [bzip2](https://security-tracker.debian.org/tracker/source-package/bzip2) | 1 | 1 | 0 | Track libbz2-1.0 |
| [coreutils](https://security-tracker.debian.org/tracker/source-package/coreutils) | 4 | 0 | 0 | Removed from API image |
| [dash](https://security-tracker.debian.org/tracker/source-package/dash) | 2 | 0 | 0 | Removed from API image |
| [diffutils](https://security-tracker.debian.org/tracker/source-package/diffutils) | 1 | 0 | 0 | Removed from API image |
| [dpkg](https://security-tracker.debian.org/tracker/source-package/dpkg) | 1 | 0 | 0 | Removed from API image |
| [gcc-14](https://security-tracker.debian.org/tracker/source-package/gcc-14) | 21 | 28 | 0 | Track gcc-14-base, libgcc-s1, libgomp1, libstdc++6 |
| [glibc](https://security-tracker.debian.org/tracker/source-package/glibc) | 22 | 11 | 0 | Track libc6 |
| [libseccomp](https://security-tracker.debian.org/tracker/source-package/libseccomp) | 7 | 0 | 0 | Removed from API image |
| [ncurses](https://security-tracker.debian.org/tracker/source-package/ncurses) | 8 | 0 | 0 | Removed from API image |
| [openssl](https://security-tracker.debian.org/tracker/source-package/openssl) | 6 | 2 | 0 | Track libssl3t64 |
| [pam](https://security-tracker.debian.org/tracker/source-package/pam) | 8 | 0 | 0 | Removed from API image |
| [perl](https://security-tracker.debian.org/tracker/source-package/perl) | 12 | 0 | 0 | Removed from API image |
| [shadow](https://security-tracker.debian.org/tracker/source-package/shadow) | 6 | 0 | 0 | Removed from API image |
| [sqlite3](https://security-tracker.debian.org/tracker/source-package/sqlite3) | 17 | 0 | 0 | Removed from API image |
| [systemd](https://security-tracker.debian.org/tracker/source-package/systemd) | 12 | 0 | 0 | Removed from API image |
| [sysvinit](https://security-tracker.debian.org/tracker/source-package/sysvinit) | 1 | 0 | 0 | Removed from API image |
| [tar](https://security-tracker.debian.org/tracker/source-package/tar) | 5 | 0 | 0 | Removed from API image |
| [util-linux](https://security-tracker.debian.org/tracker/source-package/util-linux) | 54 | 0 | 0 | Removed from API image |
| [xz-utils](https://security-tracker.debian.org/tracker/source-package/xz-utils) | 3 | 3 | 0 | Track liblzma5 |

<details>
<summary>Advisory IDs grouped by source and disposition</summary>

- **acl** (no longer matched) · CVE-2026-54369, CVE-2026-54370
- **apt** (no longer matched) · CVE-2011-3374
- **attr** (no longer matched) · CVE-2026-54371
- **bash** (no longer matched) · TEMP-0841856-B18BAF
- **bzip2** (still matched) · CVE-2026-42250
- **coreutils** (no longer matched) · CVE-2017-18018, CVE-2025-5278, CVE-2026-56391, CVE-2026-56392
- **dash** (no longer matched) · CVE-2026-102473, CVE-2026-102474
- **diffutils** (no longer matched) · CVE-2026-53910
- **dpkg** (no longer matched) · CVE-2026-91094
- **gcc-14** (still matched) · CVE-2026-102010, CVE-2026-114690, CVE-2026-114691, CVE-2026-115455, CVE-2026-115456, CVE-2026-125709, CVE-2026-95619
- **glibc** (still matched) · CVE-2010-4756, CVE-2018-20796, CVE-2019-1010022, CVE-2019-1010023, CVE-2019-1010024, CVE-2019-1010025, CVE-2019-9192, CVE-2026-145112, CVE-2026-146837, CVE-2026-146838, CVE-2026-148716
- **libseccomp** (no longer matched) · TEMP-0000000-402D17, TEMP-0000000-414660, TEMP-0000000-43231F, TEMP-0000000-AE2C66, TEMP-0000000-ED49F3, TEMP-0000000-F88C7E, TEMP-0000000-FCA4C0
- **ncurses** (no longer matched) · CVE-2025-6141, CVE-2025-69720
- **openssl** (still matched) · CVE-2026-121481, CVE-2026-95690
- **pam** (no longer matched) · CVE-2026-137898, CVE-2026-54411
- **perl** (no longer matched) · CVE-2011-4116, CVE-2026-139841, CVE-2026-139842, CVE-2026-139843, CVE-2026-139845, CVE-2026-148636, CVE-2026-151128, CVE-2026-151129, CVE-2026-15534, CVE-2026-40558, CVE-2026-82560, CVE-2026-9538
- **shadow** (no longer matched) · CVE-2007-5686, CVE-2024-56433, TEMP-0628843-DBAD28
- **sqlite3** (no longer matched) · CVE-2021-45346, CVE-2025-70873, CVE-2026-119371, CVE-2026-119372, CVE-2026-119373, CVE-2026-119374, CVE-2026-119375, CVE-2026-119376, CVE-2026-119377, CVE-2026-119378, CVE-2026-119379, CVE-2026-119586, CVE-2026-119591, CVE-2026-145576, CVE-2026-145577, CVE-2026-50812, CVE-2026-50813
- **systemd** (no longer matched) · CVE-2013-4392, CVE-2023-31437, CVE-2023-31438, CVE-2023-31439, CVE-2026-15059, CVE-2026-16742
- **sysvinit** (no longer matched) · TEMP-0517018-A83CE6
- **tar** (no longer matched) · CVE-2005-2541, CVE-2026-18477, CVE-2026-18508, CVE-2026-5704, TEMP-0290435-0B57B5
- **util-linux** (no longer matched) · CVE-2022-0563, CVE-2026-3184, CVE-2026-76642, CVE-2026-78408, CVE-2026-78409, CVE-2026-78410
- **xz-utils** (still matched) · TEMP-0000000-071C74, TEMP-0000000-6EAC3E, TEMP-0000000-BA0480

- **filelock** (fixed in 4.2.1) · GHSA-2g95-wg33-c5x2, GHSA-567q-5qvw-pf92, GHSA-6627-m3xw-93mp, GHSA-69hj-f68j-2879, GHSA-8mx5-7m5m-r77g, GHSA-9c4x-gm8v-wgc4, GHSA-9j6q-wvj5-jgjg, GHSA-9vhv-jxww-xfm5, GHSA-crv4-6mhj-j5jh, GHSA-cwqr-hh33-gh44, GHSA-fj95-fr6c-h845, GHSA-fq56-3cx3-fjxp, GHSA-jqc4-5cvw-7w85, GHSA-m462-7rxw-wvpg, GHSA-rfpc-qcw5-3pc4, GHSA-v4x8-3wr5-3wq8, GHSA-wfhq-q4j2-c37m
- **filelock** (fixed in 4.2.12) · GHSA-386w-3w6q-9c53
- **filelock** (fixed in 4.3.0) · GHSA-22wc-j8c9-7gxg, GHSA-57mc-wxv7-332q, GHSA-5qxg-3g64-7g62, GHSA-6hxh-7x44-pwfg, GHSA-6w8w-m5rc-xhvp, GHSA-7mx6-8qvh-pvc4, GHSA-8f2v-28m2-26xx, GHSA-8gxc-gmm5-cjc4, GHSA-c7vg-7rqj-fjhq, GHSA-cx2x-xp53-fq3w, GHSA-f37p-fqrx-f498, GHSA-f65c-c2qh-wf3m, GHSA-fff3-xpx8-wvvv, GHSA-fmp2-7mgr-gp5h, GHSA-gqj6-5294-r46r, GHSA-h4mc-mqxc-5vrm, GHSA-hjx8-83j4-9x3q, GHSA-j77v-qg7h-37qr, GHSA-jcqr-c9r9-vgjh, GHSA-jw9g-h6rh-jp8v, GHSA-q5j8-xrw5-8mhf, GHSA-qg3h-xpfc-449f, GHSA-qhq2-c99f-cqjv, GHSA-v72p-9mx4-gh3c, GHSA-vggp-mrgc-7g8j, GHSA-x3f4-g3q6-f985
- **orjson** (removed dependency) · PYSEC-2026-4403, PYSEC-2026-4404, PYSEC-2026-4405, PYSEC-2026-4406

</details>

## Validation and reproduction

The full offline run on Windows with Python 3.12.11 had 680 passes and
one expected failure for the rare Arabic name يقين. Coverage was 95%.
The Python 3.10 rules and API run had 607 passes, 10 optional skips and
60 deselected model cases. A clean Python 3.11 gateway environment passed
108 tests with orjson absent. The [validation guide](phase-4-validation.md)
lists the setup and test commands.

The local image check loads the native Python extensions, checks the
copied Debian notices and starts the real API with model loading required.
It verifies readiness, rejection of unauthenticated requests and authenticated
Arabic, English and email masking. The container runs as UID 65532 on a
read-only filesystem with a temporary writable `/tmp`, all capabilities
dropped and only loopback networking.

To repeat the all-extras audit, run `uv audit` in a clean checkout. The local
review used uv 0.13.5 and a fresh lock in a temporary copy of the package
metadata. The [manual workflow](../.github/workflows/release-checks.yml)
shows the pinned Trivy scanner, the offline image scan and the high/critical
failure threshold. To reproduce counts, use the same image and database
snapshot, remove the severity filter and use
`--format json --list-all-pkgs` on the exported image. Results can change
as dependencies, base images and advisory data change.

The results describe resolved dependencies and the final runtime. The checks
do not establish exploitability, certify the builder or detect all
vulnerabilities. Keep the package inventory, hosted CI and staging release
checks open until independently verified.
