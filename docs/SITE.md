# Package site

`repo index` renders the package website for one verified generation of a repository: every page, a stylesheet, a
receipt and an inventory, written into a fresh output directory. The site describes what the signed repository
offers. It is never an input to the client: `pxg` never reads a page, and nothing on a page grants trust.

## Before anything is rendered

The index verifies first and renders second ([CLI](CLI.md)). It runs the client's update path from caller-owned
trust state, authenticates every manifest, payload, buildinfo and site-data sidecar by hash and length, applies the
client's manifest schema, identity and buildinfo-binding checks, and checks every sidecar against its manifest
([Site data](SITE-DATA.md)). When the list has a package index, everything the index names is checked as `repo verify`
checks it ([Trust](TRUST.md) T27), and the site shows every version in it. Only then does the renderer run. It checks
the whole generation, makes every page once to learn how large the site is, and refuses by name before any file
exists:

| Refusal | When |
|---|---|
| `site-path` | a name, architecture or slot is not a single safe path segment (the manifest identity rule) |
| `duplicate-version` | two offered versions of one name, architecture and slot compare equal in version order |
| `site-required-dependency-missing ID requires EDGE` | nothing in the generation provides a required dependency of a current version, the newest of its name, architecture and slot |
| `no-space: need N bytes, M available` | the disk that is to hold the output directory has not the room the tree takes |
| `no-space: need N inodes, M free` | the same, for the number of files and directories |
| `immutable-rewrite` | the output directory already exists |

A refusal writes nothing. A write failure after the checks can leave a partial tree, so publish only after success. A
manifest or sidecar that is altered while the site is made refuses `manifest-hash` or `target-hash`, or `site-changed`
when the second making of the pages differs from the first; these too can leave a partial tree. `site-inventory.json` is
written last, so a tree without it is not finished.

No number of packages or versions is refused, and no size of the site. Pages are made and written one version at a
time. What stays in memory is what the catalogue and the dependency lists need of each version, and the path, size and
digest of each page.

