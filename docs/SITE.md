# Package site

`repo index` renders the package website for one verified generation of a repository: every page, a stylesheet, a
receipt and an inventory, written into a fresh output directory. The site describes what the signed repository
offers. It is never an input to the client: `pxg` never reads a page, and nothing on a page grants trust.

## Before anything is rendered

The index verifies first and renders second ([CLI](CLI.md)). It runs the client's update path from caller-owned
trust state, authenticates every manifest, payload, buildinfo and site-data sidecar by hash and length, applies the
client's manifest schema, identity and buildinfo-binding checks, and checks every sidecar against its manifest
([Site data](SITE-DATA.md)). Only then does the renderer run. It checks the whole generation, renders every page in
memory, and refuses by name before any file exists:

| Refusal | When |
|---|---|
| `site-path` | a name, architecture or slot is not a single safe path segment (the manifest identity rule) |
| `site-package-limit` | the generation offers more than 64 name/architecture/slot identities |
| `duplicate-version` | two offered versions of one name, architecture and slot compare equal in version order |
| `site-required-dependency-missing ID requires EDGE` | a required dependency of an offered package has no provider in the generation |
| `site-output-limit` | the rendered tree, inventory included, would exceed 1 GiB |
| `immutable-rewrite` | the output directory already exists |

A refusal writes nothing. A write failure after the checks can leave a partial tree, so publish only after success.

The site cap of 64 identities is the existing bound on one install closure; about 40 identities are expected at
launch. The output cap is a fixed policy constant.

