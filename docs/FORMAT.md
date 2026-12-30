# Package format v1

## F1 — Immutable targets

A package consists of `name-version.manifest`, `name-version.payload.tar`, and
`name-version.buildinfo`. External authenticated index records bind each target's
exact SHA-256 and byte length; no self-referential archive hash is embedded.
Logical names acquire TUF consistent-snapshot prefixes in the trust layer. The format layer parses data
only: no trust claim, archive reader, root mutation, signing or fetch operation.

## F2 — Literal data and rejection names

This is a strict subset of Wolf grammar/1 named struct literals, list literals,
plain string literals, decimal integers and booleans, parsed without a compiler.
A document is one named struct literal. Names and field keys are ASCII identifiers
`[a-z_][a-z0-9_]*`. Structs use `tag { key: value, ... }`; lists use `[value, ...]`.
Commas are required between members; a single trailing comma is permitted.
Whitespace is ASCII space, tab, CR and LF. No BOM, comments, expressions, calls,
interpolation, floats, null, negative integers, alternate integer bases or raw
strings. Escapes permitted: `\\`, `\"`, `\n`, `\r`, `\t`; literal braces must be
`{{` or `}}` as in Wolf. Other escapes and control bytes are refused. UTF-8 must
be shortest-form scalar encoding, excluding surrogates and values above U+10FFFF.

Rejections: `bad-utf8`, `byte-limit` (1,048,576), `depth-limit` (32 containers),
`node-limit` (16,384 values), `member-limit` (4,096 per container), `string-limit`
(65,536 decoded bytes), `integer-overflow` (maximum 9,223,372,036,854,775,807),
`duplicate-key`, `unknown-field`, `missing-field`, `field-type`, `bad-schema`,
`expression`, `interpolation`, `comment`, `bad-escape`, `control-byte`, `syntax`,
`trailing-data`. Unknown fields, not merely unknown mandatory ones, reject;
there is no optional extension namespace in v1. `features` must be empty,
otherwise `unsupported-feature`; the one exception is a manifest, which may have `index`
(F3) and `setid` (F5.1), in this order. Hash the original input bytes, never a reprint.
The file reader stops at byte-limit+1 before parsing or allocation of more input.

## F3 — Manifest

A `manifest` has every field below, no others:

- `schema: 1`, `features: []`, or `features: ["setid"]` for a package that ships a
  set-ID program (F5.1). The feature `index` says that a client which cannot read a package
  index (TRUST T22) is not to read this package either; it changes nothing else;
- `name`, `version`, `arch`, `slot`, `license`: nonempty strings;
- `sources`: nonempty list of `source { name, sha256, length }` (strings, lowercase
  64-hex SHA-256, nonnegative integer length); source names are logical references,
  never URLs to execute or host paths;
- `buildinfo`: lowercase 64-hex SHA-256 of the detached buildinfo;
- `installed_bytes`, `installed_inodes`: nonnegative integer estimates;
- `requires`, `optional`, `conflicts`, `replaces`: lists of F4 `dep` records;
- `provides`: list of `provide { name, version }` (exact versioned capabilities);
- `files`: list of F5 file records; `configs`: list of paths of regular files;
- `actions`: list of `action { kind, name, version }`, where kind is
  `account`, `directory` or `cache`; names are registry references and version is
  a positive integer. These are declarations, never executed by the format layer.

Names, architectures and ABI slots match `[a-z0-9][a-z0-9_+.-]*`, maximum 128
bytes, excluding `.` and `..`. Licence is a nonempty descriptive string, at most
4096 bytes. Version follows V1–V2. Invalid identity: `bad-identity`; invalid digest:
`bad-digest`. Comparator-equal versions in the same snapshot slot reject even
when spelling differs.

install and upgrade hand the solver every eligible package: each version the trusted
repository lists, and each installed one it does not list any more. A version older than
an installed package of the same name, architecture and slot is ineligible unless a direct
versioned request for that name matches the older version and excludes the installed
version. For example, `install foo=1-1` or `install 'foo<2-1'` can downgrade an installed
`foo 2-1`; `install foo`, `install 'foo>=1-1'`, a dependency edge or a request for a
differently named provided capability cannot authorize that downgrade. Thus an
incompatible dependency refuses `unsatisfiable` instead of implicitly downgrading. No
number of packages or versions is refused: the search is bounded by its work alone (SOLVER
S2).