Measured on macOS arm64 with the signed site-pages fixtures: the launch-size generation (41 identities, 71 versions,
one with a 1,600-record inventory) rendered 231 files and 922,816 bytes in 86 s at a peak of 327 MB, most of that
time the manifest schema check of the 1,600-record manifest, which runs once when the objects are authenticated and
again for its sidecar ([#79](https://github.com/wolffe-lang/paxage/issues/79)). The 64-identity generation of small
packages rendered 201 files and 450,787 bytes in 1.8 s at a peak of 62 MB.

## Pages

| Path | Page |
|---|---|
| `index.html` | start page: counts, the signed role versions, links |
| `packages/index.html` | catalogue, one row per name, architecture and slot; or the list of its parts, when it is long |
| `catalogue/START/index.html` | one part of a long catalogue: the names that begin with START |
| `packages/NAME/index.html` | the architecture and slot choices for one name |
| `packages/NAME/ARCH/SLOT/index.html` | every listed version of that identity, newest first, with its label |
| `packages/NAME/ARCH/SLOT/versions/v-TOKEN/index.html` | one exact version |
| `packages/NAME/ARCH/SLOT/versions/v-TOKEN/files/NNNN/index.html` | that version's file inventory, page by page |
| `get-started/index.html` | the disposable-root walkthrough, and how a running PAX takes packages |
| `trust/index.html` | the current root's role thresholds, key IDs and expiries |
| `status/index.html` | the verified generation's role envelopes, deadline and counts |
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
  still listed" and carries no install text. Its page links to the two commands on the get-started page that go back to
  it, unless something it requires is not listed.
- **Missing dependencies.** An older version may require something that nothing in the generation provides. It is shown,
  its page names each such dependency, and it has no install text. A current version like that refuses the whole site.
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
  It links to the section below; no other page than get-started shows a command for the running system.
- **On a running PAX.** The get-started page says what an image needs for it (the recovery copy and a maintenance entry), and
  has the commands of the maintenance prompt: `init` with PAX's own repository and trust anchor, `install NAME` and
  `upgrade NAME`. Then it says how pxg replaces itself: the self-test, what "on trial" means, how a trial is finished, what a
  failure does, and that 0.6.0 is the lowest version to go back to ([Transactions](TRANSACTIONS.md) X14).
- **An old client.** The get-started page says that 0.1.2 and 0.2.0 to 0.2.2 stop at a package they cannot read, what they print, and
  how to put 0.6.1 or newer in their place with the same root.
- **Pages of `pxg`.** A version that can be installed says whether a running PAX can take it as its client: from 0.6.0-1 on it
  can, and before that it cannot, because such a client has no trial.
- **Status.** Each role's version, envelope SHA-256 and length (the bytes the trust state accepted), its expiry,
  the earliest expiry, the verification time given by `--now`, the package, version and architecture counts, and
  the generation identity. The signed time is not recorded. Every page carries "Verified at TIME; metadata expires
  at TIME; this page does not check freshness now."
- **Trust.** The current root's version, each role's threshold, key IDs and expiry, and a link to the
  [trust-anchor procedure](TRUST-ANCHOR.md#check-a-download-before-bootstrap). A fingerprint on the site is never
  enough on its own.

Every page has one `h1`, a header, a labelled navigation, a main region, a skip link and `lang="en"`; every table
has a caption and header scopes. No page has a script, an inline handler or style, or a remote asset. Package and
site-data text (licence, paths, link targets, source names, summaries and the rest) is escaped and never becomes
markup. The stylesheet uses system fonts, follows the reader's light or dark preference and keeps a visible focus
outline.

## A list with a package index

The site then lists what the index has, in the order of its keys, and the plain list adds nothing to it. The pages are
the same but for this:

- **Marks.** A version marked `withdrawn` or `removed` ([Trust](TRUST.md) T22) stays on the site. Its label is
  "Withdrawn" or "Removed" with the reason, and its page has no install text. The payload of a removed version is named
  with its length and digest, but not linked. When both marks are set the label is "Removed", and the page gives both
  reasons.
- **Later packages.** A version whose manifest needs a schema or feature this program lacks has the label "Needs a later
  pxg". Its page names what it needs, and its signed objects, and shows nothing else of its manifest.
- **Current and Previous** are the two newest versions without such a label. The catalogue shows the current version;
  where there is none, the newest one with its label.
- **Dependencies** name each package once: the newest version that fits, one without a label if there is one, and how
  many others fit. "May depend on this" does the same with the packages that depend on it. So the size of a page
  follows the number of packages, not that of all their versions.
- **Providers.** Any version in the index counts as a provider, whatever its label, when it is decided whether a required
  dependency is missing. A version with a label is not the current one, so it does not refuse the site.
- **The time** the site was checked is not on the pages under `packages/NAME/` and `catalogue/`. They link to the status page, which has
  it. So such a page stays the same, byte for byte, until something it shows changes.
- **Counts.** The start and status pages also say how many versions are withdrawn, removed, or need a later pxg, where
  there are any.
- **Receipt.** It has the signed list's `index` field, which covers every page of the index by its hash. `targets` holds
  the plain list, as always.

## Determinism, receipt and inventory

Pages depend only on the verified input, `--base` and `--now`: no wall clock, working directory, host, process,
locale or random value. Paths and text sort by UTF-8 bytes, versions by paxage's version order, lines end in LF.
The same input gives the same bytes on Linux and macOS.

`site-receipt.json` records schema 1, the paxage version line, `--base`, `--now`, the four role envelopes (name,
version, expiry, SHA-256, length), every target the signed targets list names (path, SHA-256, length), the list's
`index` field if it has one, and the page template revision. The generation identity shown on the status page is the
SHA-256 of the receipt's bytes. Neither file is signed; both describe one rendering.

`site-inventory.json` lists every other file of the tree with its size and SHA-256, sorted by path bytes.

### A long catalogue

From a package index, a catalogue of more than 250 rows is cut into parts by the beginning of the name. `packages/index.html`
then lists the parts, each with its first name, its last name and its number of rows.

- Names are first divided by their first character. A division with more than 250 rows is divided again by one more
  character, and so on. So a part has at most 250 rows, and an exception only when one single name has more
  architectures and slots than that.
- A name that is as long as the division, `lib` beside `liba` and `libz`, is a part of its own.
- START is the beginning that the names of a part share. It has only characters that a name may have, so it is a safe path
  segment. The parts lie outside `packages/`, where every directory is the name of a package.
- The rows are in the same order as before, each name is in exactly one part, and a part has the same columns.

A part is cut by its names alone, not by its place among the others. A new package therefore changes the part it belongs to
and the list of parts, and no other; numbered pages would all move. When a part grows past 250 rows it is divided, and its
page is replaced by those of the new parts.

## Checking only what is new

A site reads every payload of the repository each time, to be sure of what it links to. In a large repository that is
nearly all the work. `--changed-from N` leaves out what was there before: it compares the list clients are given now with
list N, as `repo verify --changed-from N` does ([Trust](TRUST.md) T27), and refuses what that refuses.

| | read, and held against its length and SHA-256 |
|---|---|
| every page of the index, every manifest, all site data | always |
| the payload and build record of a version that is new, or marked otherwise, since list N | always |
| the payload and build record of any other version | not with `--changed-from` |

What the pages say comes from the first row, so they are the same as without the option. Only the status page differs: it
says that the payloads and build records list N named were not read again.

An older payload that was altered or lost is therefore not seen, and the site links to it. **Use the option only on a
repository that is checked whole every day** ([Publishing](../publish/README.md), `pxg-verify`): that check reads every
payload and finds it. Nothing under `publish/` uses the option. N should be the list the last site was made from. An older
N reads more, and is always safe.

The option needs a list with a package index, and refuses `changed-from N: no-index` otherwise. List N may be without one:
then every version counts as new.

## From one site to the next

`--previous DIR` names a finished site that this command made earlier. The new site is the same, byte for byte, as it
would be without it. What differs is how it gets on the disk:

- Every file is still made. If DIR has a file at the same path with the same bytes, mode 0644 and the same owner, the new
  tree gets a second name for that file (a hard link), and nothing is written. Every other file is written.
- Nothing in DIR is trusted or changed. A file there that was altered, or is a link, is not the same and is not kept.
- The base, the list and the program may be others than those DIR was made with: only the bytes count.
- `kept K of N` says how many files were kept.
- The room that is asked for (`no-space`) is that of the files that are not kept.
- DIR must be on the same disk as the new site. On another one nothing is kept, and everything is written.

A directory without a `site-inventory.json` is not a finished site, and refuses `previous-site`.

Two sites made this way share files. So never change a file of a site in place: make a new site. Either of the two may be
deleted at any time.

Without a package index the option works too, but every page has the time of the check on it. Then only sites with the
same `--now` have pages in common.

## Not here yet

Release bundles and a current-generation pointer, history and retention of earlier generations, server headers and
the deployment switch belong to a later step, as does browser and assistive-technology acceptance.
