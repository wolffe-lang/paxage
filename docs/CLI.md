# CLI v0.1

## C1 — Names and working verbs

One binary, `paxage`; `pxg` is a symbolic link with identical behavior.
Diagnostics start `paxage:` regardless of invocation name. Usage names both.

- `version`: `paxage 0.6.1 (pxg; format v1, file trust, pack and stage, linux transactions)`.
- `self-test`: C18 below; checks the client against answers built into it and lists the formats it reads.
- `check-manifest FILE`: strict F2/F3 validation, exact-byte std SHA-256 and
  byte length. For a split manifest it checks the hash-named inventory siblings
  beside the manifest too. This does not authenticate a signer or a payload.
- `compare V1 V2`: V2 versions, normalized result -1, 0 or 1.
- `resolve --snapshot DIR --want SPEC [--want SPEC ...] [--json]` reads
  `DIR/snapshot.pxg`, emits a complete independently checked plan, or refuses.
  A spec is `NAME[@ARCH/SLOT][OPVERSION]`, OP one of `= != < <= > >=`;
  absent constraint means any. Defaults come from the snapshot. JSON has
  `status`, `selected`, `removals`, `nodes`, `explanation`. Removals identify
  old and replacing packages; text is deterministic. No root/cache/trust writes.
- `pack`, `verify-payload`, `stage`, `list-payload`: C4–C7 below.
- `repo`, `bootstrap`, `update`, `fetch`: C8–C11 below; test-only keys made in paxage, external signing through the draft and attach verbs, and `file://` and `https://` transport.
- `init`, `status`, `verify`, `install`, `remove`, `upgrade`, `autoremove`, `rescue`: C12–C16,
  transactions over a synthetic root (docs/TRANSACTIONS.md).
- `versions`: C19 below, what the repository lists of one package.
- `trust reset`: C17 below, explicit replacement of a root's trust history from a caller-supplied pin.
- `--help` / `help`: usage, exit 0; `--version` aliases version.

## C2 — Refusals and exits

`sync` refuses by name, exit 6: `upgrade` is the one refresh-and-upgrade operation.
On a synthetic root `upgrade` is the whole snapshot and refuses names, `all`
included (exit 2). `--root /` refuses
`live-root-unsupported` outside the PAX boot phases in TRANSACTIONS X1.
There, the authenticated maintenance prompt supplies `--root /`; `init` can
select the exact official HTTPS repository with the image pin, and `install`
and `upgrade` use the stored origin. There `upgrade` takes package names, or
exactly `all`, as TRANSACTIONS X1 describes. Neither `--now` nor `--tls-roots` is a live option. `<file>.paxage-new` is a three-way config
proposal (TRANSACTIONS X9).

Exit 0 success; 1 malformed data, I/O or safety refusal, and `status` while something keeps
packages from being changed (C14); 2 usage; 3 proven
unsatisfiable snapshot; 4 budget exceeded (search incomplete); 5 independent
checker disagreement; 6 refused verb (`sync`); 7 another program holds one of the root's
locks (TRANSACTIONS X4, X13), and never anything else; 8 a transaction is pending and only `rescue` may act; 9 a rescue refusal (a
state rescue does not understand, or a new client on trial that could not be stopped); 10 the work is done, and the kernel it replaced could
not be kept for `rescue` (`kernel-not-kept`, TRANSACTIONS X6); 11 the package `pxg` is installed, and its
client was not put in place (TRANSACTIONS X14). Errors go to stderr and successful data to
stdout. No hidden transport, eval or promotion verb.

A client that is older than the present one, or that failed its trial before, is not taken by itself. The package is
installed, the present client stays, and the exit is 0. A line on stdout says so and how to ask for that version by name:
`install pxg=VERSION`.

## C3 — Boundaries and fixtures

Both names share the same code. Fixtures check exact diagnostics/exits and
JSON/text, parser limits, versions, holds, ABI, conflicts and budgets. The largest
solver fixture has 24 packages; its time is reported, not gated. Payload vectors
are generated independently from POSIX.1-2017 and F6, not an archiver's verdict.
Temporary files are lane-local or checkout-local, never system temporary paths.

The std pin includes bounded incremental SHA-2. Large-file RSS qualification is
Linux-only under a 2 GiB address-space cap; the 1 GiB peak must grow by less than
8 MiB over the 64 MiB peak. Never run that measurement on the Mac.

## C4 — pack

`pack SOURCE TEMPLATE OUTDIR --epoch N`

SOURCE is a directory. TEMPLATE is a complete valid F3 manifest supplying its
identity/dependency/provenance fields; its files/installed estimates are replaced.
OUTDIR must exist. N is an explicit nonnegative epoch in seconds, never the clock.
Output is `OUTDIR/name-version.payload.tar` and `OUTDIR/name-version.manifest`;
existing output names refuse (`pack-output` / `pack-manifest-output`), never replace.

