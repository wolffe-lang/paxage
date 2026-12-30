# Trust profile v1

This is the implementation contract, not a claim that the commands below ship.
It profiles TUF 1.0.37 (last modified 2026-10-08), read 2026-11-03:
<https://theupdateframework.github.io/specification/v1.0.37/>.
Canonical encoding follows the OLPC description linked by TUF §4.1:
<https://web.archive.org/web/20251209150702/http://wiki.laptop.org/go/Canonical_JSON>.
Ed25519 follows RFC 8032 §5.1 and §7.1, not implementation source.
This profile includes the original trust design and its subsequent amendments.

## T1 — Scope and limits

Only a caller-named repository (a `file://` directory, or an `https://` base
under T21), trust directory, cache and staging area are supported. Bootstrap
requires an independently pinned root supplied by the caller, never the
repository's unauthenticated root. No live-root mutation, privileged operation,
redirect, proxy, mirror discovery or installation exists in this profile.
Refusals: `unsupported-transport`,
`bootstrap-unpinned`, `offline-recovery-refused`, `unsupported-delegations`.
`install`, `remove`, `upgrade`, `sync` retain their individual C2 refusals.

Local client byte ceilings are timestamp 16,384, root 65,536, snapshot 65,536,
and targets 1,048,576. An authenticated length does not raise these ceilings.
Stop after cap+1 bytes, never read an entire hostile file before checking.
Refuse `metadata-byte-limit`; a bound length must match exactly, otherwise
`metadata-length`. A verb that reads a file without being told its role (`repo
inspect`, `repo attach`, `repo commit`) tries root, timestamp, snapshot and
targets in turn, each under its own ceiling, so a file over one role's ceiling is
tried as the next; it refuses `metadata-byte-limit` only when no role takes it. Root rotation accepts at most 32 steps per invocation;
reaching the limit without establishing termination refuses `root-chain-limit`.
Already accepted roots remain durable and the next invocation can continue.
Maximum keys 16, signatures per envelope 16, targets 768 (256 package versions
times F1's three files, which is also the most a test-only publish writes);
refuse `key-limit`, `signature-limit`, `target-limit`.
These are application bounds under TUF §5.3.3, §5.4.1, §5.5.1 and §5.6.1.
The signature ceiling is fixed at 16 from the native Linux measurement:
five batches of eight verifications of a 1 MiB message gave a median
25.425536 ms/signature (range 25.387417–25.627197), process-inclusive with
signing outside timing. Sixteen signatures therefore represent about 0.41 s
of measured verify work at the largest input, not a wall-clock guarantee.
The strict entrypoint repeated the 1 MiB measurement under the Linux 2 GiB cap: median 24.004555 ms/signature, range 23.911569–27.006438 across five batches of eight. This is a separate run, not a controlled speedup claim; the ceiling stays 16.

## T2 — Strict byte-oriented JSON reader

The reader is independent of std.json, not a pre-parser in front of it.
Input must be shortest-form UTF-8 scalar encoding, with no surrogate code
points, overlong sequences, truncated continuations or code points above
U+10FFFF. Validate bytes before constructing strings: `bad-utf8`.
No BOM, comments, trailing commas, leading plus, alternate integer bases,
float, exponent or negative integer. Values are objects, arrays, strings,
nonnegative decimal integers, `true`, `false` and `null`. Objects require quoted
keys; delimiters and whitespace are ASCII JSON punctuation and space/tab/CR/LF.
Exactly one complete value is allowed: `syntax` or `trailing-data` otherwise.

Strings accept JSON's quote, backslash, slash, b, f, n, r, t and `uXXXX`
escapes, with correctly paired surrogates. Refuse `bad-escape`,
`bad-surrogate` and literal bytes below U+0020 as `control-byte`.
Duplicate keys are compared AFTER decoding and refused as `duplicate-key`,
including a literal letter and its equivalent hexadecimal Unicode escape.
No normalization changes Unicode identity. Integers use `0` or a nonzero digit followed by digits,
maximum 9,223,372,036,854,775,807. Refuse `integer-overflow`, `negative-integer`,
`float`, `exponent`; do not convert through floating point.

Before the associated allocation, recursion or append, enforce byte ceiling
(T1), depth 16 containers, 16,384 value nodes, 4,096 members per container,
and 65,536 decoded bytes per key or string. Refusals: `depth-limit`,
`node-limit`, `member-limit`, `string-limit`. Empty containers count toward
depth; keys have string/member budgets but are not value nodes.
Keep each value's half-open byte span into the bounded original input.
Unknown fields are retained, covered by signatures/hashes and preserved on
reserialization as TUF §4 requires; known fields still undergo type and
semantic validation. Unknown fields do not authorize unsupported features.

## T3 — Canonical signed bytes

An envelope's `signed` value must be an object. Its exact source span, from
opening `{` through closing `}`, must already equal its canonical encoding;
otherwise refuse `non-canonical-signed`. Verify that span's own bytes, not a
pretty print and not the envelope. Envelope whitespace is not signed.
Key IDs are SHA-256 over canonical key-object bytes (TUF §4.2.1, §4.3).
Metadata-file hashes bind the WHOLE original envelope, including signatures
and whitespace; do not substitute the signed-value digest.

Canonical encoding uses no token whitespace, lexicographically byte-sorted
decoded keys, decimal integer spelling, and only the mandatory `\"` and `\\`
escapes for quote and backslash. Other string bytes are unchanged; never
normalize Unicode. OLPC canonical strings permit arbitrary bytes and raw
controls. This profile deliberately restricts input to valid UTF-8 and JSON
strings: a decoded control character cannot have a canonical signed spelling
in this profile and therefore causes `non-canonical-signed`. The writer must
refuse such signed data rather than emit JSON control escapes and call them
canonical. Unsigned-envelope strings still obey T2.

TUF §4.1 permits an unambiguous application encoding and §4.2.1 defines the
signature over canonical role data; neither requires accepting a noncanonical
wire spelling. The specification's own pretty-printed examples demonstrate
noncanonical signed spellings are possible; no implementation's output was
inspected. Importing arbitrary other TUF writers' files is not a v1 goal.
This canonical-input restriction is explicit, not a general compatibility claim.

## T4 — Envelopes and common role fields

Require `signed` object and `signatures` array; each signature has `keyid` and
`sig` strings. Common signed fields are `_type`, `spec_version`, `version`,
`expires`. Required-field and type failures are `missing-field`, `field-type`.
`_type` must match the requested role (`role-type`); spec_version must equal
`1.0.37` (`spec-version`), a permitted exact-match policy under TUF §4.3.
Versions are positive bounded integers (`metadata-version`). Expiry is an
actual UTC Gregorian timestamp `YYYY-MM-DDTHH:MM:SSZ`, not just a lexically
matching string; years 1970–9999 only, with no alternate zones or leap-second
spelling (`metadata-time`).
Each expiry must be strictly later than the fixed update start time when its
workflow step requires expiry checking; equal timestamps are expired.

## T5 — Keys, schemes and thresholds

Only `keytype: ed25519` with `scheme: ed25519`, pure RFC 8032 Ed25519, is
supported. Refuse Ed25519ph, Ed25519ctx, RSA, ECDSA and every other scheme as
`unsupported-scheme`; never substitute a prehash. Public keys are exactly 32
bytes encoded as 64 lowercase hexadecimal characters; signatures exactly 64
bytes encoded as 128 lowercase hexadecimal characters. Refuse `key-length`,
`signature-length`, `bad-hex`. Key IDs are lowercase SHA-256 hex and must match
the canonical public key object (`key-id`). No private material belongs in
metadata. Reject multiple IDs for the same decoded public key as `key-alias`,
so one key cannot satisfy a threshold twice under aliases.

Root, targets, snapshot and timestamp have disjoint authorized key sets,
positive thresholds no larger than their distinct authorized keys, and no
missing key references (`role-keys`, `threshold`). Distinct verified authorized
keys count once; duplicate signatures cannot increase the count. Duplicate
key IDs in the signatures array refuse `duplicate-signature` per §4.2.1;
unknown IDs are ignored and never count. Insufficient distinct valid signatures
refuse `signature-threshold`. Revoked keys are no longer authorized.
Malformed authorized signatures fail closed; invalid signatures never count.
T17's stricter invalid-point checks apply before acceptance.

## T6 — Root role

Root signed data contains `keys`, `roles`, and `consistent_snapshot: true`
in addition to T4 fields. All four roles are required; delegations and mirror
roles are unsupported. Keys and thresholds obey T5. Refuse inconsistent
snapshot mode as `consistent-snapshot-required`. Default test root policy is
2-of-3 root keys, and separate 1-of-1 targets, snapshot and timestamp keys.
Published root metadata is `metadata/<version>.root.json` and retained forever
within this writer's lifecycle (TUF §4.3, §6.1, §6.2.1).

## T7 — Timestamp role

`meta` contains exactly `snapshot.json`, with positive `version`, nonnegative
`length`, and `hashes.sha256`. SHA-256 is mandatory in this profile; no other
hash scheme is supported (`unsupported-hash`, `metadata-reference`). Fetch
only `metadata/timestamp.json`. Verify its role threshold, rollback constraints
and expiry before persisting. Timestamp version may not fall below trusted
state (`rollback-timestamp`); its referenced snapshot version may not fall
below the previously trusted timestamp's reference (`rollback-snapshot`).
For equal timestamp versions, different whole bytes refuse
`same-version-rewrite`; identical bytes mean no new timestamp. Expired cached
metadata never becomes usable through this equality shortcut. A later step
that failed previously may resume against the already trusted timestamp, not
a newly accepted equal-version timestamp (TUF §4.6, §5.4).

## T8 — Snapshot role

Timestamp binds whole snapshot envelope hash, exact length and version.
Fetch `metadata/<version>.snapshot.json`; refuse `metadata-hash`,
`metadata-length`, `snapshot-version` as appropriate before trusting it.
Verify threshold and expiry. `meta` contains exactly `targets.json`, with
mandatory version, length and SHA-256 (TUF §4.4 permits these extra bindings).
Snapshot versions and targets references never decrease within the current
key epoch (`rollback-snapshot`, `rollback-targets`). Same snapshot version with
different whole bytes refuses `same-version-rewrite` (§5.5).

## T9 — Targets role and package identities

Snapshot binds whole targets envelope hash, length and version. Fetch
`metadata/<version>.targets.json`, verify binding, role threshold and expiry;
refuse `metadata-hash`, `metadata-length`, `targets-version` or
`expired-targets`. Any `delegations` field refuses `unsupported-delegations`.
Each logical target binds SHA-256, exact nonnegative length and `custom` fields
`name`, `version`, `architecture`, `kind` (manifest, payload or buildinfo).
Identity obeys F3, package versions obey V2, and kind must agree with F1's
suffix. A package identity has exactly one target of each known kind; the three
must agree on name, version and architecture. Staged fetch and install rely on
that unique match, not on the order of references. A repeated known kind is
incomplete, and a duplicate logical key is already refused by T2. Refuse
`target-identity`, `target-kind`, `target-incomplete`; an empty repository is
allowed. A target of any other kind spelled as an F3 identity is kept under the
signature and ignored, so a later repository can add a kind without breaking
this client: it joins no package, authorizes nothing, and a fetch that names it
refuses `target-kind`. `site-data` is such a kind: a signed per-version sidecar for the package website ([Site data](SITE-DATA.md)), which clients keep and ignore. A kind that is not an identity refuses `target-kind`. Keep all additional custom data authenticated, never executable.
Same targets version with different whole bytes refuses `same-version-rewrite`.
Targets rollback knowledge comes from trusted snapshot metadata and resets
with it under T12, not a permanent independent targets high-water mark.

## T10 — Repository names

Metadata references are logical `snapshot.json` and `targets.json`, NEVER
prefixed paths. The client derives the versioned metadata filename and
`targets/<sha256>.<logical-name>` itself (TUF §6.2.1, §5.7). A logical target
is one F1 basename, no slash, backslash, NUL, control byte, `..` substring,
absolute name, percent-encoded path interpretation or URL query/fragment;
refuse `logical-name`. Its digest prefix is derived from authenticated metadata,
never accepted from an arbitrary mirror filename. Dishonest bytes behind that
prefix refuse `target-hash`; an absent expected filename refuses `target-file`.
No repository byte chooses a location outside the
caller-supplied repository, a local directory or a T21 base URL. In a local
directory, nonregular files and detectable symlinks refuse `repository-file`;
over the network no redirect or other endpoint is followed.

## T11 — Bootstrap and trust state ownership

Bootstrap exclusively creates the initial state in a caller-named private
directory from the caller's pinned root file, validates structure and self-threshold, and
records its exact bytes. Self-signature alone is NOT the bootstrap trust
anchor: provenance is the caller's pinned input. Existing state is never
silently overwritten (`trust-state-exists`). State is scoped to that root
history and one caller-supplied repository; switching repositories requires
an explicit new state directory, not a metadata instruction.

## T12 — Sequential root rotation and recovery

Try exactly trusted root N+1, never skip versions. Authenticate each candidate
under BOTH the old root threshold and its own root threshold; reject
`root-old-threshold`, `root-new-threshold`, `root-version` as appropriate.
Old and intermediate roots may be expired during rotation. Persist each fully
verified root atomically before proceeding. The final trusted root must be
unexpired (`expired-root`). A malformed existing N+1 is not treated as absence.
If a root candidate reuses N with different bytes, name `same-version-rewrite`.

When timestamp OR snapshot authorized keys rotate, delete/reset BOTH trusted
timestamp and snapshot state (TUF §5.3.11); target rollback references in that
snapshot disappear with it. Do not reset for an unchanged key set alone or
retain an unconditional numeric high-water mark that prevents fast-forward
recovery. The reset obligation is persisted with the accepted root, so an
interruption cannot forget it. Old targets cease to authorize fetching until a
new complete chain is verified. Preserve the trusted update-time floor across
key rotations. A failed write leaves either the old durable root/state or the
new fully verified durable root/state, never a mixed invalid state.

## T13 — Update order, clock and partial failure

Record one fixed `now` at entry (TUF §5.1), from explicit `--now` UTC or the
system clock. Without `--now`, output explicitly says `clock=system`. Tests
always supply `--now`. Never use repository time. If now precedes the durable
floor refuse `clock-before-floor`; expiry failures name their role. A system
clock earlier than this build of paxage (a floor compiled in, raised at each
release) refuses `clock-before-build`, naming the clock's reading and how to set
it; an explicit `--now`, a test option, is never judged against that floor.
Update root, timestamp, snapshot, then targets. Persist only a step that has
completed every applicable verification; failures identify the step and leave
all earlier fully verified state usable for a subsequent update. No target
is usable until the complete current chain verifies at the supplied now.
The stored time floor advances monotonically with accepted update state.

## T14 — Durable writes

All trust-state changes use exclusive temporary-file creation within the
caller-named directory, full write, `fs_sync`, atomic rename and `sync_dir`.
An existing temporary name is a refusal, never truncated. Do not claim durable
success until directory sync succeeds. Persist enough root epoch/reset and
verified metadata state in one atomic authoritative generation to prevent
mixed generations; uncommitted temporary files are never read as trusted.
Refuse `state-create`, `state-write`, `state-sync`, `state-rename`,
`state-dir-sync`, `state-invalid`, each with the current workflow step.
A post-rename I/O error may leave the new verified state visible; report the
error, never pretend the old bytes necessarily remain. No automatic deletion
outside caller-named state/cache directories.

Each generation directory `g<N>` contains unprefixed role files and a small
`state.json` header carrying hashes, rollback marks, the canonical repository
path, the time floor and completed stage. The atomic `current` pointer binds
that header by SHA-256. Once a package index was seen, the header also says so (T25). Sync every role file, the header, the generation
and its parent before replacing `current`; then sync the parent again.
Orphan generations and temporary pointers are never selected as authoritative.
Readers recheck the header hash, role hashes, signatures and reference bindings.

## T15 — Test repository writer

Generate test keys only into a caller-named private directory; each file has
an explicit `test-only` marker and mode 0600. Refuse an unmarked key with:
`Real repository keys require a constant-time signing review and a production key ceremony`.
Never load real keys or put private keys into CI secrets; generate test keys
per run. Signing/public derivation use std curve25519, hashing uses std SHA-2.

Create target objects, versioned targets, then snapshot, with all referenced
files present and synced before timestamp publication. Every immutable output
is create-only, including root; refuse `immutable-rewrite` even if bytes match.
The one relaxation is `repo commit`: a versioned file already present with the
identical bytes is left as it is, so a commit interrupted between two writes can
be run again and finish. The file given is verified against the root first, so
the name of a file on disk never stands in for its signatures, and other bytes
under the same name still refuse.
Only `metadata/timestamp.json` may be replaced, using T14's atomic sequence,
with timestamp last (TUF §6.2.1 and §6.3). Failed publication must leave old
published timestamp intact until the atomic replace; orphan immutable files
are harmless, not authorization. Default validity windows are timestamp 48 h,
snapshot 14 d, targets 90 d, root 365 d, overridable explicitly per call.
These defaults await project confirmation; they are not cryptographic facts.

Production metadata is signed outside paxage. paxage never loads a production
private key and never signs it: it writes the exact bytes to be signed
(`repo draft-root`, `repo draft-targets`), an external signer such as the
OpenSSL 3 command line makes a detached 64-byte Ed25519 signature over those
bytes alone, and `repo attach` verifies each signature with the same strict
check a client uses before it writes the envelope. The signature must be by a
key the defining root lists for the role (`unknown-signer` otherwise), must
verify over the signed bytes (`bad-signature`), must be exactly 64 bytes
(`signature-length`), may appear once per key (`duplicate-signature`), and the
role's threshold must be met (`threshold-not-met`). A new root is checked
against its own threshold and, when the previous root is named, against the
previous root's too (`previous-threshold-not-met`). Every output is
create-only. Signing keys and their handling are outside this document; the
verbs read public keys only.

## T16 — Cache and staging

Unverified bytes live separately in `.part`. Stream each entire target through
std SHA-256 and exact-length checking; refuse `target-length`, `target-hash`.
A digest's `.part` files left by failed attempts are removed before a new
attempt, under the cache lock, so failures never exhaust the part area.
Only after full verification and sync may it become `objects/sha256/<hex>`.
Never consume `.part` as verified; reverify existing objects before exposing
them, since a pathname is not authentication. No unverified prefix is usable.
Fetch records its logical target identity; `stage` receives payload digest
and length from verified targets metadata and an authenticated manifest.
Stage still performs its own C6 verification. Staging is not installation.

## T17 — Cryptographic qualification

RFC 8032 §7.1 positive vectors and std-vendored Wycheproof ed25519 invalid
vectors are qualification inputs; vendor data is read directly, never copied
by hand. Refuse noncanonical S >= L (`non-canonical-scalar`), noncanonical
key or R encodings (`non-canonical-key`, `non-canonical-R`), small-order key
or R (`small-order-key`, `small-order-R`), and wrong lengths (T5).
Use std `curve25519.verify_strict`, never another Ed25519 implementation. A missing primitive
rejection is a qualification failure to report, not permission to implement
new curve arithmetic here. Native Linux verify cost, including sample count,
message length and timing distribution, must justify T1's signature bound.

## T18 — Independent and end-to-end evidence

An independently authored Python generator emits canonical bytes from this
profile/specification and signs through OpenSSL Ed25519 as a black box only
inside an unprivileged network-disabled Linux container. Record OpenSSL's
version. Verdicts come from these clauses, never from a tool's acceptance.
Verify the generator's valid repository, and use OpenSSL to verify this
writer's signatures over the same signed bytes. Pack two packages, publish,
bootstrap, update, fetch and stage on both CI hosts, then publish/update/stage
new versions; check exact tree equality, exits and stdout.

Every prediction attack row has a named outcome. Fuzz at least 100,000 seeded
mutations per CI run across all four roles and trust state, per-input timeout,
and independently verify surviving state after each attempt. Crash, trap,
hang or unverifiable state fails. Memory-growing cases run only on Linux
under a 2 GiB address-space cap. One final-head, one-hunk local plant removes
one check and must fail its named row; it never lands on the main branch.
Every final gauntlet step's END exit is recorded; wrapper success is not proof.

## T19 — Candidate fuzz and committed-state corruption

Fuzz proposed-state serialization and load inputs against a protected accepted
generation. A malformed candidate never replaces that generation. Every
metadata/update mutation leaves the accepted state verifiable, including valid
partial chains. Test this separately from deliberately corrupting committed
storage; a damaged input file is not an accepted state produced by an update.

Corrupt each committed file independently: `current`, the generation header,
and root, timestamp, snapshot and targets files. The client refuses
`state-invalid` and performs zero writes: no repair, automatic selection of an
older generation, reduction of a high-water mark, or change to the clock floor.
Its refusal says: `re-bootstrap into a new, empty state directory from a
caller-supplied pinned root`. That is an explicit operator action, not an
automatic client recovery feature. The damaged directory remains untouched.

For trust inside an initialized package root, `trust reset --root DIR
--pinned-root FILE [--now UTC]` is the explicit operator operation (CLI C17). It
validates the caller's independently authenticated pin, stages a fresh history,
and moves the entire old trust directory to the first unused
`var/lib/paxage/trust.damaged.N`, never repairing it or overwriting an occupied
backup name. It names the retained directory in its output and leaves the package
database and installed files unchanged. Only the supplied pin authorizes the new
history; all subsequent metadata and packages still pass the normal signature,
binding and freshness checks. Old accepted versions and clock floors are not
recovery anchors and are not carried into the new history. The root's recorded
repository URL is retained. No metadata is fetched during reset.

An independent recovery anchor and a redundancy policy remain future work, not an
implied fallback here. This decision adds T19 after the
original prediction of eighteen clauses; the prediction is not retroactively
changed.

## T20 — Trusted local storage boundary

A party able to write the trust-state directory is outside v1's threat model.
It can replace any part of the state, including the root. Coherent rollback of
local trusted storage is therefore not detected: a previously valid `current`
pointer and its unchanged historical generation still verify. TUF treats the
client's own trusted metadata as trusted. Production state will be root-owned
by the transaction layer; v1 uses a private caller-owned directory without claiming to
protect it from its owner.

Mirror rollback, freeze and mix-and-match remain in scope. T19 refuses
malformed or inconsistent committed storage without repair; it does not claim
an independent monotonic anchor. `tools/witness-trust-replay` pins this known
limit explicitly, never as a successful rollback-protection row. Its original
witness is `mac-replay-2b3af8e.record` in the lane's evidence.

An independent monotonic anchor and its crash protocol remain future work. No ad-hoc anchor is introduced here. T20 is a further ruled
addition to the original eighteen-clause prediction.

## T21 — Network transport

A repository URL is a literal `file:///` path or an `https://` base; plain
`http://` is accepted only for a literal loopback address (`127.0.0.1` or
`[::1]`), for tests. Anything else refuses `unsupported-transport` before any
network. There are no redirects, proxies, credentials, queries, fragments,
content codings or insecure mode. The URL is canonicalized before it is bound
into trust state and the root's database: scheme and host in lower case, the
default port dropped, exactly one trailing slash. Every path requested is
derived from that base and authenticated metadata (T10).

TLS is wolf-std's client profile: TLS 1.3 only, `TLS_CHACHA20_POLY1305_SHA256`,
X25519, a chain validated to a roots file of concatenated DER certificates read
whole. The default file is `/etc/ssl/certs/ca-roots.der`, the one PAX ships;
`--tls-roots FILE` names another. No environment variable changes it. Validity
is judged at the command's one fixed time (T13).

One HTTP/1.1 connection serves a run, with `Accept-Encoding: identity`. Only a
200 framed by `Content-Length` or chunked carries a body. A redirect refuses
`http-redirect`, a content or transfer coding `http-coding`, a body delimited
only by the connection's close or any other framing fault `http-framing`, any
other status `http-status N`. A length is judged from `Content-Length` before
any body byte is read: above the metadata ceiling `metadata-byte-limit`, and not
the authenticated length `metadata-length` or `target-length`. Target bodies
stream into `.part` through SHA-256 (T16). The `Date` header is never read.

Every read waits at most 30 seconds; silence past that is `fetch: stalled`. A
connection that cannot be made is `fetch: connect HOST:PORT` (a failed name
lookup is reported the same way), a refused one `fetch: refused HOST:PORT`, a
connection lost before a whole response `fetch: reset HOST:PORT`. These, a stall,
a body cut short, a 5xx and a 429 are retried twice, after 10 and then 30
seconds. A TLS rejection (`fetch: tls NAME`, NAME being the client's own name
for it), a length or hash refusal and any other 4xx are never retried. The
connection attempt itself has no deadline in this toolchain: it waits as long
as the host's own connect does (about two minutes for an address that never
answers, with Linux defaults), its name lookup included. The transport takes a
connect deadline when the toolchain offers one.

