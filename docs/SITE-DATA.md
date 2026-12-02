# Site data

A site-data sidecar is an optional, signed, per-version file that carries a package version's description and
publisher-recorded provenance for the package website. It describes a package; it never changes what a package is,
and no package operation reads it.

## Where it lives and who signs it

- A sidecar is listed in the signed targets metadata under the logical name `<name>-<version>.site-data`, with
  `custom` fields `name`, `version`, `architecture` and `kind: "site-data"`, a SHA-256 and an exact length, like every
  target. Its bytes are stored at `targets/<sha256>.<name>-<version>.site-data`.
- The existing targets role signs it. There is no new key, role or delegation. Changing a description therefore means
  a new targets version through the offline targets ceremony; the snapshot and timestamp that follow are signed with
  the online keys, as for any batch. The package itself (manifest, payload, buildinfo and version) does not change, so
  no package release increment is needed.
- Clients keep a sidecar under the signature and ignore it, as TRUST T9 provides for any additional kind: update,
  install, upgrade and remove never read it, and `pxg fetch` of a sidecar refuses `target-kind`.

## Format (schema 1)

A sidecar is strict JSON, read by the same bounded reader as trust metadata (T2): shortest-form UTF-8, no duplicate
keys, integers only. It is plain text; nothing in it is evaluated as markup.

| Field | Required | Rule |
|---|---|---|
| `schema` | yes | the integer `1` |
| `name`, `version`, `architecture`, `slot` | yes | the manifest's `name`, `version`, `arch` and `slot` |
| `manifest_sha256` | yes | the SHA-256 of that package version's manifest |
| `summary` | no | one line, at most 240 Unicode scalars and 1,024 bytes |
| `description` | no | at most 8,192 bytes; line feeds allowed |
| `upstream_url` | no | see the URL rule |
| `published_at` | no | `YYYY-MM-DDTHH:MM:SSZ`, not later than the time of the check; a publisher assertion, not a signature time |
| `sources` | no | at most 16 records `{ "name", "sha256", "repository", "commit": { "algorithm", "id" } }` |
| `changes` | no | this version's change notes, at most 16,384 bytes; line feeds allowed |

- The whole document is at most 65,536 bytes, 512 JSON values and four levels of nested objects or arrays. Any other
  field refuses.
- Text holds no control character other than a line feed where allowed, no DEL, no C1 control, and no bidirectional
  embedding, override or isolate control (U+202A to U+202E, U+2066 to U+2069).
- **URL rule:** ASCII, `https://`, a host, no user information, no whitespace or backslash, at most 2,048 bytes. A URL
  is shown as its own text and is never decoded.
- **Sources:** each record's `name` and `sha256` must equal one of the manifest's own source records, at most once.
  `repository` follows the URL rule. `algorithm` is `sha1` with a 40-digit lowercase hexadecimal `id`, or `sha256`
  with a 64-digit one. A source commit is the publisher's record of where the source came from; it is not proof of a
  checkout or of a reproducible build.

## Refusals

| Name | Meaning |
|---|---|
| `site-data-byte-limit` | the file is larger than 65,536 bytes |
| `site-data-schema` | `schema` is an integer other than 1 |
| `site-data-field` | a field is missing, unknown or of the wrong type |
| `site-data-limit` | a length, count, value or nesting bound is exceeded |
| `site-data-text` | text holds a forbidden character |
| `site-data-url` | a URL breaks the URL rule |
| `site-data-time` | `published_at` is malformed or later than the time of the check |
| `site-data-source` | a source record matches no manifest source, repeats one, or has a malformed digest or commit |
| `site-data-identity` | the identity fields differ from the manifest it names |
| `site-data-binding` | the manifest digest differs from that package version's manifest |
| `site-data-orphan` | no manifest in the batch, or in the signed targets list, has that identity or digest |
| `site-data-duplicate` | a second sidecar names the same manifest |
| `site-data-name` | a signed sidecar's logical name is not `<name>-<version>.site-data` for its own identity |

The reader's own refusals (`duplicate-key`, `bad-utf8` and the others in T2) apply unchanged.

## Drafting

`repo draft-targets ... --site-data FILE` takes one sidecar per `--site-data`, repeated as needed. Each file is
checked against the batch's manifests before anything is staged: it must name a manifest of the batch by digest and
identity, and at most one sidecar may name each manifest. A batch with no `--site-data` drafts exactly the bytes it
drafted before.

## What reads it

`repo draft-targets` checks every sidecar it stages. `repo index` and `repo verify` read every sidecar the verified
targets list names: each is fetched and authenticated by its signed hash and length like any target (`target-file`,
`target-length`, `target-hash`), refused above 65,536 bytes (`site-data-byte-limit`), then checked in this order:
its logical name is `<name>-<version>.site-data` (`site-data-name`), the same targets list has that version's
manifest (`site-data-orphan`), schema 1, the manifest's identity, the manifest's digest and its source records. The
first failure refuses by name; the index then writes no page, and `repo verify` counts each verified sidecar in
`verified targets N`. Clients never read sidecars: a fetch of one refuses `target-kind`, with old and current
clients alike. Toolchain display names are not in schema 1: they will need buildinfo to be read, and arrive as a
later schema.

## How the index shows it

Each package page has one section per version and architecture, headed `VERSION (ARCHITECTURE)`, listing Summary,
Description, Upstream, the publisher-recorded publication time (not a signature time), Sources and Changes. A field
is shown only from a verified sidecar. A version without a sidecar, and a field that a sidecar leaves out or leaves
empty, reads "Not supplied": that is fixed site text, never package data, and nothing is inferred from a name or a
file.

Every text field is shown as text: markup and quotes are escaped, and description and change notes keep their line
breaks and nothing else. Only an `https://` URL becomes a link, with the URL itself as the link text. Each source
record shows its name, SHA-256, repository link and the publisher-recorded source commit, with the reminder that a
signed commit reference is the publisher's claim, not proof of a checkout or a reproducible build.

The front page shows one summary per package name: the summary of its newest version, by the same version order
`pxg compare` uses. If that version has no summary the cell reads "Not supplied"; an older version's summary is never
shown in its place. Among equal versions on several architectures, the first in the signed targets list is used.