Paths sort by UTF-8 bytes; regular-file contents stream through std SHA-256.
Owners/groups normalize to numeric zero; symlinks are recorded with mode 0777.
Other modes and all link targets are preserved.
The first encountered name for an inode supplies within-package hard links.
Headers use ustar name/prefix when representable; needed `path`, `linkpath`,
`size`, `mtime` extensions only, fixed epoch, zero padding, exactly two end blocks.
Source devices/FIFOs/sockets, reserved/unsafe paths, escaping links and permission
bits above 0777 refuse before output creation; the one exception is a set-ID file
FORMAT F5.1 allows, packed only when TEMPLATE declares `features: ["setid"]`.
TEMPLATE's files are placeholders, so it may declare the feature without a set-ID
record of its own; the packed manifest must carry one, or pack refuses `feature-unused`.
If the manifest's node budget is too small for the source tree, `node-limit` names the
package, how many entries it has (including directories and links), and how many fit that
budget. Split the package into smaller packages. Failures after output creation leave partial
files; a successful exit is required before using either output.

## C5 — verify-payload

`verify-payload FILE --length N [--manifest FILE]`

Strict F6 reader, no writes. N is required and must equal the actual regular-file
length. Checks framing, checksums, octal/decimal arithmetic, local extension
syntax/use, all F5 path/link relationships, entry/extension/installed-byte bounds,
zero padding, exact termination, and per-file digests. With --manifest, requires
complete F3 inventory agreement. Success: `payload ok entries=N bytes=N`.
This verb alone does not authenticate the whole blob or a signer.

## C6 — stage

`stage PAYLOAD --length N --sha256 HEX --manifest FILE --into DIR`

HEX is the externally expected lowercase whole-blob SHA-256 (not a signer/trust
check). Check the entire blob and byte length before parsing its headers or the
manifest and before any entry is written. A held payload fd is reused throughout.
Then validate the complete archive/inventory before extracting. Optional paired
`--manifest-sha256 HEX --manifest-length N` authenticate the exact manifest
bytes read at consumption, before parsing; `fetch --stage` always supplies them.

DIR must be empty, caller-owned, a real directory, not `/`, and not group/world
writable. Refuse detectable mount roots (different parent device or identical
parent inode); same-device bind mounts cannot be detected with this surface.
Euid 0 always refuses `privileged-staging-refused`. This is not an installer.
Numeric archive ownership is logical metadata; on disk, staged entries belong to
the unprivileged caller. Privileged ownership application belongs to the root transactions, not to staging.
Set-ID bits are logical in the same way (FORMAT F6.4): a staged file is written and verified without them.

The cwd pins the staging root after fd/path identity rechecks. Ancestors are
checked as directories, files created exclusively/no-follow, hard links made
after files, symlinks last. Never follow an archive-created symlink. Verify
installed contents, lengths, types, file and directory modes, and link targets before
success. Symlink modes are checked against the manifest in the archive, not against the
mode the host gives a created link. Older archives with other valid symlink modes remain
valid. Restrictive modes are applied after byte verification. No root promotion occurs.
Missing descriptor-relative operations still permit a third party with access
to swap an ancestor between check and use. This is not race-proof extraction
against another same-uid writer. Empty private staging and euid-0 refusal bound
that exposure, not eliminate it. Any failure leaves a partial staging tree; no
recursive cleanup is attempted and nothing outside it is removed.

## C7 — list-payload

`list-payload FILE --length N [--manifest FILE] [--json]`

Same strict reader as C5. Text rows are tab-separated type, decimal mode, length,
path, target. JSON is a path-ordered array of F5 records with keys `path`, `type`,
`mode`, `owner`, `group`, `length`, `sha256`, `target`. No writes. JSON inventory
is not signer authentication, and stage still independently verifies installation.

## C8 — Test-only repository publication

- `repo keygen --keys DIR [--now UTC]` creates six marked `test-only` key files,
  mode 0600, in a private caller-owned directory. Existing key files refuse.
- `repo init --repo file:///PATH --keys DIR [--now UTC]` writes version 1 root
  metadata with a 2-of-3 root and separate targets, snapshot and timestamp keys.
- `repo rotate --repo file:///PATH --old-keys DIR --keys NEWDIR --version N
  [--now UTC]` writes exactly the next root, signed under both old and new roots.
- `repo publish --repo file:///PATH --keys DIR --version N [--root-version R]
  [--manifest FILE --buildinfo FILE ...] [--now UTC]` publishes a complete
  targets set. Manifest/buildinfo options pair in their respective input order;
  the payload is the manifest's sibling with `.payload.tar` replacing `.manifest`.
  Empty targets are supported. R defaults to 1; use the current root after rotation.

Optional validity windows are positive seconds: `--root-validity` (31536000),
`--targets-validity` (7776000), `--snapshot-validity` (1209600), and
`--timestamp-validity` (172800). They are explicit per-call overrides. The defaults
remain operational proposals, not cryptographic constants.

Every immutable metadata file is create-only. Existing target objects may be
referenced again only after whole-file verification; they are never rewritten.
`metadata/timestamp.json` alone is atomically replaced, after referenced objects
and metadata are present and synced. A failed publish can leave unreferenced
immutable files, but must not publish a timestamp that refers to incomplete data.
Success ends `repo VERB ok`. The commands above that load a private key accept only keys marked `test-only`; production keys are never loaded by paxage (see the draft and attach verbs below).