Absence is only a 404 or 410. For the next root it ends rotation (T12); for any
other metadata it is the `not-found` a missing local file gives (the timestamp's
is `repository-missing`); for a target it is `target-file`. Any other failure to
read a next root stops the update, so a broken connection never hides a
rotation. A versioned metadata file that vanishes in the middle of an update
(the repository was republished) restarts the update once from the timestamp.

Every network read happens before a transaction's first durable step: trust
state advances only with verified metadata (T13, T14), and payloads reach the
cache, after a free-space check that refuses `cache-space`, before the
transaction opens.

## T22 — Package index

`install`, `upgrade` and `versions` read the index when the list has one (T26).
`tools/generate-package-index` is written from T22 and T23 alone, to check a client against.

The targets list (T9) names every file of every version in one object, so it has a
ceiling (T1) and a client must read all of it. An index has neither. It is a tree of
small pages; each page names those below it by SHA-256, and the signed targets list names
the top one. One signature therefore covers every version, however many there are, and a
client reads only the pages on the way to a package. This is not a TUF delegation: the
targets role signs all of it, and no other key takes part.

The signed part of the targets list may have the field `index`:

    "index":{"format":1,"height":3,"root":{"length":1530,"sha256":"..."},"versions":20000}

`height` is the number of pages from the top one to an entry, at least 1. `versions` is the
number of package versions in the tree. A field that does not have this shape refuses
`index-field`. A `format` other than 1 refuses `index-later`, whatever else the field has:
the repository is newer than the client.

