# Changelog

## Unreleased

- Recover a live root whose database names the official repository `https://pkg.lupp.us/pax/` in early boot, with no network, CA bundle, trust state or working ordinary client ([Transactions](docs/TRANSACTIONS.md) X1). Any other remote repository still blocks startup with `live-root-repository` (#166).
- Enroll PAX's live root against the official repository in an authenticated maintenance boot, and install signed packages from it over HTTPS ([Transactions](docs/TRANSACTIONS.md) X1). `init --repo https://pkg.lupp.us/pax/` takes only the image's trust anchor `/usr/share/paxage/pax.root.json` and makes no request; `install` uses the image's CA bundle and fetches and verifies every object before it creates a transaction. No mirror, TLS roots or clock override is accepted, and a refused enrollment leaves no state (#167).
- A live-root install now changes only what it was asked to: every other installed package keeps its version, manifest and reason, `install NAME=VERSION` moves only that package, and a request that needs another installed package to change refuses `live-root-held NAME` before any download. This replaces the known behaviour noted for 0.4.0. Synthetic roots are unchanged (#167).
- Test enrollment and installs against the public package site from a PAX guest (`tests/live/public.py`). The guest enrolls with the image's own trust anchor and CA bundle and no request, installs two packages, moves one by exact version while the other stays put, and on a second boot with no network device keeps everything as it was. The host first checks that the site can give a verdict and otherwise exits 75. The rows need a Linux host with KVM and outbound HTTPS to the site and are not part of the hosted gate (#170).

## 0.4.0 — 2026-12-19

- Experimental preview: the first release that installs on PAX's own root, in an authenticated maintenance boot, from a local repository. It adds the live-root boot phases, checks that admit a root's storage before any trust, cache or staging write, and stricter checks before rescue undoes a transaction. No change to the formats or the trust rules.
- Install, remove and check PAX's own root in its boot phases ([Transactions](docs/TRANSACTIONS.md) X1). `/` still refuses `live-root-unsupported` except in two phases that PAX's PID 1 records on its runtime volume for the root it holds: during early recovery the reserved recovery copy may run `rescue`, and an authenticated maintenance boot may run `init`, `install`, `remove`, `status`, `verify` and `rescue` on an ordered journalled root. There `--now` refuses `live-root-clock`, a network or persisted remote repository refuses `live-root-repository`, a client and recovery copy that are linked, differ or are not root-owned single files refuse `live-root-pair`, a protected path or package action refuses `live-root-policy PATH`, and unsafe state directories refuse `live-root-state PATH`. Every other verb, `upgrade` among them, stays refused on the live root. Enrolling a root publishes `var/lib/paxage` by one rename, only after its staging directory is complete, verified and synced (#142).
- Check the transaction, trust and cache storage before writing any of it ([Transactions](docs/TRANSACTIONS.md) X2). Before initializing state or writing trust or cache entries, the root verbs walk the existing parts of `transactions`, `generations`, `trust`, `.part` and `objects/sha256` and refuse `cross-filesystem PATH` for a part on another filesystem; before creating a transaction they repeat these checks and check each destination parent, each directory being changed and each hard link's source parent. A refusal before staging changes no package files or database generation, but a trust or cache update may already have completed when a destination on another filesystem is refused. The checks assume the mount layout does not change during the operation (#135).
- Check a pending transaction more strictly before rescue undoes it: its recorded operations must be canonical, in sequence and consistent with their inverses even when the intent's digest is valid; the current pointer and its database must belong to the same generation; and the installed manifests and the root's ownership mode must be valid before rescue reports nothing pending. Transaction and inverse temporary names are reserved before staging, and an incomplete hard-link preimage refuses before any name is replaced (#142).
- Test the failure paths in Linux and PAX guests. `tools/check-pending-io --vm` makes one open and, separately, one directory read of `transactions` fail for each verb and checks the exact refusal and an unchanged tree (#130); `tools/check-multivolume --vm` mounts a second ext3 disk or a tmpfs below a synthetic root and checks that `init` and `install` refuse it before staging (#135); `tests/live/` holds the live-root recovery and admission rows and the twelve PAX guest cases (#139, #142). These need a Linux host with KVM and are not part of the hosted gate, which runs their evidence checkers (`pending-io-oracle`, `multivolume-oracle` and `powercut-inputs`) and the `live` unit row.
- Known behaviour, not changed in this release: on a live root, `install NAME` from a local repository re-solves every explicitly installed package, newest version first, with no holds, so installing one package can also upgrade other installed packages. Holding the packages not asked for is #167, which is not part of 0.4.0.

## 0.3.1 — 2026-12-18

- Experimental preview, as 0.3.0, with one fix for publishers: a repository's signing and publishing verbs now read a targets file over 16 KiB. No change to the formats, the trust rules or what a client accepts.
- Read a metadata file over one role's byte ceiling as the next role. `repo inspect`, `repo attach` and `repo commit` work out a file's role by trying root, timestamp, snapshot and targets in turn; a file larger than the timestamp's 16,384 bytes was refused `metadata-byte-limit` there and never tried as snapshot or targets, so a targets file over 16 KiB could not be inspected, signed or committed. Each role's ceiling now applies only while that role is tried, and `metadata-byte-limit` is the answer only when no role takes the file; a timestamp over its own ceiling is still refused. Clients are unchanged: they read each role by name, under that role's ceiling (#160).
- The daily canary also installs a package from the public repository with the released 0.2.2 client, into a new disposable root on Ubuntu and on macOS, checks the installed bytes against the signed targets, removes it and checks that no package file remains. On macOS this is a logical install of a Linux package; nothing runs. Pull requests that touch the check replay recorded fixtures and do not contact the repository (#124).

## 0.3.0 — 2026-12-12

- Experimental preview, cut from trunk: the first release that reads set-ID packages under a declared `setid` feature and PAX's registered accounts and directories, and that keeps installing past a manifest it cannot read, where a 0.2 client refuses the whole update. It adds `verify --unowned`, `trust reset`, signed site data and the package website, keeps the base meta-package installed, never downgrades implicitly, and carries 0.2.2's fix. The formats gain the `setid` feature and the `site-data` target kind, and the client's rules for manifests it cannot read and for implicit downgrades change ([FORMAT F3](docs/FORMAT.md)).
- Write paxage's own release once in the source. `paxage version`, the version line the package site's receipt records and the HTTP User-Agent all read it, and a names row holds it equal to `src/wolf.pkg`'s version. The User-Agent names the release's major and minor numbers, as `paxage/0.2` does for 0.2.x.
- Build the static `paxage` (`tools/build --static`, the program PAX's images ship) at wolf's release tier, as the release archives are. The default tier's build packed several times slower, at 0.2.1 and at trunk alike; at the same tier trunk packs as fast as 0.2.1 (#83's diagnostic). The test executables and the native development build keep the default tier.
- Keep installing and upgrading when the repository carries a manifest this client cannot read ([FORMAT F3](docs/FORMAT.md)). A manifest that declares a newer `schema`, or a format feature this client lacks, is fetched and checked against its signature as before, then left out of the packages the solver can choose from, and install and upgrade print `ignored NAME VERSION: needs feature F` (or `needs schema N`). upgrade keeps a package whose newer version is such a manifest at its installed version and prints `held-back NAME: installed V, newer W needs feature F; upgrade paxage first`, exit 0. `install NAME` refuses `unsupported-feature NAME` (exit 1) when only such manifests carry the version it asks for. Before, one such manifest refused the whole update `PATH: unsupported-feature`. Any other malformed manifest still does. The publisher, `repo verify` and `repo index` are unchanged.
- Exclude implicit downgrades from install and upgrade ([Format](docs/FORMAT.md) F3). An older version of an installed name, architecture and slot enters the solver only for a direct version constraint that matches it and excludes the installed version. Dependencies and virtual-capability requests cannot readmit it. Incompatible plans refuse `unsatisfiable` (exit 3); explicit downgrades such as `foo=1-1` still work. Retained older versions no longer fill an up-to-date root's closure; the 64-package limit and its `snapshot-limit` refusal are unchanged.
- Refuse a publisher batch containing two slots for one name, version and architecture with `slot-collision NAME VERSION`, before creating or changing repository state or the draft output. Re-drafting identical bytes remains allowed.
- Add `trust reset --root DIR --pinned-root FILE [--now UTC]` ([CLI C17](docs/CLI.md)). The explicit operator operation validates the supplied pin, stages a fresh trust history, retains the old directory whole as the first unused `var/lib/paxage/trust.damaged.N`, and prints that path. It never repairs the old directory, overwrites an occupied backup name, changes the package database or installed files, or bypasses subsequent metadata verification. Missing trust refuses `trust-reset: no trust directory`; an invalid pin moves nothing. Root locks, pending-transaction, ownership and filesystem refusals still apply.
- Keep the base meta-package installed. `pax-base` is on a list compiled into paxage ([Transactions](docs/TRANSACTIONS.md) X9): `remove`, with `--purge` or `--dry-run` too, and any install or upgrade whose plan would replace it refuse `essential pax-base` (exit 1) before anything is printed or written, and `autoremove` never offers it, or what it requires, as an orphan. Upgrading `pax-base` to a newer version is unaffected.
- Add `verify --unowned` ([Transactions](docs/TRANSACTIONS.md) X12). After the drift check it walks the whole root and prints `unowned PATH` on stderr for every path that no record of the current generation names, that is not paxage's own state or cache, that is not a directory above one of those or above an allow-list pattern, and that the allow-list `usr/share/pax/unowned-allowed` does not allow; then it exits 1. The list counts only when an installed package records it and it has not drifted. Otherwise `verify` says `unowned-allowed-ignored absent`, `unrecorded` or `drifted` and allows nothing beyond what is recorded, and a malformed list refuses `unowned-allowed-invalid line N: WHY`. The walk never follows a link or enters another device, prints an unowned directory once without its contents, and escapes any byte that is not printable ASCII. `verify` without the option is unchanged.
- Pin wolf 0.2.44, lupin 0.1.63 and the std tree wolf 0.2.44 bundles. No source file and no declared capability changes.
- Render the package website from `repo index` ([Package site](docs/SITE.md)): a catalogue with one row per name, architecture and slot; a page per name, per identity and per exact version (labelled Current, Previous or "Older, still listed"), with dependencies and the providers that satisfy them by the resolver's own rule, what may depend on it, the file inventory in pages of at most 250 records and 256 KiB, and the disposable-root install text only for Current and Previous; get-started, trust and status pages; a local stylesheet and no script; and an unsigned `site-receipt.json` and `site-inventory.json`. The same input gives the same bytes. Before any file is written the index refuses `site-path`, `site-package-limit` (more than 64 name/architecture/slot identities), `duplicate-version`, `site-required-dependency-missing` or `site-output-limit` (1 GiB). Page paths change: `packages/NAME.html` is gone, and `--out` must not exist yet (`immutable-rewrite`). The fixture producer gains a site-pages mode over a public plan in `tests/site/`. Clients are unchanged and never read the pages.
- The networked fetch-live step (run only in a record's networked step, never in CI) now bootstraps from the published repository's pinned root and expects `update ok`, then checks the names a published repository lacks; it no longer expects an unpublished repository. `tools/check-fetch-https` runs the same sequence against a loopback repository.
- Fix `repo verify` over HTTPS reading the default TLS roots file for its target and site-data fetches: they now use its `--tls-roots`, as the update did (the target fetches' half was released in 0.2.2). Without this the daily canary's `repo verify` would refuse `fetch: tls roots unreadable` on a host without PAX's roots file.
- `repo verify` of an `https://` repository prints what it sent: `network dials=D gets=G absent=A retries=R`, counted by the transport. The canary adds its own requests to that line and prints `canary-requests sent=N not_found=N connections=N retries=N`, and on success the client's `verified targets N`.
- Pin the published root for the daily canary (`ci/canary-root.json`, the same 2,305 bytes as the trust anchor), so its live check now runs: the certificate, the timestamp's remaining time, `repo verify` of the whole repository against that root, and the absence rows. On a published repository the timestamp is present, so the absence rows now check only the next root and an absent object.
- Ship set-ID programs as packages, and only these: a manifest may declare `features: ["setid"]`, and then a regular file at `bin/passwd`, `bin/su` or `bin/sudo`, owned by user and group 0, may have mode 04755 or 02755 ([FORMAT F5.1](docs/FORMAT.md)). The list is compiled into paxage. Every other set-ID or sticky mode is still refused: `bad-file` without the feature, `set-id-mode` with it, and `feature-unused` for a declaration with no such file. `pack` packs such a file only under a template that declares the feature; `verify-payload`, `list-payload` and `stage` read it ([F6.4](docs/FORMAT.md)); staging writes it without its set-ID bits, as it treats owners. A root initialized as root applies the bit after the file's owner; a root initialized by an ordinary user records it and applies neither ([TRANSACTIONS X1, X5](docs/TRANSACTIONS.md)). A client older than this refuses such a package `unsupported-feature`. Packages without the feature are byte for byte as before.
- Register PAX's own accounts and directories: `root`, `lobo` and `burrowd`, whose passwd and group lines equal PAX's base texts and the lines PAX images append, and `var-log` and `var-run`. A plan that places a package's `etc/passwd`, `etc/group` or `etc/shadow` and also adds an account to that file now refuses `account-file-planned PATH` before staging; a package that ships those texts installs in a transaction of its own first. [Transactions](docs/TRANSACTIONS.md) X7 lists the entries.
- Publish the independently confirmed initial trust anchor for `https://pkg.lupp.us/pax/`: `metadata/1.root.json`, version 1, 2,305 bytes, SHA-256 `c770e228533144c436ae8e5ee8d62de0a74f56c5bf9e7aade0259701b7b2b0f3`, expiry `2027-11-24T00:00:00Z`, root threshold 2 of 3. [Trust anchor](docs/TRUST-ANCHOR.md) lists all three full root-role key IDs and the stop-on-mismatch check; [First package](docs/FIRST-PACKAGE.md) covers the public TLS CA bundle, authenticated inspection, staging and a disposable root. No change to runtime trust rules or live-root support.
- Make `repo index` read a repository the way the client does. It now requires `--state`, a trust directory bootstrapped from an independently pinned root, and `--cache`, and it never takes a repository's own newest root as its anchor. Before it writes a page it runs the client's update path (root rotation, signatures, reference bindings, rollback marks, the time floor and every role's expiry), authenticates every manifest, payload and buildinfo by hash and length, and applies the client's own manifest schema, identity and buildinfo-binding checks. Unknown target kinds stay signed but are reported as ignored and never fetched. Any failure refuses by name and writes no pages. A caller that omits the new options refuses `missing-state-directory` or `missing-cache-directory`; [the CLI](docs/CLI.md) shows the bootstrap step. The client's own verification rules are unchanged.
- Add site-data sidecars: an optional, signed, per-version target `<name>-<version>.site-data` (kind `site-data`) that carries a package version's description and publisher-recorded provenance for the package website, signed by the existing targets role ([Site data](docs/SITE-DATA.md)). `repo draft-targets --site-data FILE` checks each sidecar before anything is staged: schema 1, its bounds, plain text, HTTPS links, the manifest's identity and digest, and its source records. Without `--site-data` the drafted bytes are unchanged. Clients keep sidecars under the signature and ignore them; no package operation reads one. The fixture producer gains a site-data mode for signed public fixtures.
- Show site data in the `repo index` pages. Each package page lists, per version and architecture, the summary, description, upstream link, publisher-recorded publication time, source records and change notes, and the front page gains a Summary column with each package's newest-version summary. Every field is escaped text, only `https://` URLs become links, and a field without signed data reads "Not supplied", never anything inferred. This changes the bytes of every index page, also for repositories without sidecars; the front page's header row is now `Package`, `Versions`, `Summary`. `repo index` and `repo verify` now fetch and authenticate every listed sidecar like any target and check it against its own manifest (logical name, triplet, schema 1, identity, digest and source records) before anything depends on it; the first failure refuses by name, the index then writes no page, and `repo verify` counts each verified sidecar. Clients are unchanged and still refuse to fetch a sidecar (`target-kind`).

## 0.2.2 — 2026-12-08

- Experimental preview, as 0.2.1, with one fix; no change to the formats or the trust rules.
- Fix `repo verify` over HTTPS reading the default TLS roots file for its target fetches: they now use its `--tls-roots`, as its update did. Before, on a host without `/etc/ssl/certs/ca-roots.der` (macOS and most Linux systems), `repo verify --repo https://… --tls-roots FILE` refused `fetch: tls roots unreadable` after the update, and on a host with that file the target fetches trusted it instead of FILE. `install`, `upgrade` and the client verbs `bootstrap`, `update` and `fetch` were not affected. A new row runs `repo verify` against a loopback repository under a test CA that no system roots file holds.

## 0.2.1 — 2026-11-24

- Experimental preview. Fixes found by installing on a host that has systemd, SELinux and a web server; no change to the formats or the trust rules.
- Write the files meant to be served world-readable. `repo init`, `repo rotate`, `repo publish`, `repo commit` and `repo index` create metadata files and pages with an explicit mode of 0644 (a chmod, so the caller's umask cannot hide them), and a replaced timestamp is made readable before the rename so it is never briefly unreadable. Before, they were mode 0600 and a web server running as another user answered 403. `pxg-publish` makes the objects it places 0644 as well. Key files, trust state and the cache stay 0600.
- Make `publish/install` a no-op on a second run where systemd and SELinux exist: `systemctl daemon-reload` runs only when a unit file was written, the relabel is reported as present unless `restorecon -n` says a label would change, and `--enable-timers` is reported as present when both timers are already enabled and active.
- Say in the README, the CLI index and the changelog what the release has (the signing-ceremony verbs and the HTTPS transport) and what is still experimental; rows derive the claim from the program's own usage text, so the two cannot disagree.

## 0.2.0 — 2026-11-23

- Experimental preview. Adds the pieces to publish a signed repository, and the scripts for the machine that serves one; no repository is published yet, so the live check against a public repository stays a named skip.
- Add the `repo` verbs for an external signing ceremony: `repo key-id --public`, `repo inspect`, `repo draft-root`, `repo draft-targets`, `repo draft-snapshot`, `repo draft-timestamp` and `repo attach`. paxage writes the bytes to sign and attaches a detached Ed25519 signature after verifying it; it never loads or handles a private key. Root version 1 needs two of three root signatures.
- Add `repo commit`, which checks every file before writing any, writes roots, targets and snapshots create-only and replaces the timestamp last and atomically; committing the same bytes again is a no-op, and different bytes under an existing name refuse `immutable-rewrite`. Add `repo verify`, which reads a whole repository (a `file://` or `https://` URL) the way a client does, and `repo index`, which writes the repository's web pages.
- New refusals: `commit-dangling`, `publish-version`, `expired-timestamp`, `threshold-not-met`, `previous-threshold-not-met`, `unknown-signer`, `bad-signature`, `signature-length`, `duplicate-signature`, `root-required`, `key-not-ed25519`, `key-malformed`.
- Add `publish/`: an install script with a `--check` mode that changes nothing and says what it would do, a restricted publish command for one ssh key, and re-sign scripts with systemd timers for the timestamp (daily) and the snapshot (weekly). The key ceremony stays offline; the host holds only the snapshot and timestamp keys.
- Check that the Linux binary asks for no glibc newer than 2.34, in the gauntlet and in the release build line.
- Run a daily check of the published repository from a hosted runner; until a root is pinned it warns and skips, and after 2026-12-31 a missing root turns it red.

## 0.1.2 — 2026-11-22

- Experimental preview, as 0.1.1. No change to the program: the release workflow's smoke job can now read the draft it checks.
- Rename the compiled test registry's entries to plain names: the account `pm04-daemon` is now `test-daemon`, the directory `pm04-spool` is `test-spool` (path `var/spool/test-daemon`) and the cache `pm04-index` is `test-index`. These are test entries only; a package that names the old ones now refuses `unknown-action`.

## 0.1.1 — 2026-11-21

- Rename two refusal codes to plain names: `live-root-is-pm05` is now `live-root-unsupported`, and `privileged-staging-is-pm04-pm05` is now `privileged-staging-refused`. Only the error text on stderr changes; exit statuses are unchanged. A script that matches the old text must match the new one.
- Document `privileged-trust-refused`, which every command that takes a trust directory returns at euid 0.
- Keep internal work ids out of tracked source, tools and docs: the public-text check now rejects them, and the docs and comments name layers instead.
- Add an experimental HTTPS transport for `bootstrap`, `update` and `fetch`, beside `file://`. It is tested only against local loopback repositories; no public repository is published, and signing is still test-only. Refuse a system clock earlier than the build.
- Raise the bounds to 768 targets and 256 installed packages, and hand the solver only the install closure, at most 64 packages. Past 64, install and upgrade refuse `snapshot-limit` and change nothing. The solver's search no longer allocates per node.
- Keep unknown target kinds under the signature and ignore them; reap a digest's failed part files before a new attempt.

## 0.1.0 — 2026-11-20

- Experimental 0.1.0 preview: file:// transport only and test-only signing; no network fetch, production signing, live-root writes or PAX root transactions.
- Provide manifest/version checks, bounded dependency planning, canonical payload packing and authenticated local-file staging. Linux synthetic-root transaction tests do not qualify production deployment.
- Require the full cross-platform gate at the exact tag before staging checksummed macOS arm64 and Linux x86-64 archives as a draft.
- Pin wolf 0.2.40, lupin 0.1.62 and the std tree that wolf 0.2.40 bundles. The release build initializes its own build root before it loads the compiler pins, and the release checks catch stale rename exceptions in the public-text census. No behaviour of the tool changes.
- Add the borrowed-handle canonical archive writer, with explicit caller-admitted resource profiles. Package defaults and canonical bytes are unchanged.

## Development history

- Add a borrowed-handle canonical archive writer with exact phase/length checks,
  error/abort latching, and explicit caller-admitted resource profiles. Package
  defaults and canonical bytes stay unchanged. Add independent framing,
  descriptor-lifetime, pipe/backpressure and sink-failure rows.

- Specify immutable package targets, strict literals, recipes and version v1.
- Add standalone bounded manifest parser and exact-byte std SHA-256.
- Add complete bounded resolver and independent checker for immutable snapshots.
- Add read-only paxage / pxg CLI with refusals for the mutating verbs.
- Gate formatting, build, unit properties and CLI fixtures on Linux x86-64 and
  macOS arm64.
- Add canonical restricted pax packing, strict streaming payload inspection and
  unprivileged authenticated-blob staging with inventory/mode/link/digest checks.
- Add independent hostile vectors, roundtrip/determinism, mutation, capped RSS
  and container interop/confinement gates; record the bounded std SHA-2 pin and
  require under 8 MiB RSS growth under a 2 GiB Linux cap. No threshold is waived.
- Keep live-root installs, trust/signing, transactions and fetch unavailable.
- Add durable transactions over a synthetic Linux root (TRANSACTIONS
  X1–X10). The verbs are init, status, verify, install, remove, upgrade,
  autoremove and rescue. They take a persistent lock inode, refuse an
  unjournalled filesystem, and write only through the descriptor walk. Each
  transaction keeps immutable generations, a framed intent with backups and an
  undo shared with rescue. Account, directory and pending-cache actions come from
  a compiled registry. Configs follow a three-way rule; removal keeps residuals;
  orphans are collected together after a preview. Exits 7, 8 and 9 are new;
  `sync` stays refused.
- Pin wolf 0.2.38 and lupin 0.1.60 (the descriptor walk); std stays at 23baa1a.
- Add a test-only failpoint executable and the transaction rows. They cover a
  crash at every hook, a crash during rescue, injected EIO and ENOSPC, ancestor
  races, lock contention and owner death. The check is that the root reaches the
  old or the new generation, recovered twice identically.
- Add the power-cut witness (TRANSACTIONS X11). An NBD recorder logs the
  guest's block writes and flushes, and crash states are synthesized at and
  between every durable step, with torn sectors. On ext4 and ext3 in a KVM
  guest, each state must recover to the old or the new generation, twice
  identically and fsck-clean. The witness also covers real EIO and ENOSPC, two
  writers, the ext2 refusal and the transaction rows run in the guest.
- Undo removes the intent first, durably. A power cut during an undo's cleanup
  could leave the backups gone and the intent in place, and the next rescue then
  refused `rescue-missing-backup`.
- A real full disk or I/O error names its reason (`no-space`, `io`). Before
  this, a failed copy read as `live-changed`, `content` or
  `rescue-missing-backup`.
- `fetch-toolchain` retries a release download with a growing backoff, for up
  to 10 minutes. The container step warms its image, uncapped, before the capped
  run.
- Rename the package manager paxage (`pxg`), formerly larder (`lrd`), on 2026-11-09.
  The executables, the `paxage:` prefix, `ROOT/var/lib/paxage/`, `ROOT/var/cache/paxage/`,
  the reserved `/etc/paxage/`, `.paxage-new`, the intent header, the `.pxg` data files
  and the `PAXAGE_*` variables follow. No former name is accepted as an alias, and
  nothing migrates: nothing was ever installed under the former paths.
- Pin wolf 0.2.40 and lupin 0.1.62, with std at the tree wolf 0.2.40 bundles
  (be1d10fa). That std carries the public-PKI TLS client (P-384 and RSA-PSS
  verification, path building). A row builds a probe against those modules and
  was red at the old pins. No behaviour changes.