For production metadata paxage writes bytes and attaches signatures; it signs nothing:

- `repo draft-root --version N --expires UTC --root-key PUB... --root-threshold K --targets-key PUB
  --snapshot-key PUB --timestamp-key PUB [--previous ROOT] --out FILE` writes the canonical signed
  bytes of a root from public keys (PEM or DER; one `--root-key` per root key, at most 16 keys in
  all). It prints the version, expiry, each role's threshold and key ids, with `--previous` the
  keys `added` and `removed` against the previous root (and a version that is not exactly one more
  refuses `root-version`), then the SHA-256 and length of the bytes. A key shared between roles
  refuses `role-keys`, a threshold of 0 or above the keys `threshold`.
- `repo attach --signed FILE --signature PUB=SIGFILE... [--root ROOT] [--previous ROOT] --out FILE`
  verifies each detached 64-byte signature over exactly the signed bytes and writes the envelope.
  Metadata other than a root needs `--root` (`root-required`). Refusals are `unknown-signer`,
  `bad-signature`, `signature-length`, `duplicate-signature`, `threshold-not-met` and, for a
  rotation with `--previous`, `previous-threshold-not-met`. Nothing is written on a refusal.
- `repo draft-targets --repo file:///STAGE --version N --expires UTC --manifest FILE... --buildinfo
  FILE... [--site-data FILE...] --out FILE` copies each manifest, payload and buildinfo create-only into STAGE and
  writes the canonical signed targets bytes, one `target NAME VERSION KIND LENGTH SHA256` line per file. A
  manifest without its buildinfo refuses `target-incomplete`. Two manifests in the batch sharing name,
  version and architecture but differing in slot refuse `slot-collision NAME VERSION` (exit 1), before
  creating the repository, its lock, any object or the output. An existing repository and output stay
  unchanged. This also applies to the test-only `repo publish` path. A single nondefault slot and different
  names or versions are allowed; re-drafting identical bytes to a new output reuses existing objects
  without rewriting them. Logical target names do not change. Each `--site-data` file is a sidecar
  ([Site data](SITE-DATA.md)) checked against the batch's manifests before anything is staged, then staged and
  listed as `<name>-<version>.site-data` with kind `site-data`; a refusal names the failing check, for example
  `site-data-binding`. Without `--site-data` the bytes are exactly those drafted before.

The publisher's side works on a docroot (`--repo file:///DOCROOT`) the same way: bytes out, signatures
attached, then placed.

- `repo draft-index --repo file:///STAGE --previous TARGETS --version N --expires UTC --manifest FILE...
  --buildinfo FILE... [--site-data FILE...] --out FILE` writes the next list from the last signed one, with a
  package index ([Trust](TRUST.md) T22 to T24). The batch is staged as by `draft-targets`; only the pages on its
  way are read, and new ones are written to `STAGE/index`. The plain list stays as it is, except that
  `--plain NAME`, which may be repeated, puts the batch's versions of NAME into it too. When TARGETS has no
  index yet, everything it lists goes into the first one. TARGETS must carry a sound signature under the newest
  root in STAGE. It prints `added NAME VERSION` for each version, then `index added N marked M changed 0
  dropped 0 versions V new-pages P`. The comparison of T24 is made before FILE is written.
- `repo draft-mark --repo file:///STAGE --previous TARGETS --version N --expires UTC --package NAME=VERSION
  [--arch ARCH] [--slot SLOT] (--withdrawn REASON | --removed REASON | --lift withdrawn | --lift removed)
  --out FILE` writes the next list from the last signed one with that one mark changed, and prints
  `marked NAME VERSION` with it. A version listed for several architectures or slots needs `--arch` and `--slot`,
  or it refuses `mark-ambiguous`. A mark that is as asked already refuses `mark-unchanged`, a version that is not
  listed `not-listed`, a list without an index `mark-no-index`.