**Pages.** A page is the file `index/SHA256`, named after its own hash and never changed.
Its bytes are canonical (T3) and hold one object:

    {"entries":[...],"format":1,"height":1}

At height 1 a page is a leaf, and an entry is `{"key":[...],"value":{...}}`. Higher up, an
entry names a page one lower: `{"first":[...],"length":N,"sha256":"...","versions":N}`,
where `first` is the first key in or below that page and `versions` the package versions
there. Unknown fields are kept and ignored. Only an empty index has a page without entries,
its one leaf.

**Keys.** A key is a list of strings; the first is its kind.

| Key | Value |
|---|---|
| `["package",NAME,ARCH,SLOT,VERSION]` | one version of a package |
| `["provides",CAPABILITY,NAME]` | `{}`: some version of NAME provides the capability |
| `["replaces",OLD,NAME]` | `{}`: some version of NAME replaces OLD |

Names, architectures and slots obey F3, and versions V2. Keys sort by their second part,
then by kind, then by the other parts in turn, all as bytes, but the VERSION of a package by
V1. A key of one part comes before every key that has a second one, and a key comes before
the longer ones that begin with it. So the versions of a package lie together, oldest first,
and right behind them the names that provide it and those that replace it. A client needs all
three before it takes a package's newest version, and finds them on one way down. Two versions
V1 calls equal have the same place, and only one may be listed. A client skips an entry of a
kind it does not know. Its parts sort as bytes.