This client writes an installed generation record of at most 256 packages, and no more than
the literal reader takes (F2). It reads any number of packages, and a record in parts
([Transactions](TRANSACTIONS.md) X4), so that a later release can write larger ones. A
plan whose record this client could not read back is refused before
anything is written: `installed-packages-limit` for more than 256 packages,
`installed-record` for any other bound, and `transaction-limit` when the transaction's
own record, which recovery needs, would pass 256 MiB. A record in one document that is
past the reader's bounds refuses `database-invalid`.

After parsing the literal, `check-manifest` refuses an unsupported positive schema
as `bad-schema` before checking the remaining fields, wherever `schema` is written.
Writing `schema: 2` on an inline `files` or `configs` list does not make a split
manifest; schema 2 uses the fields in F5.2. Schema 1 keeps its existing shape checks.

A signed manifest this client cannot read does not stop install or upgrade for the
rest of the repository. A manifest whose positive schema is newer than this client
reads, or whose `features` is a list of identifier strings naming a feature this
client lacks, is fetched and checked against its signed digest like any other,
kept in the cache, and left out of the packages the solver can choose from. Nothing
else in it is read. For the root's architecture, install and upgrade print
`ignored NAME VERSION: needs feature F` (several features joined by commas) or
`ignored NAME VERSION: needs schema N` on stdout, with NAME and VERSION from the signed
target. Any other manifest that fails these rules still refuses the whole update,
named by its target path. The features this client reads are
`index` (F3) and `setid` (F5.1).

## F4 — Dependency edges

`dep { name, op, version, arch, slot }`: strings. Operators are `any`, `=`, `!=`,
`<`, `<=`, `>`, `>=`; `any` requires version `""`, otherwise V2 version required.
The target's concrete architecture and ABI slot must match exactly. A versioned
provide satisfies an edge using its advertised version, not package version.
Conflicts match direct names or capabilities symmetrically; replaces names a
concrete installed package, never virtual overwrite authority. Optional edges
are advisory until explicitly requested. Duplicate provides by name reject.

## F5 — Installed file records

`file { path, type, mode, owner, group, length, sha256, target }`:
all fields required; mode/owner/group/length are nonnegative integers. Type is
`file`, `dir`, `symlink` or `hardlink`. Mode <= 0777 (decimal 511); numeric owners
<= 2^32-1. Paths are relative UTF-8, <=4096 bytes, no empty/`.`/`..` components,
NUL, absolute prefix, backslash, controls, or trailing slash. No duplicate paths,
non-directory ancestor, or payload below `home`, `var`, `run`, `proc`, `sys`,
`dev`, `boot` or `efi`. A regular file requires a lowercase SHA-256 and empty
target; other types require empty sha256 and zero length. Directory target empty.
Symlinks use a nonempty relative target whose lexical resolution from its parent
never escapes the package root. Hard links name a regular file in this manifest,
without chains, absolute names or traversal, and must match its mode/owner/group.
Config paths identify regular files
under `etc/` only. Errors: `bad-path`, `duplicate-path`, `path-conflict`,
`bad-file`, `bad-link`, `bad-config`, `bad-action`.

**F5.1 — Set-ID programs:** a manifest whose `features` is `["setid"]` may give a
record a set-ID mode, and only these records: a regular file (`type: "file"`) at
`bin/passwd`, `bin/su` or `bin/sudo`, owner 0 and group 0, mode 04755 (decimal 2541)
or 02755 (decimal 1517). The list is compiled into paxage; no package or repository
extends it. Without the feature, any mode above 0777 is `bad-file`, as before. With
it, any other record carrying a set-ID or sticky bit (another path, a hard link, a
directory, another owner, group or mode) is `set-id-mode`, and a manifest that
declares the feature but carries no set-ID record is `feature-unused`. A client
that predates F5.1 refuses such a manifest `unsupported-feature`, by name.