- `repo draft-snapshot --repo file:///DOCROOT --version N --targets-version M --expires UTC --out FILE` and
  `repo draft-timestamp ... --version N --snapshot-version S ...` write the canonical signed bytes of a
  snapshot or a timestamp that names the current file below it, after checking that file against the newest
  root in the docroot (a file that does not verify refuses by the verifier's name). The weekly snapshot and
  the daily timestamp are these two with the next version number.
- `repo commit --repo file:///DOCROOT --add FILE...` checks every envelope before it writes any: roots must
  follow each other by one and verify under the previous root, every other file must verify under the newest
  root, a targets file's objects must already be in `targets/` with the signed length and digest, and a
  snapshot or timestamp must name a file that is in the docroot or in the same commit (`commit-dangling`
  otherwise). It then writes roots, targets and snapshots create-only (a file already there with the same bytes is left as it is, so a commit that was interrupted can be run again; other bytes refuse `immutable-rewrite`) and replaces
  `metadata/timestamp.json` last, atomically; a timestamp that is not newer than the current one refuses
  `publish-version`, an expired one `expired-timestamp`. With `--changed-from N` the files that list N, in the docroot
  and signed, names the same way are not measured again, and `measured M of T files in the plain list` says how many
  were. Every file of a version that is new to the index is measured in either form, so the first
  list with an index measures all. A refusal writes nothing, and an interruption between two writes leaves the old timestamp serving a repository that
  still verifies.
- `repo verify --repo URL --root PINNED --state DIR --cache DIR` reads the whole repository with the
  client's own code: it bootstraps a fresh state from the pinned root, updates, and fetches every target the
  signed list names into the cache, so a short or altered object refuses `target-hash` or `target-length`.
  Each site-data sidecar is fetched through the same cache check and verified as the index verifies it
  ([Site data](SITE-DATA.md)), then counted in `verified targets N`.
  When the list has a package index, every page of it and every file of every version in it is read too, and each
  entry is held against its manifest ([Trust](TRUST.md) T27). `verified index versions V pages P` says how much that was.
  With `--changed-from N` it reads only what the list with version N did not name, and compares the two lists as
  `repo commit` does. List N must be in the docroot and signed, so this form works only on a `file://` repository.
  It does not look at older files: the whole check does, and has to be run now and then.
  `file://` and `https://` repositories both work; the state and cache directories are scratch ones.
  `--tls-roots FILE` applies to the update, every target fetch and the site-data fetch alike. For an
  `https://` repository it also prints `network dials=D gets=G absent=A retries=R`: the connections it
  dialled, the GET requests it made (retries included), the 404 or 410 answers and the retries it took,
  counted by the transport over the whole check, on success and on a refusal. A `file://` repository sends
  nothing and prints no such line.

`repo index --repo file:///DOCROOT --state STATE --cache CACHE --out DIR [--previous DIR] [--changed-from N] [--base /PATH/] [--now UTC]`
renders the package website for the verified generation into DIR, which must not exist yet ([Package site](SITE.md)):
a catalogue, a page per name, identity and exact version with its dependencies, site-data fields ([Site
data](SITE-DATA.md); "Not supplied" where there is none), file inventory and download links under BASE (default
`/pax/`), plus get-started, trust and status pages, a receipt and an inventory. Before the first index, bootstrap
STATE from an independently authenticated public root, using the client's
`bootstrap` verb:

```sh
pxg bootstrap --repo file:///DOCROOT --root /ABSOLUTE/PINNED.root.json --state /ABSOLUTE/STATE
pxg repo index --repo file:///DOCROOT --state /ABSOLUTE/STATE --cache /ABSOLUTE/CACHE --out /ABSOLUTE/NEW-PAGES
```

With `--previous DIR`, a site made earlier, files that have not changed are not written again. With
`--changed-from N`, payloads and build records that list N named are not read again; use it only where the whole
repository is checked every day. Both are in [Package site](SITE.md).

Reuse STATE on later runs: deleting it would discard the client's rollback marks and time floor. The index never
selects a repository root as its anchor. It holds the state lock, calls the client's update path (sequential root
rotation, all role signatures, reference bindings, rollback checks and every role's expiry), then holds the cache
lock and authenticates every known manifest, payload and buildinfo, and every site-data sidecar, through the
client's whole-object cache verifier. It rechecks manifest bytes and uses the shared client predicates for manifest
schema, target identity and the manifest-to-buildinfo digest binding, then checks each sidecar against its own
manifest ([Site data](SITE-DATA.md)). Its stated order is chain, all object hashes/lengths, then manifest
parse/identity/binding, then sidecars, then the site's own checks (identities as path segments, comparator-equal
versions, every required dependency, and room on the disk), then writing. When the list has a package index, the
index and every version in it are checked first, as `repo verify` does ([Trust](TRUST.md) T27); they are read where
they are and not copied into CACHE. A refusal names the failing check and creates no pages; fully verified trust
steps and cache objects may remain, as with the client. STATE and CACHE must be private caller-owned directories.

Other unknown target kinds stay authenticated but are ignored and never fetched or rendered; successful output names each
one as `ignored target LOGICAL_NAME kind=KIND`. Buildinfo is authenticated and bound, not schema-validated by this
path, matching the existing client consumers. Payloads are streamed for hash/length checks, not extracted or checked
against the declared file inventory: this is not `fetch --stage`, an installation or a reproducible-build claim.
The source repository is local `file://` only. Pages are plain HTML with no scripts; an existing DIR refuses
`immutable-rewrite`, and a write failure after the checks can leave partial output, so publish only after success.
The package client never trusts the generated pages.

In the ceremony the public keys are those of the labelled media (ROOT-A, ROOT-B, ROOT-C for the
three root keys, TARGETS-1 for the targets key) and the online keys of the publish user
`pxgpub`; the signing command is `openssl pkeyutl -sign -rawin -inkey KEY -in FILE -out SIG`.
Outputs are create-only: an existing output refuses `immutable-rewrite`.

`repo key-id --public FILE` reads an Ed25519 public key in OpenSSL's PEM or DER form and prints
`key-id HEX` and `public HEX` (the 32 key bytes), then `repo key-id ok`. It reads no clock and no
private material. A key of another type refuses `key-not-ed25519`; a file that is not one whole
public key, including trailing bytes and an empty file, refuses `key-malformed`.