A package's value has `schema` and `features`, the manifest's own (F3), so that a client
can tell what it cannot read without fetching it; and `files`, with `length` and `sha256`
for `manifest`, `payload`, `buildinfo` and, if there is one, `site-data`. The files keep
their places and names (T10). Two more fields may be there, each a nonempty text giving the
reason:

- `withdrawn`: the version is faulty. It is never chosen unless its exact version is asked
  for; then the reason is printed and the install goes on.
- `removed`: the files may no longer be distributed, and are gone. An install refuses
  `version-removed`, with the reason, before it fetches anything.

Neither takes a version out of the index. No version ever leaves it. A reason is at most
512 bytes, on one line. Of a removed version only the payload goes: its manifest and build
record stay in the docroot, because a client reads the manifest of every version it is shown.

**Reading.** For each page a client checks, in this order, and refuses at the first fault:

| Check | Refusal |
|---|---|
| the length its parent gives is at most 1,048,576 | `index-page` |
| the file is there | `index-missing` |
| its length and SHA-256 are what the parent gives | `index-hash` |
| it obeys T2, is canonical, and is a page of format 1 | `index-page` |
| its height is one less than its parent's; the top one's is the index's | `index-height` |
| every entry has the shape and key given above, and only an empty index's leaf has none | `index-page` |
| each key is greater than the one before it | `index-order` |
| the first key is the one the parent gives, and the last is less than the parent's next | `index-range` |
| the package versions add up to what the parent gives | `index-count` |