**F5.2 — Split manifest inventory (schema 2).** The manifest retains its identity,
metadata, buildinfo binding, dependency lists and actions. In place of `files` and
`configs` it has `file_count: N` and `first: []` (when N is zero) or
`first: [piece { sha256, length }]`. Each referenced object is a sibling named by its
lowercase SHA-256, with the given exact positive byte length. Check both before parsing.
Each object is one F2 document:

```text
inventory { schema: 2, entries: [entry { file: file {...}, config: BOOL }, ...],
            next: [] or [piece { sha256, length }] }
```

Every piece supplies at least one entry, and exactly N must be supplied before the chain
ends. A true `config` marks a regular file under `etc/`. F5 and F5.1 apply across the
entire inventory, including links whose targets are in another piece and aliases or
ancestors on opposite sides of a cut. The bytes of one piece are subject to F2; there
is no constant bound on the whole inventory. A payload checked against this inventory
is limited to its exact number of entries rather than the 100,000-entry limit of the
standalone reader. The other F6 bounds still apply. `pack` still writes schema 1.

## F6 — Restricted POSIX pax payload profile (packing and staging)

512-byte ustar headers plus per-entry pax `path`, `linkpath`, `size`, `mtime`,
`atime`, `ctime` only when needed for numeric size/time representability. Canonical
packer normalizes path order, numeric owners, timestamps, zero padding and two
zero end blocks. Size/time records use bounded decimal POSIX syntax, never GNU
base-256 headers. Required bounds: 1 MiB cumulative extension header bytes,
100,000 entries, 16 GiB installed bytes and declared authenticated payload length;
check before allocation and fail on arithmetic overflow. One local extension
header per following file; unused/duplicate keywords reject. Paths and link
semantics are F5. No global pax, GNU headers, devices, sockets, FIFOs, sparse
maps, xattrs, ACLs, set-ID bits or unknown features; the package verbs alone accept
the F5.1 set-ID records (F6.4). Reject checksum/length mismatch,
duplicate paths, malformed text, unknown type, escaping or absent hardlink target,
nonzero padding, overlapping types and inconsistent manifest inventory. Authenticate
the full blob before even staging; verify installed lengths/digests/metadata before
promotion. Never follow an archive-created symlink while staging. No archive is
parsed or extracted by the format layer. F6 reader tests belong to packing and staging, not claimed here.

**F6.1 — Exact end:** the reader accepts a payload ending exactly after its two
512-byte zero end blocks and refuses every additional byte, including zero-filled
blocks within the authenticated declared length, as `trailing-data`.

**F6.2 — Numeric encoding:** base-256 is forbidden even when a valid local pax
record overrides the value; a base-256 mode, uid, gid, size or mtime is refused
as `header-number`.

**F6.3 — Canonical checksum termination:** the existing canonical packer writes
six leading-zero-filled octal checksum digits followed by two spaces. POSIX
permits numeric termination by one or more spaces or NULs; the reader continues
to accept both. The borrowed-handle writer retains this exact package encoding,
not a different valid NUL-space spelling. Checksum calculation treats all eight
checksum octets as spaces.

**F6.4 — Set-ID entries:** the package profile used by `pack` (when its template
declares `setid`), `verify-payload`, `list-payload`, `stage` and transaction staging
accepts a header mode of 04755 or 02755 only on an entry F5.1 allows: a regular file
at a listed path, uid and gid 0. Every other mode above 0777 is `set-id-mode`, in
any profile. The payload alone cannot declare the feature, so with a manifest the
inventory comparison requires the manifest's F5.1 record, and an archive whose
manifest lacks it is `inventory-mismatch`. The archive sink's profiles keep refusing
every set-ID mode. Staging treats set-ID bits as it treats owners: logical. A staged
file is written and verified without them (its mode modulo 0o1000); only a
privileged root transaction applies them (TRANSACTIONS X5).

## F7 — Reusable bounded framing

[ARCHIVE-SINK](ARCHIVE-SINK.md) defines the borrowed runtime-handle writer and
explicit resource profiles. Package callers still use the F6 limits above;
profiles do not relax any path, type, numeric, link or exact-end rule. The CLI,
template/node budget, authentication order and canonical package bytes remain
unchanged. No encryption or publication is performed by the framing API.
