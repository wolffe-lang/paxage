# paxage

**Experimental.** PAX's package manager, also invoked as `pxg`. The current implementation
validates formats, orders versions, plans dependencies, packs canonical payloads,
and publishes signed file repositories. Signing happens outside paxage: the `repo draft-*` verbs write the
bytes to sign, a signer such as OpenSSL 3 makes the signature, and `repo attach` checks it and adds it; paxage never
loads or handles a production private key, and the keys `repo keygen` makes are marked `test-only`. `repo commit`,
`repo verify` and `repo index` publish and read a repository, and the scripts under `publish/` set up a machine
that serves one. paxage bootstraps, updates and fetches from local repositories, or over HTTPS, through a bounded
TUF profile. Install, upgrade and removal use crash-safe transactions on journalled Linux filesystems under test,
with a rescue entry. A package may ship set-ID programs only under a declared `setid` feature, and may name PAX's
registered accounts and directories; a manifest this client cannot read is left out and reported, and the rest of
the repository still installs. Selected read-only commands are tested on PAX under QEMU. Synthetic
PAX roots now have an explicit device-bound live ordered-ext3 qualification path;
its parser is tested, but guest transactions and the PAX power-cut witness remain
unverified. Plain ext2 stays refused. The live root `/` requires the PAX boot and recovery
contract in [Transactions X1](docs/TRANSACTIONS.md), and only an authenticated
maintenance session may change it. paxage enrolls it against a local
repository and installs from there, or against the exact official HTTPS origin
and installs and upgrades from there; an install or upgrade changes only the
packages it was asked to. Over HTTPS it may also move the signed `pax-kernel`
package to another version, and after PAX rolls back a failed kernel trial,
rescue puts the database back on the running kernel. If that reconciliation leaves
work pending or cannot confirm a complete generation, rescue exits 9 and the boot
stays at the rescue prompt. The package `pxg` can replace the client itself there: a new client
takes over after its self-test, is on trial until the next start, and is followed or replaced by
the old one ([Transactions X14](docs/TRANSACTIONS.md)). This is tested in PAX guests, with power cuts, from a
test repository; no machine has done it from the public one yet. A new client alone does
not enable any of this on an older image. The HTTPS transport is experimental. A public repository is available at
`https://pkg.lupp.us/pax/`; the released 0.2.1 Linux client has fetched, staged and
installed a package from it into a disposable journalled root. Start with the
[trust anchor](docs/TRUST-ANCHOR.md) and [first-package walkthrough](docs/FIRST-PACKAGE.md).
This is not a PAX guest network-installation claim. `sync` is refused:
`upgrade` is the refresh-and-upgrade operation. The std pin includes bounded SHA-2 and
strict Ed25519 verification. Fuzz, growth rows and large-input measurements run
only on Linux under a 2 GiB cap, never on the Mac.
The name has not been registered in any package registry.

## Install