To find a key, take the last entry whose key is not greater, and go down. When the leaf does
not have it, the index does not: the checks leave no page that could hold it unseen. A
mirror can withhold a page, which refuses, but cannot hide a version. Every step goes down
by one, so a search ends however the pages were made.

## T23 — Writing the package index

A tree follows from the tree before it and the set of entries added or changed, not from
their order, so two writers given the same make the same bytes.

1. Sort the entries by key. Two with one key refuse `index-order`; one longer than 8,192
   bytes in canonical form refuses `index-entry`.
2. In a leaf, put each entry in its place, instead of the entry with that key if there is
   one. In a higher page, give each entry to the child whose range holds it, one before all
   of them to the first child, and put what comes back in that child's place. A child that
   is given nothing is not read.
3. A page of at most 12,288 bytes stays one page. A longer one is cut: entries go into a page
   in order until the next one would take it past 9,216 bytes, and then into a new page. A
   page takes at least one entry.
4. While more than one page is left at the top, a page one higher is made over them, and cut
   in the same way.

Pages are never joined, since nothing leaves the index. A new version without capabilities
writes at most two pages a level, and one more when the tree becomes higher. A reader does
not depend on 12,288, 9,216 or 8,192: a later writer may cut elsewhere.

## T24 — What a list with an index must keep