`repo inspect --file FILE [--root ROOT] [--now UTC]` summarizes a metadata file, or the bare
`signed` bytes about to be signed, without writing anything. It prints the role, version, expiry
with the days left (negative once expired), the SHA-256 and length of the file, for a root each
role's threshold and key ids, for targets one `entry NAME VERSION KIND LENGTH SHA256` line per
target, the signature count, and with `--root` (a root is checked against itself without one) a
verdict per signature: `valid`, `invalid` or `unknown-key`, then `threshold K valid V met` or
`not-met`. It reports and does not judge: a missing signature, an invalid one or an expired file
still exits 0. A file that is not canonical metadata refuses by name, for example
`non-canonical-signed`, and an unreadable one `not-found`. The role comes from the file: root,
timestamp, snapshot and targets are tried in turn, each under its own byte ceiling, so a targets
file larger than the timestamp's 16,384 bytes is read as targets; a file over the ceiling of
every role it could be refuses `metadata-byte-limit`.

Trust directories belong to an unprivileged caller. At euid 0 every command that
takes one refuses `privileged-trust-refused`: the key directories of `repo
keygen`, `repo init`, `repo rotate` and `repo publish`, the repository directories
the `repo` verbs write, and the `--state` and `--cache` directories of `bootstrap`,
`update`, `fetch`, `repo verify` and `repo index`.
A missing directory that the command would create may already exist when the
refusal is reported. A directory that is not owned by the caller, or is group or
world writable, refuses `directory-owner`, and `/` refuses `directory-root`.

## C9 — Bootstrap and update

`bootstrap --repo URL --root PINNED_FILE --state DIR [--now UTC]`

PINNED_FILE is the caller's independently authenticated root, not a mirror lookup.
Use a new private state directory. Bootstrap verifies its structure and
self-threshold but does not claim that a self-signature supplies provenance.
Existing accepted state is never silently replaced. Success: `bootstrap ok`.

`update --repo URL --state DIR [--tls-roots FILE] [--now UTC]`

URL is a literal `file:///PATH` or an `https://` base (TRUST T21); `--tls-roots`
names the TLS roots file (default `/etc/ssl/certs/ca-roots.der`). The state is
bound to the repository's canonical name: a local directory's real path, or the
canonical URL. Update rotates roots
one version at a time, then verifies timestamp, snapshot and targets, preserving
each verified step durably. Failures name the step and refusal; incomplete chains
cannot authorize fetching. Successful repeated updates may reuse unchanged
metadata but still enforce expiry and the stored clock floor. Success: `update ok`.

Without `--now`, the command prints `clock=system`; it never reads repository time.
UTC has the exact form `YYYY-MM-DDTHH:MM:SSZ`. Tests always pass it explicitly.
A file URL takes no authority, percent decoding, query or fragment; network
URLs, their refusals and their retries follow TRUST T21.

## C10 — Fetch and verified staging

`fetch --repo URL --state DIR --cache DIR --target LOGICAL_NAME
[--stage EMPTY_DIR] [--tls-roots FILE] [--now UTC]`

Recheck the complete current chain before exposing a target. Unverified downloads
stay in `.part`; whole-object SHA-256 and exact length are checked before promotion
to `objects/sha256/HEX`. Existing objects are reverified, not trusted by pathname.
The output includes `object=PATH sha256=HEX length=N` and ends `fetch ok`.

`--stage` requires a payload target. Fetch and authenticate its manifest and
buildinfo too, check package identity and provenance binding, then call C6 with
the authenticated digest and length. Accepted targets have exactly one manifest and
one buildinfo reference for the payload's package identity, not a choice among duplicates
(T9). The targets checks reject duplicate keys as `duplicate-key` and an incomplete
or repeated known-kind group as `target-incomplete`, before either fetch or install
selects references. For a split manifest, authenticate and check all its inventory
siblings before requesting the payload. The directory must satisfy C6's ownership,
empty-directory and no-live-root rules. This does not install a package.

## C11 — State corruption and recovery boundary

A damaged current pointer, generation header or role file refuses `state-invalid`
without repair writes or selection of an older generation. The diagnostic says
`re-bootstrap into a new, empty state directory from a caller-supplied pinned root`.
That explicit operator action leaves the damaged directory alone; it is not an
automatic recovery feature. For trust inside an initialized package root, C17 provides the explicit
`trust reset` operation without changing its package database. `recover-offline` refuses `offline-recovery-refused`.
See TRUST T19 for the distinction between candidate fuzz and committed corruption.

## C12 — init

`init --root DIR --repo URL --pinned-root FILE --arch A --slot S [--now UTC]`