Release preparation targets macOS arm64 (`aarch64-apple-darwin`) and Linux
x86-64 (`x86_64-unknown-linux-gnu`). A release workflow creates a **draft**;
these instructions apply only once `v0.6.2` has been published on the
[release page](https://github.com/wolffe-lang/paxage/releases).
Other platforms have no prebuilt archive in this release.

Download `paxage-0.6.2-TARGET.tar.gz` and its `.sha256` sidecar into an empty
directory, replacing `TARGET` with your platform above. Before unpacking, run:

```sh
# Linux:
sha256sum -c paxage-0.6.2-TARGET.tar.gz.sha256
# macOS:
shasum -a 256 -c paxage-0.6.2-TARGET.tar.gz.sha256
tar -xzf paxage-0.6.2-TARGET.tar.gz
cd paxage-0.6.2-TARGET
./paxage --version
```

The archive contains the executables, license, documentation, toolchain pins,
`THIRD-PARTY-NOTICES`, and `BUILD.json` provenance. Keep it outside system
directories and add its
absolute directory to your PATH if desired. Checksums detect altered bytes;
they do not replace a trusted download channel or constitute signed releases.
Homebrew and AUR recipes are prepared separately after published hashes are
known; preparation does not imply that either package is already available.

This release is experimental. Its HTTPS client can read the public repository,
and it includes the external-signing ceremony verbs. `verify --unowned` reports the
paths nothing in a root accounts for, and `trust reset` moves a damaged trust state
aside under the root lock. `versions` lists what a repository has of a package, and `install NAME=OLDER` goes back. On PAX it changes the live root
only in an authenticated maintenance boot: it installs from a local repository, or installs and upgrades
(`upgrade NAME...` or `upgrade all`) from the official HTTPS repository, changing only the packages asked
for. Over HTTPS it can move the signed `pax-kernel` package to another version, and `rescue` puts the
database back on the running kernel after PAX rolls back a failed kernel trial. `install pxg` and
`upgrade pxg` replace the client itself, with a trial at the next start; 0.6.0 is the lowest version a running PAX
goes back to. Each of these needs a PAX image that supports it: the client's recovery copy,
`/usr/lib/pax-recovery/pxg`, and a maintenance entry in the boot menu.
Run trust commands as a non-root user, including in a container: they refuse
at effective UID 0 with `privileged-trust-refused`.
[First package](docs/FIRST-PACKAGE.md) names the independent trust anchor, explicit
TLS CA bundle and disposable-root setup. The walkthrough makes no live-root writes and does
not establish PAX guest network installation. Do not use it
as a production system package manager. Both `paxage` and `pxg` are included.


## Disposable install fixture

A separate [dispatch-only producer](docs/FIXTURES.md) prepares a reproducible, public-only test repository with two static scent versions. Local checks never generate or load signing material. The isolated hosted producer uses only disposable test identities, exports no private work, and publishes no live repository. Guest tests must wait for a reviewed successful run and a later digest pin; the workflow's existence is not fixture evidence.

## Build and try

Requires the platform C linker, Python 3 (fixture harness), curl, git and tar.
Supported CI hosts: Linux x86-64 and macOS arm64. No other runtime dependencies
beyond the digest-pinned Wolf release/runtime and std tree.

```sh
mkdir -p target/tmp
export TMPDIR="$PWD/target/tmp"
tools/fetch-toolchain
tools/build
target/bin/paxage version
target/bin/pxg check-manifest tests/manifests/valid.manifest
target/bin/paxage compare 1~rc-1 1-1
target/bin/paxage resolve --snapshot tests/snapshots/basic --want app --json
# A synthetic root from a file:// repository (see TRANSACTIONS):
target/bin/pxg init --root ROOT --repo file:///REPO --pinned-root ROOT.json --arch x86_64 --slot default
target/bin/pxg install --root ROOT NAME
target/bin/pxg status --root ROOT
target/bin/pxg rescue --root ROOT
```

`tools/build` produces one native executable, a `pxg` symbolic link and the
test-only `paxage-failpoint`; no system installation is performed. Both names
have identical behavior and every diagnostic is prefixed `paxage:`. On shared
development hosts, build a committed copy behind the host lock and memory/disk
gates.

On Linux x86-64, `tools/build --static` builds stripped static executables under
`target/static/` using the same pinned Wolf/runtime/std. The program itself, `paxage` and
its `pxg` link, is built at wolf's release tier (`--release`), as the release archives are;
the test executables keep the default tier. It needs a C linker with
static libc inputs and `strip`. `python3 -I tools/check-pax-static --build` checks
ELF64 ET_EXEC, absence of PT_INTERP/PT_DYNAMIC, the short link and basic read-only
commands, and that a second release-tier build gives the same bytes. The static build also produces a read-only `qualify-probe` for the
regression suite. That probe and the failpoint executable are test-only, not
programs to install on a normal system.

The PAX regression distinguishes a stock installer-created ext2 root from a
host-created journalled ext3 root. Read-only CLI comparisons and the 63 raw ABI
rows do not enable root mutations or qualify crash durability. Plain ext2 stays
refused; live-root writes still require the separate maintenance/recovery path.

## Format and boundaries

- [FORMAT](docs/FORMAT.md): three immutable targets, strict Wolf-literal data,
  complete manifest/file records and the restricted POSIX pax reader/writer. Set-ID
  modes are refused, except `bin/passwd`, `bin/su` and `bin/sudo` in a package that
  declares the `setid` feature (F5.1).
- [RECIPE](docs/RECIPE.md): declared inputs/environment/argv, no install scripts.
- [VERSION](docs/VERSION.md): epoch:upstream-release, paxage's own order, not
  Arch/RPM/Debian compatibility. Digit runs never use a bounded integer.
- [SOLVER](docs/SOLVER.md): immutable bounded snapshots, complete backtracking,
  latest compatible choices, independent checker, holds/ABI/optional/replacement
  policy and budget refusal distinct from exhaustive unsatisfiability. install and
  upgrade hand it every eligible version, however many the repository lists. A root
  may hold up to 256 packages.
- [TRUST ANCHOR](docs/TRUST-ANCHOR.md): independently confirmed initial public
  root fingerprint, verification and mismatch handling.
- [FIRST PACKAGE](docs/FIRST-PACKAGE.md): live HTTPS, public TLS roots,
  authenticated target inspection, staging and disposable installation.
- [TRUST](docs/TRUST.md): canonical signed spans, four-role metadata, rotation,
  clock/version floors, atomic generations, verified cache and test-only keys.
- [TRANSACTIONS](docs/TRANSACTIONS.md): the lock inode, qualification (ext3/ext4
  with an active journal), the descriptor walk, generations, the intent, undo and
  rescue, actions, ownership and config rules, the old-or-new check, the
  power-cut witness (X11) and the unowned-path check (X12).
- [CLI](docs/CLI.md): verbs, request syntax and exit codes.
- [ARCHIVE-SINK](docs/ARCHIVE-SINK.md): a controller-owned borrowed-handle writer
  and explicit reader/writer resource profiles for reusable bounded framing.
  Package CLI limits, template/node budgets, path/type rules and canonical bytes
  remain unchanged; framing success does not sync or publish a backup.

A checked manifest is syntactically valid, **not authenticated**. `stage` accepts
an externally expected blob digest/length, validates the complete inventory, and
verifies staged bytes, modes and links. Staging is unprivileged and never promotes
a tree to a live root. Missing descriptor-relative calls leave a same-uid ancestor
swap race; use a private empty caller-owned staging directory. [CLI C4–C7](docs/CLI.md)
details the interface, safety refusals, failure state and large-file measurement policy.
`fetch --stage` authenticates payload, manifest and buildinfo through signed
metadata and binds the manifest again at staging consumption. The client takes a
literal `file://` URL or an `https://` base ([TRUST T21](docs/TRUST.md)) and a
caller-supplied pinned root; [Trust anchor](docs/TRUST-ANCHOR.md) publishes the
initial root identity for the live repository. Transactions (TRANSACTIONS X1–X11) write a root only through
handles held from its root directory, take the root's persistent lock and refuse an
unjournalled filesystem. Tests exercise recovery to the old or the new generation
after process and power cuts. Trusted local state must not be coherently
replaced by an actor able to write it; T20 documents this limit. Malformed state
refuses without repair, directing an explicit re-bootstrap into a new empty directory.
For trust inside an initialized package root, `trust reset --root ROOT --pinned-root ROOT.json`
([CLI C17](docs/CLI.md)) moves the old directory aside and names it, establishes a fresh
history only from the caller's independently authenticated pin, and leaves the package database
and installed files unchanged. Subsequent metadata still requires normal verification.
A root's state lives in `ROOT/var/lib/paxage/` and its cache in
`ROOT/var/cache/paxage/`; `.paxage-new` names config proposals. `/etc/paxage/`
remains reserved and unwritten.

## Tests and contributing

```sh
tools/gauntlet
```

The stopping gauntlet prints flat `START` / `END ... exit=N secs=S` steps,
retains subtest PASS/FAIL names, and runs fmt, build, unit
properties and CLI fixture e2e. `census` fails if the former name or its short
command reappears in a tracked file or path outside the records it lists (the dated
notes); `names` holds the executables, the `paxage:` prefix, the
state, cache and reserved config paths, the `.paxage-new` proposal, the intent
header, the temporaries and `PAXAGE_FAILPOINT`, with no old name as an alias. Units exhaustively enumerate 64 subsets for each
of 10,000 seeded small graphs, independently comparing the abstract oracle,
checker and solver; the seed is printed. Hand-derived version vectors have no
foreign implementation oracle. CLI fixtures exercise both executable names,
malformed-input rejection, exact-byte SHA-256, snapshots and all mutation
refusals. Manifest rows compare exact refusal text for each error and each
pair, count validation work as the file count doubles, and check that rescue
can validate 254 installed packages without retaining their inventories.
Payload rows add independent POSIX-byte valid/hostile vectors, exact
mode/digest/link roundtrips, insertion-order determinism, FIPS known answers,
100,000 seeded mutations with per-input timeouts on capped Linux, capped Linux digest-free reader
RSS, and 64 MiB/1 GiB full-reader RSS. Linux also runs digest-pinned GNU tar and
bsdtar container contrasts and read-only-parent confinement; these are black boxes,
not verdict oracles. Linux builds the static program PAX ships as well, twice, and compares
its answers with the native program's; a hosted runner may not skip that. Container tests require podman or Docker. BSD negative-time
binary numeric fields are expected F6.2 refusals, even with a valid pax override.
The unchanged full SHA-2 RSS bound is under 8 MiB growth. The largest committed solver fixture has 24
packages; its time is reported, not gated. The bound rows resolve 64, and a 64-package search stopped
by the shipped budget of 1,000,000 nodes keeps a flat peak (capped Linux). No SKIPs are hidden.

Trust tests include strict JSON/schema rows, RFC 8032 and all 151 vendored
Wycheproof cases, independent OpenSSL-signed attack trees, interrupted-write cuts,
zero-write corruption refusals, two-publication CLI roundtrips and a separate
100,000-mutation Linux harness. Its per-input state oracle uses independently
witnessed signatures, not the client's verdict alone. OpenSSL CLI runs only in
the pinned offline unprivileged Linux container. Set `PXG_RIG_PROFILE=linux-16core`
to opt into that container on a suitable host; the default `generic` profile
skips it. `PAXAGE_CONTAINER_CPUS` may override the default CPU set `0-3`.
`PXG_CONTAINER_PIN=inside` serves runtimes that do not apply `--cpuset-cpus`: the
container sets that CPU set as its own affinity and reads it back before the
producer starts. That is affinity, not a cgroup limit; there is no unpinned mode.
`PAXAGE_VECTOR_SET=index` produces the signed public fixtures for `repo index`,
`PAXAGE_VECTOR_SET=site-data` those for site-data sidecars ([docs/SITE-DATA.md](docs/SITE-DATA.md)), and
`PAXAGE_VECTOR_SET=site-pages` those for the package site ([docs/SITE.md](docs/SITE.md)).
The producer makes fresh keys on every run, so its output is not reproducible:
the fixtures under `tests/trust/index/` are pinned by digest in
`tests/trust/index-pin.json`, and only their public files are committed.
Mac runs use bounded rows and
the payload roundtrip-only path, retaining the canonical-payload identity artifact;
growth/fuzz/timing skips are explicit. Coherent local-storage replay has a labelled
limit witness, not a claimed protection gate.

Transaction rows (`tools/check-transactions`) build a signed fixture repository and
drive every root verb. Each named hook of install, upgrade, remove and rescue is
crashed in turn (a runtime trap), and `rescue` runs twice. The digests must be
identical and equal the untouched root's or the completed run's. Injected EIO and
ENOSPC, ancestor swaps for links, lock contention and lock-owner death, conflicts,
the three config cases, residuals, purge and an orphan cycle are covered too.
They run as the caller (owners logical) on every host. A second take runs as root
(owners applied): in a rootless Linux container, or under `sudo` on CI Linux.
The Mac skips the root take and the tmpfs refusal loudly.
Released clients from before the package index are tried against a repository that has one. Hosted runners fetch
them by SHA-256 (`tests/released-clients.json`). Elsewhere `PAXAGE_RELEASED_CLIENTS=DIR` names a directory for them,
and without it those rows are skipped by name.

`python3 -I tools/check-pending-io --vm target/static` tests a failed open
and a failed directory read separately on a fresh ext3 disk. Run `tools/build
--static` first on Linux x86-64. Set `PAXAGE_GUEST_DIR` to the pinned Ubuntu
image, kernel and initrd used by `tools/check-powercut`. The guest needs
`strace` (or pass `--strace FILE` with a guest-compatible executable). The
host tests check the evidence parser and guest inputs, not the faults.

`python3 -I tools/check-multivolume --vm target/static` uses the same Linux
guest. It mounts a second ext3 disk or tmpfs below a synthetic root and
checks that `init` or `install` refuses it before staging. An inotify watch
also catches a transaction directory created and removed within one command.
A same-device install must trigger that watch and install the expected file.

The power-cut witness (`tools/check-powercut`, TRANSACTIONS X11) runs on a Linux
take with KVM and the staged Ubuntu 24.04 guest. An NBD recorder logs every block
write and flush the guest issues. Crash states are built at and between every
durable step, with torn sectors, on ext4 and ext3. Each state must recover to the
old or the new generation, twice identically and fsck-clean. Real EIO and ENOSPC,
two writers, the ext2 refusal and the transaction rows in the guest are covered
too. Its host rows (the recorder's protocol and the crash-state synthesis) run
everywhere. CI and the Mac skip the guest loudly.

Unlabelled PRs run one cheap job. The `ci` or `full-matrix` label runs the
full platform-aware gate on Linux x86-64 and macOS arm64. Trunk pushes run it
only on cross-cutting paths, and leave its macOS leg when a green pull request
or dispatch run at the same commit already ran that leg on the same tree; the
byte comparison then uses that run's macOS payload. The nightly and default
dispatch run the same full gate. A full green run requires both matrix jobs, including CLI e2e,
and the cross-host canonical-payload byte comparison; a unit-only run is
insufficient.

The daily [canary](.github/workflows/canary.yml) also uses the digest-pinned
release of `pxg` to install `molt=0.1.0-1` from the public repository into a
new disposable root on Ubuntu and macOS. It checks the installed bytes against
the signed targets, removes the package, and checks that no package files remain.
Ubuntu runs the installed `molt --version`. macOS checks the same x86-64 Linux
package without running its ELF; this is a logical install, not a native macOS
package test. Pull requests that touch the install check use recorded fixtures
and do not contact the package repository. To run those cases locally, set
`TMPDIR` to an existing private scratch directory and run
`python3 -I tools/check-install-canary --self-test`. Pass `--archive PATH` to
use an already downloaded release archive without network access.

PR descriptions carry a `Footprint:` line: `notes` for prose only, `module` for
one program/module without shared tools or specs, `cross-cutting` for format,
pins, CI or shared tooling. The format/CLI/payload pass is cross-cutting.
Use the five lane-note sections, terse chunk commits, no attribution trailers.
A deliberate off-line break belongs on its own lane-prefixed `*-plant-*` branch,
pushed without a PR. Record its named failing row locally; never merge a plant.
No foreign package-manager, comparator, resolver, archiver,
compressor or signature implementation source may be consulted, whatever its
licence. The org's own wolf/std/paxage sources are permitted; golden vectors derive
from specifications alone.

## Licence

GPL-3.0-or-later; the supplemental training-data terms are in
[LICENSE-TRAINING-DATA](LICENSE-TRAINING-DATA). Both licence files are copied
byte-for-byte from lope trunk; their hashes and source revision are recorded in
the lane evidence.