`repo draft-index` writes the next list from the last signed one, and `repo commit` places
a list. Both make the same comparison, the draft before anybody signs and the commit before
its first write. A list with an index, or one that follows a list with an index, must pass:

| Rule | Refusal |
|---|---|
| a list that had an index has one | `index-lost` |
| nothing leaves the index | `version-dropped NAME VERSION` |
| nothing in it changes, but `withdrawn` and `removed` (T22) | `version-changed NAME VERSION` |
| the plain list keeps every file it had | `version-dropped NAME VERSION: not in the plain list as it was` |
| every version in the plain list is in the index, with the same files | `index-plain NAME VERSION` |
| the files of an added version are in the docroot, whole | `commit-dangling NAME VERSION` |
| the index says of an added version what its manifest says | `index-manifest NAME VERSION` |
| the last two hold for a version whose mark changed; of a removed one the payload may be gone | the same two |
| every page that is read passes T22 | `index-missing`, `index-hash` and the others |

For an entry of another kind the refusal names the parts of its key. The comparison reads
the pages in which the two trees differ and no others: pages with the same hash have the
same content below them. Each mark that is set, changed or lifted is printed.

`repo draft-mark` writes the next list with one mark set, changed or lifted, for one version
named exactly; there is no form for a range, and nothing else in the list changes. A payload
may be deleted only after the list that says `removed` is the one clients are given. From then
on a commit accepts that the payload is not there, also where the plain list names it; one
that is there and altered still refuses `commit-dangling`. To lift `removed`, the payload must
be back first.