DIR must exist on a qualified filesystem (TRANSACTIONS X2) and, for an
unprivileged caller, belong to the caller. Makes `DIR/var/lib/paxage` (the lock
inode, generation 0, `current`, `transactions/`, `trust/` bootstrapped from the
caller's pinned root) and `DIR/var/cache/paxage`. An existing state refuses
`state-exists`; a state or cache directory that lies on another filesystem than the root
refuses `cross-filesystem PATH` (TRANSACTIONS X2). The ownership mode (privileged for
euid 0, logical otherwise) is fixed here. `init` holds DIR itself while it runs, so a
second `init` on it exits 7, and a filesystem that cannot lock a directory refuses
`lock-unsupported`. On a root with PAX's update lock it takes that too, records that
packages were set up, and refuses `state-lost` where a database was lost (TRANSACTIONS
X13). Success: `init ok`.

## C13 — install, upgrade, remove, autoremove

- `install --root DIR SPEC... [--tls-roots FILE] [--now UTC] [--budget N] [--dry-run]`: SPEC is C1's
  `NAME[OPVERSION]`. Updates trust (C9), resolves the requested packages with
  every explicit installed package against the trusted targets, stages and
  applies the plan (X5). The solver gets every eligible version
  (FORMAT F3), however many there are. Its search stops after 1,000,000 steps with
  `budget-exceeded` (exit 4), which says to repeat the request with a larger `--budget N`.
  Any number of names may be given; the system's own limit on a command line is the only one.
  The first selected package that meets each requested name or capability is recorded
  as explicit, so `autoremove` keeps it. Later commands remember that package's own
  name, not the capability that was requested.
  Neither verb implicitly downgrades an installed name, architecture and slot.
  A downgrade needs a direct version constraint matching the older version and
  excluding the installed one, such as `install --root DIR foo=1-1` or
  `install --root DIR 'foo<2-1'` for an installed `foo 2-1`. A dependency or a
  request for a differently named provided capability does not grant permission;
  an incompatible plan refuses `unsatisfiable` (exit 3) before printing a plan.
  `versions --root DIR NAME` lists the versions there are (C19). To go back to an older one on any root but `/`, run two commands:
  `upgrade --root DIR`, then `install --root DIR NAME=OLDER`. In releases up to 0.5.1
  the second alone can refuse `budget-exceeded` (exit 4) when about twenty or more
  newer versions of the root's other packages are listed. The first moves nothing
  extra, because install brings those packages to their newest versions as well.
  On the live root `/`, install instead holds every installed package it was
  not asked to change (TRANSACTIONS X1): a requested installed name moves only
  when the request excludes its installed version, and a request that needs a
  held package to change refuses `live-root-held NAME` (exit 1).
- `upgrade --root DIR [--tls-roots FILE] [--now UTC] [--budget N] [--dry-run]`: the same, for the whole
  snapshot, with no names.
- `remove --root DIR NAME... [--purge] [--dry-run]`: removes the named packages'
  owned paths (X9); `--purge` also deletes their residual configs. The essential
  `pax-base` is never removed: a remove, or any plan that would drop it, refuses
  `essential pax-base` (exit 1) and writes nothing.
- `autoremove --root DIR [--yes]`: lists `orphan NAME VERSION` for packages
  unreachable from explicit and essential ones, writing nothing; `--yes` removes
  them together.

A split inventory that is missing or corrupt is reported by package and version and
left out of the closure. A different suitable version can still be selected; other
packages from the same signed list remain usable. The broken version's payload is
not fetched. A verified split inventory is kept with its manifest on a directory
root so offline commands do not need the repository. An installed PAX system does
not admit a new split manifest while its recovery reader has no release guarantee.

A signed manifest this client cannot read (FORMAT F3) is left out of the closure, and
install and upgrade first print `ignored NAME VERSION: needs feature F` for it. upgrade
then prints `held-back NAME: installed V, newer W needs feature F; upgrade pxg
first` for each package it leaves at V below such a version W, naming the newest W,
and goes on with the rest (exit 0). When a readable package replaces an explicitly
installed one, upgrade on a directory root solves once more without that package's
request; if that plan replaces it, upgrade prints `held-back NAME: R replaces NAME,
which was installed explicitly` and goes on with its plan, which keeps NAME (exit 0). `install NAME`, when only such manifests carry a
version of NAME that meets the request and none is installed, refuses
`unsupported-feature NAME` (exit 1) and writes nothing in the root. For a newer
schema, `needs feature F` reads `needs schema N`.

From a list with an index (TRUST T26) the lines are the same, about fewer versions. `ignored`
names the versions of a package the command looked up that are newer than the newest one it can
read, and comes after the search. `withdrawn NAME VERSION: REASON` says that a version named on
the command line is marked; after `unsatisfiable`, that a marked version was passed over
(`removed NAME VERSION: REASON` likewise). A search that reads much says on stderr how far it is;
it can be stopped, and nothing has been changed by then.

Each prints its plan (`install`, `upgrade`, `remove`, `mark`, `residual`,
`proposal`, `purge`, `pending` lines), then `VERB ok generation=N`, or `VERB ok
nothing to do`. `--dry-run` prints the plan and writes nothing but trust and
cache state. A refusal before staging changes no package files or database
generation. Trust and cache updates may already have completed when a destination
on another filesystem is refused (`cross-filesystem PATH`, TRANSACTIONS X2).
The transaction, trust and cache storage directories are checked before those updates.
A failure after it is undone in-process (`rolled back`) or left for `rescue`
(`rollback refused`).

## C14 — status and verify

`status --root DIR [--json]` is read-only. On a plain directory it takes no lock. On a
root with PAX's update lock, and on any root mounted below a running system or in PAX's
rescue session, it shares the locks of TRANSACTIONS X13 and exits 7 beside a writer. It
prints: generation, mode,
installed packages with reasons, residuals, proposals, accounts, pending actions,
and the pending transaction (`recovery-needed t<N>`). JSON keys: `generation`,
`pending`, `ownership`, `packages`, `residuals`, `proposals`, `accounts`,
`pending_actions`, `client`. `verify --root DIR` takes the lock and compares every owned
non-config path with its manifest record (on a logical root, owners and set-ID bits
excluded, since they are recorded and never applied); drift prints `drift PATH (NAME)` and
exits 1. While a writer runs it exits 7, and 8 when work was left behind. Success:
`verify ok`.

`status` exits 1 when it finds something that keeps packages from being changed, so that a
script notices without reading the text. It still prints everything it can read. There are
three such cases:

- **Work was cut.** It prints `recovery-needed t<N>`, and `pending` names it in the JSON. Run
  `rescue`. On a plain directory, where `status` takes no lock, an install that is still
  running looks the same.
- **The record of package set-up is damaged** (TRANSACTIONS X13). It prints two warning lines
  on stderr, with `--json` too. `verify` refuses `package-state-invalid`.

- **The client is on trial, or it and its recovery copy do not fit together** (TRANSACTIONS X14). The
  line about the client says which.

On a PAX system whose client was replaced, `status` prints one line about it: `client V` for the
accepted one, and after it what became of a newer one, such as `; W is on trial: exit, then retry,
or restart` or `; W failed its trial: REASON`. In the JSON `client` has `state`, `active`, `trial`,
`failed` and `reason`. It is `null` where the client was never replaced, and in a directory.

Otherwise it exits 0. When it cannot answer at all, it exits 1 or 7 and says why on stderr.

`verify --root DIR --unowned` does the same, then walks the whole root (TRANSACTIONS
X12) and prints `unowned PATH` for each path that no record of the current generation
names, that is not paxage's own state or cache, that is not a directory above one of
those or above an allow-list pattern, and that no pattern in
`usr/share/pax/unowned-allowed` allows. An unowned directory is one line, without its
contents. No package owns the client and its recovery copy. They are not listed while they are what
the record of the client's replacement says. The lines follow any drift lines, in byte order, then `verify: N drifted paths`
and `verify: M unowned paths` for each kind found, and the exit is 1. A list that is
absent, recorded by no package or drifted is ignored and named first
(`unowned-allowed-ignored absent`, `unrecorded` or `drifted`). A malformed list refuses
`unowned-allowed-invalid line N: WHY`, and a walk that cannot finish refuses
`unowned-depth PATH`, `unowned-limit 65536`, `walk-denied PATH` or `path-race PATH`,
each exit 1. `--unowned` on another verb is a usage error. Without it `verify` is
unchanged.

## C15 — rescue

`rescue --root DIR` finishes a committed transaction, discards one whose intent
never became durable, or undoes one whose intent is valid (X6). It prints `rescue:
nothing to do`, `rescue: finished t<N>`, `rescue: discarded t<N>` or `rescue:
undone t<N>`. It refuses, exit 9, with `rescue-unknown-state PATH`,
`rescue-missing-backup PATH`, `rescue-malformed-intent`,
`rescue-ambiguous-generation` or, when the `transactions/` directory cannot be read,
`pending-unreadable PATH`. It refuses the same way, with `recovery-needed: t<N>
pending`, when its own kernel reconciliation leaves a transaction behind (X6). A
refused rescue may be repeated. Exit 10 is not a refusal: the transaction is finished, and
`kernel-not-kept` names the replaced kernel that could not be kept. While PAX starts, that
exits 0 (X6).

A running system whose base is made of packages is not supported yet, and neither is a mounted
one with the update lock (TRANSACTIONS X13).

On a root with PAX's update lock it first takes the locks and proves the disk
(TRANSACTIONS X13), and refuses with exit 7 or 1 and X13's words. When it leaves nothing
to recover, it adds a missing record of package set-up. A damaged one gives a warning and
exit 0, and no kernel reconciliation is started.

## C16 — The test-only failpoint executable

`target/bin/paxage-failpoint` accepts only the root verbs and reads
`PAXAGE_FAILPOINT` (X8). It is built for the transaction rows and never installed;
`paxage` and `pxg` carry no failpoint input. For the fetch rows it also reads
`PAXAGE_FETCH_KNOBS` (`waits=MS,MS read=MS free=BYTES clock=UNIX forget=WORD,WORD`:
the retry waits, the read deadline, the free space the preflight sees, a stand-in
system clock, and format features to act as if it lacked, so that the rows can
show how a client without one reads its manifests (FORMAT F3); nothing adds a
feature); the shipped executables keep TRUST T21's fixed values and every feature. For
the lock rows it reads `PAXAGE_FAILPOINT_PLACE` (`id=PARTUUID volume=yes
session=installer phase=WORD`), stand-ins for the proved disk, a mounted volume, a PAX
rescue session and the boot phase, which a test directory cannot have. The shipped
executables ask the system.


## C17 — Trust reset on a root

`trust reset --root DIR --pinned-root FILE [--now UTC]`

Use only with an independently authenticated pinned root. This is an explicit
operator decision to discard the old trust history, not automatic repair or a
fallback to metadata supplied by the repository. It may replace damaged or
healthy but abandoned trust. The package database, installed files and repository
URL stay unchanged. The live root `/` is still refused as in C2.

The command holds the package-root lock, refuses pending transactions, requires a
qualified filesystem and the recorded ownership mode, and validates FILE using
the same structural and self-signature checks as `init`. It never interprets or
repairs the old trust metadata. An existing old trust lock is acquired without
creating or rewriting it; a busy one refuses `trust-locked`.

A new private history is staged from FILE alone, with no accepted timestamp,
snapshot, targets or old rollback marks. The entire old trust directory is moved
to `var/lib/paxage/trust.damaged.N`, where N is the smallest unused positive integer.
Files, directories and dangling links at those names all count as occupied and
are never overwritten. The retained directory keeps its bytes, modes, owners and links.
The staged history is then published as `var/lib/paxage/trust`. Subsequent install
and upgrade must authenticate metadata through the normal pinned-root chain;
reset does not fetch metadata or authorize a package.

Success is exit 0 with this stdout line, substituting the chosen number:

```text
trust-reset: state moved to var/lib/paxage/trust.damaged.N
```

Without `--now`, the existing `clock=system` line precedes it. With `--now`, only
the moved-state line is printed. Missing trust refuses exit 1 with exactly
`paxage: trust-reset: no trust directory` on stderr. An invalid pin keeps the
existing bootstrap refusal and moves nothing. Root-lock contention is exit 7;
a pending transaction is exit 8, as for other root mutations. Options other than
`--root`, `--pinned-root` and `--now`, or extra positional arguments, are usage
errors (exit 2).

If publication or a sync fails after the move, the retained path is still printed
and the error exits 1; the old directory is never restored or rewritten silently.
An interrupted staging operation can leave private `.trust-reset.N` directories
or an empty reserved backup name. They are not accepted trust and are not selected
as fallback state. Keep the named backup for inspection; reset does not delete it.

## C18 — self-test

`self-test [--expect RELEASE]`

What a client says about itself, for the client it is about to replace. It checks its SHA-256, its strict Ed25519
verification, and its readers for manifests, signed metadata, the package database, transaction intents, the
record of a client replacement, the marker of PAX's update lock, the record of package set-up and the package index, each against an answer built into it, and each against a wrong input that must be
refused. It needs no root directory, reads no file, no clock and no network, and writes nothing.

Success prints, on stdout and in this order: `self-test paxage RELEASE`; `check NAME ok` for `sha256`, `ed25519`,
`manifest`, `metadata`, `database`, `intent`, `client-record`, `target-lock`, `package-state` and `index`; one line `reads NAME VERSION` for each format it
reads, `reads feature F` for each manifest feature; and `self-test ok` last. A later client may add lines and never
changes what one means. A client that takes another one in needs all of its own lines, with four exceptions: the lock's two only
where the lock is, `reads database 2` only where the installed record is in parts (TRANSACTIONS X4), of the features only
those of installed packages, and not `reads index 1`, because a client that knows no
index works from the plain list.

A failed check prints `check NAME failed` in its place, then `self-test-failed: NAME, ...` on stderr, exit 1. With
`--expect`, another release than the one named refuses `self-test-release: this is HAVE, not RELEASE`, exit 1, before
any check. Anything else on the command line is a usage error, exit 2.

A client from before this section has no `self-test`: the verb is unknown to it, exit 2.

## C19 — versions

`versions --root DIR NAME [--tls-roots FILE] [--now UTC]` updates trust (C9) as an upgrade does,
and prints every version of NAME that the repository lists for the root's architecture, newest
first, one a line:

    NAME VERSION [slot SLOT] [installed] [needs feature F] [withdrawn: REASON] [removed: REASON]

`slot` is there when it is not the root's. `needs` says what this client lacks to read that
version, as `ignored` does (C13). Any version without `needs` and `removed` can be installed by
name, `install --root DIR NAME=VERSION`, now and later: no version ever leaves a list with an
index (TRUST T24). It changes no package, but it renews the trust state and so needs what an
upgrade needs: the same locks, and on a running system the same phase and the same repository.
Where an upgrade is refused for one of these, `versions` is refused in the same words. A name the repository does not list refuses
`not-listed NAME` (exit 1).

## C20 — trial

`trial --root /`

What a client on trial does at a system's start ([Transactions](TRANSACTIONS.md) X14). The recovery copy runs it, and nobody has to
type it. It reads everything `rescue` would need, under the same locks, and writes nothing. Exit 0 and no output say that it can
do that work. 7 is a lock, 8 is work that waits for `rescue`, and 1 is everything else, with the refusal `rescue` would give. It is
refused `live-root-unsupported` outside a system's start and `client-trial` for a directory.