Measured on macOS arm64 with the signed site-pages fixtures: the launch-size generation (41 identities, 71 versions,
one with a 1,600-record inventory) rendered 231 files and 922,816 bytes in 86 s at a peak of 327 MB, most of that
time the manifest schema check of the 1,600-record manifest, which runs once when the objects are authenticated and
again for its sidecar ([#79](https://github.com/wolffe-lang/paxage/issues/79)). The 64-identity generation of small
packages rendered 201 files and 450,787 bytes in 1.8 s at a peak of 62 MB.

## Pages

| Path | Page |
|---|---|
| `index.html` | start page: counts and links |
| `packages/index.html` | catalogue, one row per name, architecture and slot |
| `packages/NAME/index.html` | the architecture and slot choices for one name |
| `packages/NAME/ARCH/SLOT/index.html` | every listed version of that identity, newest first, with its label |
| `packages/NAME/ARCH/SLOT/versions/v-TOKEN/index.html` | one exact version |
| `packages/NAME/ARCH/SLOT/versions/v-TOKEN/files/NNNN/index.html` | that version's file inventory, page by page |
| `get-started/index.html` | the disposable-root walkthrough |
| `trust/index.html` | the current root's role thresholds and key IDs |
| `status/index.html` | the rendering: its generation, time, counts, and the targets and root envelopes it was made from |
| `404.html` | not-found page, written for the site root |
| `assets/site.css` | the only stylesheet |
| `site-receipt.json`, `site-inventory.json` | the generation's receipt and inventory |

Name, architecture and slot are manifest identities and are used as path segments as they are. A version is never a
path segment: `TOKEN` is the lowercase SHA-256 of the version's bytes, and the full version is shown on the page.
Every link inside the site is relative; downloads link to `BASE/targets/SHA256.LOGICAL` under `--base` (default
`/pax/`), as before; only `https://` URLs from site data become outside links. `404.html` links relative to the
site root: served for a missing path deeper in the site, its links do not resolve until the server setup of a
later step answers such paths from the root.

## Content

- **Catalogue.** For each name, architecture and slot: the newest version, its summary from that version's site
  data or "Not supplied", the payload's signed size and the manifest's installed estimate (bytes and inodes). Rows
  are sorted by the bytes of the name, then architecture, then slot.
- **Labels.** Among the versions listed for one identity, ordered by paxage's version comparison, the newest is
  "Current" and the next is "Previous"; both carry the install text. Any older version still listed reads "Older,
  still listed" and carries no install text.
- **Version page.** Identity and label, the install text where it applies, the site-data fields, the licence,
  required and optional dependencies, provides, conflicts, replaces, may-depend-on-this, actions (declarations
  only), configs, the manifest's source records, the file count with a link to the first file page, and the signed
  manifest, payload, buildinfo and site-data objects with their lengths, digests and download links.
- **Dependencies.** Each required or optional edge lists the versions in this generation that satisfy it, linked,
  by the resolver's own rule: the same architecture and slot, and either the package itself or a versioned
  capability judged by its advertised version. An optional edge with no provider reads "Not offered". The reverse
  list names the offered versions whose required or optional edges this version satisfies, marked direct or
  capability and required or optional; it says what may depend on a package, not what installs.
- **Files.** Records sorted by the bytes of their paths, each with its type, four-digit octal mode with any set-ID digit (decimal in parentheses),
  numeric owner and group, length and SHA-256 for regular files, the target of a link and a config marker. A page
  holds at most 250 records and at most 256 KiB, whichever comes first, with previous and next links. A version
  with no files says so and has no file pages.
- **Install text.** Only the disposable-root sequence from [First package](FIRST-PACKAGE.md), with `$PXG`,
  `$REPO` and `$TLS_ROOTS` as on the get-started page and the exact `NAME=VERSION`, under the experimental warning.
  No page shows a command for the running system.
- **Status.** The generation identity, the rendering time given by `--now`, the package, version and architecture
  counts, and the version, envelope SHA-256 and length of the targets list and the root the pages were made from. It
  links the signed timestamp rather than quoting it.
- **Trust.** The current root's version, each role's threshold and key IDs, and a link to the
  [trust-anchor procedure](TRUST-ANCHOR.md#check-a-download-before-bootstrap). A fingerprint on the site is never
  enough on its own.
- **Footer.** Every page says that it was generated by `pxg repo index` from one verified generation, that it does
  not check the repository's freshness (pxg checks the signed metadata itself on every update), and that nothing on
  it grants trust.

## What no page states

The publisher's timers re-sign the timestamp every day and the snapshot every week (`publish/pxg-resign-*.timer`),
while the targets list and the root change only when someone signs them, at a publication or a root rotation. So no page names a timestamp or
snapshot version, digest or length, or any role's expiry: a page that quoted them would be wrong within a day of
being rendered. Everything a page says follows from the targets list and the root, and a re-sign by the timers leaves
every page's bytes as they were. The site is rendered again at each publication and root rotation. Freshness is
pxg's to check, on every update; the daily canary checks it from outside, and also that the site's receipt names the
targets list and root the repository serves (`canary-site-current`).

Every page has one `h1`, a header, a labelled navigation, a main region, a skip link and `lang="en"`; every table
has a caption and header scopes. No page has a script, an inline handler or style, or a remote asset. Package and
site-data text (licence, paths, link targets, source names, summaries and the rest) is escaped and never becomes
markup. The stylesheet uses system fonts, follows the reader's light or dark preference and keeps a visible focus
outline.

## Determinism, receipt and inventory

Pages depend only on the verified input, `--base` and `--now`: no wall clock, working directory, host, process,
locale or random value. Paths and text sort by UTF-8 bytes, versions by paxage's version order, lines end in LF.
The same input gives the same bytes on Linux and macOS.

`site-receipt.json` records schema 1, the paxage version line, `--base`, `--now`, the four role envelopes (name,
version, expiry, SHA-256, length), every target the signed targets list names (path, SHA-256, length) and the page
template revision. It is the record of what one rendering verified, not a page, so it keeps the timestamp and
snapshot it was rendered against. The generation identity shown on the status page is the SHA-256 of the receipt's bytes. Neither
file is signed; both describe one rendering.

`site-inventory.json` lists every other file of the tree with its size and SHA-256, sorted by path bytes.

## Not here yet

Release bundles and a current-generation pointer, history and retention of earlier generations, server headers and
the deployment switch belong to a later step, as does browser and assistive-technology acceptance.