The plain list is written again only when a batch puts a version into it by name (`--plain`).
Then every entry must be one this program writes the same way, or the draft refuses
`plain-fields`.

The previous list is the one clients are given now, through the timestamp and the snapshot;
when that chain cannot be read, a commit of a list refuses `commit-live`. A draft refuses a
signed field it does not know, `list-field NAME`, because the next list would lose it.

## T25 — What a client remembers of an index

A client remembers that a repository had an index, and the most versions any list of it
had. The header of the trust generation (T14) then has two more fields, `index_format`, the
format of the last index seen, and `index_versions`. Without an index the header is as it
always was. The two are judged when a targets list is accepted, after its signature:

| The new list | What happens |
|---|---|
| has no index, and the repository had one | refused, `index-lost`. The list is not stored, so the next command refuses it again, until a list with an index comes |
| has an index field that is not one (T22) | refused, `index-field` |
| has an index of a later format | accepted; the count remembered does not change |
| has fewer versions than were remembered | accepted. Each install and upgrade warns, `the list has N versions, and had M before`, until there are M again |

Nothing makes a client forget these two but `trust reset` (CLI C17), which starts a new
history. A change of keys does not.

**Going back to a client before this one.** paxage 0.5.1 and earlier read a root that has the
two fields, and work on it. They drop the fields when they next write, and keep the whole
signed list; a newer client that comes back finds the index in that list and remembers it
again. One case is lost: if the older client itself accepts a list that has lost its index,
nothing on the root says any more that there was one, and the newer client will read that
list without a refusal.

## T26 — Choosing packages from an index

When the accepted list has an index, `install` and `upgrade` choose from the index alone and
the plain list is not looked at. They read what the search needs (SOLVER S2) and nothing else:

- **Pages** on the way to a name asked for or required: its versions, newest first and a page
  at a time, and who provides the name. For an installed package that a plan may drop, also who
  replaces it. A page is checked as T22 says before anything in it is used, and refuses by the
  names given there. Over the network it is kept in the cache under its hash; a page that is
  kept is not fetched again.
- **A manifest** when the search comes to its version. That of the newest version for each request,
  and for each requirement of a manifest that was read, is fetched at once, because the search
  most often comes to it; after eight versions of one name, several older ones are fetched together. It must have the length and hash, the
  name, version, architecture, slot and build record that its entry gives (T9, T10), and must
  not need a feature that the entry does not name (`index-manifest NAME VERSION`).
  For schema 2, look up each inventory piece beside the manifest in `targets/`,
  under its digest alone. A bad inventory disqualifies that version by name before
  its payload is requested; other versions still take part in the search.
- **The payload and the build record** of the versions in the plan.

The plan, and a refusal, are those of the whole list, of which a client leaves out:

- a version it cannot read. The entry says so, and its manifest is not fetched;
- a version marked `withdrawn` or `removed`, unless the command line names exactly this version
  (`NAME=VERSION`). Then `withdrawn NAME VERSION: REASON` is printed and the command goes on,
  while a removed one refuses `version-removed NAME VERSION: REASON` before anything of it is
  fetched. A dependency that needs exactly a marked version does not name it in this sense. An
  installed version stays what it is, whatever its mark;
- a version older than the installed one, unless the command line asks for it (CLI C13).

Two things differ from a list that is read whole. A damaged or missing file refuses only when it
is looked at. And an installed package is taken from the database: it is compared with the index
only when its name is looked up.

A list whose index has a later format is still good for one thing. `install pxg`, or `upgrade
pxg` on a running system, chooses the client from the plain list; every other request refuses
`index-later`, and says how to get the newer client.

## T27 — Checking a repository with an index

A repository audit is stricter than selecting a package. It does not report a
repository verified when a listed split inventory is missing or wrong; it names the
package and version, even if installing another package from the same list would work.

`repo verify` bootstraps and updates as a client does, and then reads the whole index from its first
entry to its last. Every page passes T22. Of each version:

| Check | Refusal |
|---|---|
| the manifest, build record, site data and payload are there, with the length and SHA-256 the entry gives | `target-file`, `target-length` or `target-hash`, with NAME VERSION |
| the manifest has the entry's name, version, architecture and slot | `target-identity NAME VERSION` |
| it names the entry's build record | `buildinfo-hash NAME VERSION` |
| it has the entry's schema and features | `index-manifest NAME VERSION` |
| each capability and replacement it declares has its entry | `index-manifest NAME VERSION` |
| the site data describes this manifest | the refusals of [Site data](SITE-DATA.md) |

Every file of the plain list must be in the index, the same (`index-plain NAME VERSION`). A manifest
that needs a later client is judged by its files, its schema and its features. Of a version marked
`removed` the payload may be missing, also where the plain list names it. A local one that is there
must be whole; over the network it is not asked for.

`repo verify --changed-from N` makes the comparison of T24 between list N and the list clients are
given now, and reads the files of the versions that are new or marked otherwise. A change to an
older file, in the docroot or on its disk, is not seen by it. So it can follow each publication, and
the whole check runs on a schedule. `repo index --changed-from N` checks the same, and reads every page
and every manifest besides ([Package site](SITE.md)).
