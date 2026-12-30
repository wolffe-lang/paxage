# Transactions v1 (local repositories and HTTPS)

This implements the package transaction, ownership and removal design.
Sources: rename(2), fsync(2), flock(2), openat(2), statfs(2), proc(5) and sysfs
documentation, ext4's documented journalling, passwd(5), group(5), shadow(5), and
pacman's and dpkg's documented behaviour. No other package manager's,
archiver's or filesystem's source was read.

## X1 — Roots and privilege

Every root verb takes `--root DIR`, a synthetic root. `/` refuses
`live-root-unsupported` except in two PAX boot phases that PID 1 records on its
runtime volume for the held root: the reserved recovery copy may run `rescue`
during early recovery, and an authenticated maintenance boot may run `init`,
`install`, `remove`, `status`, `verify` and `rescue` on an ordered journalled
root. There `--now` refuses `live-root-clock`. A live database may name a canonical local directory or
exactly `https://pkg.lupp.us/pax/`; any other remote repository refuses
`live-root-repository`. Recovery recognizes the recorded name without opening
the repository, reading trust or requiring a working ordinary client. In
maintenance, a client and recovery copy that are
linked, differ or are not root-owned single files refuse `live-root-pair` (`client-trial` while
a new client is on trial, X14), a
protected path or package action refuses `live-root-policy PATH`, and unsafe
state directories refuse `live-root-state PATH`. The running root, and any root that
carries PAX's update lock, is an installed PAX system: X13's locks and refusals come
before its package state is read. A root is
initialized once (`init`) as *privileged* (euid 0: manifest owners are applied by
handle) or *logical* (any other caller, on a root that caller owns; owners and
FORMAT F5.1's set-ID bits are recorded but never applied, as staging does). The mode is fixed at init; using a root
in the other mode refuses `ownership-mode-mismatch`.

For live HTTPS enrollment use `--repo https://pkg.lupp.us/pax/` with
`--pinned-root /usr/share/paxage/pax.root.json --arch x86_64 --slot default`.
This does not contact the server. The client checks the image file's path,
ownership, mode, full [published fingerprint](TRUST-ANCHOR.md), threshold and
expiry. A wrong file refuses `live-root-anchor`; an expired anchor refuses
`expired-root`. Neither a self-signed replacement nor a URL spelling that would
normalize to the same origin is accepted. The existing local enrollment path is
unchanged. No command here changes a root's repository or resets live trust.

Install uses the system clock and `/etc/ssl/certs/ca-roots.der` on a safe
root-owned path. Both image files must be independent regular files, 0644,
root:root, on the root device. A TLS roots override or a repository or pin
override after enrollment refuses `live-root-repository`. TRUST T12–T16 and
T21 apply. Updated trust and verified cache entries may survive a failed
transfer; neither authorizes a stale fallback. All payloads are fetched before
transaction creation. The client checks the boot phase, matched pair,
journal and update lock (X13) again after transfer. HTTPS plans cannot change the image trust inputs
or network settings. Under `usr/lib/pax/kernel` they may change only the
`pax-kernel` package from one version to another: an operation strictly below
the tree is admitted when the installed and the planned set both hold
`pax-kernel`, the name is that side's `usr/lib/pax/kernel/VERSION` directory or
`usr/lib/pax/kernel/VERSION/pax` file and one of that side's records, it is
owned 0:0 with no set-ID bits and a mode of at most 0755, VERSION is a name
pax-boot can use (1 to 100 ASCII letters, digits and `.+_~-`), and the planned
`pax-kernel` has its kernel file. Anything else there refuses
`live-root-policy PATH`: the tree itself, a first install or a removal of
`pax-kernel`, another package's or another name's record, a link into the tree,
another owner or mode. `upgrade` moves the kernel only to a newer version;
`install pax-kernel=VERSION` may name an older signed one. The boot partition
is PAX's: its boot hook syncs it, and the new kernel boots on trial. Recovery,
status, verify and remove need no
connection. Live `upgrade NAME...` moves each named package, an installed
package's own name, to its newest readable version strictly newer than the
installed one and holds every other package exactly. A plan that needs a held
package to change refuses `live-root-held NAME`. Before that it prints
`R replaces NAME` when a package R of the unheld plan replaces NAME; otherwise
`upgrade all would move NAME too`, only when `upgrade all` would go on at its
plan; otherwise nothing. `upgrade all` moves every package in one generation and
refuses `live-root-held NAME` when its plan would remove or replace an installed
package, first printing `R replaces NAME` when a package R of the plan replaces
it. An explicitly installed package is a request, so no plan replaces it (SOLVER
S1). When a readable package replaces an explicitly installed one, `upgrade all`
solves once more without that request and with no holds; if that plan replaces
it, `upgrade all` refuses the same way, `R replaces NAME` and then
`live-root-held NAME`. A named upgrade with no plan, held or unheld, refuses the
same way when that second solve finds such a replacement, instead of
`unsatisfiable`. A bare `upgrade`, or `all` beside a name, refuses
`live-root-upgrade-usage` (exit 2), and a word that is not an installed
package's own name refuses `not-installed NAME`, both before any request. `all`
is reserved there. Live `autoremove` and `trust reset` remain unavailable.

On the live root, `install` holds every installed package it was not asked to
change: each keeps its version, manifest and reason. A requested name that is
already installed keeps its version unless the request excludes that version
(`install NAME=VERSION` or `install 'NAME<VERSION'`); then it moves to the
newest authenticated version the request allows. New packages enter only as
requested names or as their dependencies. When the request needs a held package
to change, install refuses `live-root-held NAME` (exit 1) before any payload is
fetched and writes no generation; NAME is the first such package by name. An
independent check compares the plan with the installed set before staging and
refuses `internal-plan-error: held NAME` (exit 5) if a plan would change a held
package anyway. A held package that meets a request for a capability can be marked
explicit without changing its version or manifest. Synthetic roots keep C13: install solves every explicit package
together with the request.

## X2 — Qualification

Mutation runs only on a qualified filesystem. On Linux that is ext3 or ext4
(`statfs` type 0xEF53) with an active jbd2 journal for the root's own device: the
device's kernel name comes from `/sys/dev/block/MAJOR:MINOR` (or
`/proc/self/mountinfo`), and `/proc/fs/jbd2/NAME-*` must exist. Plain ext2 (the
same magic, no journal), tmpfs, overlay and every other type refuse
`unqualified-filesystem`, by name, at init and before every transaction. macOS
roots are development roots: accepted, with no durability claim. This exception
is macOS-only. `os_name` describes the running kernel, so a static Linux binary
reports `pax` on PAX; it must not acquire the development exception.

On PAX, a synthetic root on internal ext3 additionally requires a bounded native
report at `/proc/fs/jbd2/NAME-INODE/info`: `state live`, `device NAME MAJOR:MINOR`,
`journal inode INODE, BLOCKS blocks in RUNS runs, data=ordered`, and a sequence/commit
line. Singular `run` and `commit` are required for counts of one. The device name
and numbers must match the candidate root's `st_dev`, and the journal entry must
match that name and inode. Missing, malformed, oversized, non-live, wrong-device
or non-ordered reports refuse `unqualified-filesystem`; the existing ext-family
refusal text is retained. Read-only mounts, plain ext2 and aborted journals have
no live report in PAX. Qualification is checked again at each normal transaction;
I/O or sync failure during a transaction still fails that operation. No result is
cached across remount or failure. This does not enable `/`. A `rescue` of an installed
PAX system that is mounted but not running (X13) needs the same live journal before it
writes.

Linux's existing predicate checks the journal entry, not its mode or abort state;
its power-cut witness below covers ordered mode. PAX's additional parser is
covered by `tools/check-qualification` and the normal unit gate. Actual PAX
transaction and power-cut takes remain required before claiming the Linux X11
witness applies to PAX. Other unsupported operating systems fail closed.

`rescue` takes the persistent lock and checks the recorded recovery state rather
than requalifying the filesystem: recovery must still report actual write/sync
failures after an abort. It does not grant permission to initialize an unsupported
root or to mutate the live `/`.

One filesystem. The root, the state and cache directories and every directory a
plan touches must lie on the root's own device. A filesystem mounted below the root
(another disk, a tmpfs) has its own journal and free space, which the qualification and
the capacity check above never covered, so `init` and every transaction refuse
`cross-filesystem PATH` (exit 1), naming the first component on another device, before
a `transactions/tN` exists or a package file changes. The test is the device
number: a bind mount of the same filesystem is the same device and passes.

Checking just the top of the state and cache trees is not enough. Before
initializing state or writing trust or cache entries, walk the existing parts of
`transactions` (the parent of staging and backups), `generations`, `trust`,
`.part` and `objects/sha256`. A missing child does not excuse an earlier device
change. Any other lookup error stops admission. Before creating a transaction,
repeat these checks and check each destination parent, each directory being
changed and each hard link's source parent. A payload refusal can follow a trust
or cache update, which is outside package rollback. These checks assume an
administrator does not change the mount layout during the operation.

## X3 — The descriptor walk

Every name in the root is reached one component at a time from the held root
handle, each directory opened with `O_DIRECTORY|O_NOFOLLOW`. A link or
non-directory at any level refuses `path-race PATH`. Files are created by
`openat(O_CREAT|O_EXCL|O_NOFOLLOW)` in the held parent; modes and owners are set
on the open handle (`fchmod`, `fchown`) before the file has its name. wolf 0.2.38
has no `renameat`, `readlinkat` or `fchownat` (wolf-lang#1084). Those three
operations run with the working directory pinned: one-component `chdir` steps from
the root, each step's `.` checked by device and inode against the held handle,
then a one-component name. paxage is single-threaded, so pinning the
process-wide working directory is sound.

## X4 — The database

`ROOT/var/lib/paxage/` (0700, one filesystem with the root):

- `lock`: the persistent lock inode, made once by init, never unlinked or
  recreated, no PID inside. Each writer, and `verify`, opens it with `O_NOFOLLOW` and
  takes an exclusive non-blocking `flock`. On a root with PAX's update lock (X13)
  `status` takes it too, and `status` and `verify` share it. Contention exits 7
  `locked`; a lock that cannot be taken for another reason exits 1. The lock dies with
  its holder however the holder ends. A missing lock refuses `lock-missing`; a link
  or non-file refuses `lock-inode`.
- `current`: the commit decision, F2 `current { schema, features, generation,
  database, transaction }`. `database` is the SHA-256 of that generation's
  `db.pxg`.
- `generations/<N>/db.pxg`: an immutable F2 `database` record, holding:
  - arch, slot, repository and ownership mode;
  - the installed packages, each with its reason (explicit or dependency) and the
    SHA-256 of its manifest;
  - config baselines;
  - residuals and owned `.paxage-new` proposals;
  - declared accounts, action-created directories and pending actions.

  `generations/<N>/manifests/<sha256>` holds each installed manifest's exact
  bytes. The ownership index is derived from those manifests and never stored.

  This client also reads a second form of `db.pxg`, for a record that is too large for one
  document (F2). It does not write it yet. The rows are then in files of their own,
  `generations/<N>/parts/<sha256>`:

  ```text
  database { schema: 2, features: [], generation, transaction, arch, slot, repository, ownership,
             parts: N, rows: M, first: piece { sha256, length } }
  pieces   { schema: 2, features: [], parts: [part { kind, sha256, length, rows }, ...],
             next: [] or [piece { sha256, length }] }
  part     { schema: 2, features: [], kind, rows: [...] }
  ```

  `kind` is the name of the list the rows belong to, and the rows are those of the first
  form. Each piece names some of the parts and then the next piece, so the list of parts
  has no largest size. Every file is one literal document within the bounds of F2. Its
  length and SHA-256 are checked before it is parsed, and `current` binds them all
  through `db.pxg`. Memory holds one piece, one part and the rows read so far. How the
  rows are cut into parts and pieces makes no difference to a reader.

  A record in parts that is not whole refuses `database-invalid` with one of these words:

  | Word | Meaning |
  |---|---|
  | `parts-missing` | a file is not there, is empty or cannot be read |
  | `parts-hash` | a file is not the one that was named, or the name is not a SHA-256 |
  | `parts-length` | a stated length is 0 or above 1 MiB; the file is not read |
  | `parts-document` | a file is not a literal document |
  | `parts-kind` | a part belongs to another list than was said, or to none |
  | `parts-rows` | a part does not have the stated number of rows |
  | `parts-empty` | a piece names no parts, or a part has no rows |
  | `parts-more`, `parts-fewer` | the chain has more or fewer parts or rows than `db.pxg` says |

  The words for a wrong field, row or schema are those of the first form.

  `self-test` says `reads database 2` for this form. On a system whose current record is in parts, a client that does
  not say so is not taken in (X14).

  On an installed system `generations/<N>/parts` must be a directory of root that nobody else may write to, on the root's
  own disk, like every other directory of the state. This is looked at before a part is read. Otherwise the command refuses
  `live-root-state PATH: WHY` and writes nothing: `it is missing, a link or no directory`, `it is on another disk`,
  `it is not owned by root`, or `its group or others may write to it`. `rescue` also reads earlier generations, for a
  kernel that went away. Such a record is then not read, and `rescue` adds the refusal in brackets to its line: to
  `kernel-not-kept: ... generation M cannot be read` or to `kernel not reconciled: no-earlier-manifest`. It still finishes,
  because the installed state itself is sound.
- `transactions/t<N>/`: the one in-flight transaction to generation N. It holds
  `intent`, `backup/<i>` and `stage/<package>/`.
- `kernel-reserve/<sha256>.payload`: the reserve of the outgoing kernel package,
  named by its manifest's SHA-256 (X5 step 8). One is kept: the kernel package
  replaced most recently. It costs one kernel file and about 4 KiB of headers.
- `trust/`: the trust generations. They are monotonic and outside package
  rollback.

`ROOT/var/cache/paxage/` is the hash-bound trust cache. Generation numbers and
transaction ids are deterministic, so two identical runs write identical bytes.

## X5 — The transaction

Planning is read-only. Any refusal leaves zero writes. The durable steps follow,
in order, each followed by its named hook (X8):

1. **stage**: `t<N>/` is made. Each new or changed package is fetched through
   the verified trust cache and staged by `stage` into `t<N>/stage/<name>`,
   with euid 0 allowed only there.
2. **backup:<i>**: an exact copy of every regular file the plan replaces or
   deletes, checked against the planned digest and fsynced. The backup directory
   is then fsynced.
3. **intent-written**, **intent**: `t<N>/intent.tmp` is written and fsynced, then
   renamed to `intent`, and both directories are fsynced. The intent is one
   tab-separated line per operation (index, action, path, the old and new
   identities, backup flag), ending with `end <sha256 of every preceding byte>`.
4. **apply:<i>:walk**, **:temp**, **:renamed**, **apply:<i>**: one hook set per
   operation, in order. Operations run:
   - mkdir shallowest-first, then directory metadata changes;
   - file and symlink puts: a same-directory temporary `.paxage-t<N>-<i>`,
     content checked against the planned SHA-256, owner then mode by handle
     (the file's owner first, so a set-ID bit is never on a file that is not yet root's;
     a logical root applies the mode without set-ID bits), fsync, rename over the
     name (X3), fsync of the parent;
   - hard links, as a temporary link renamed into place;
   - deletes, then rmdirs deepest-first.

   Before each operation the live name must still be the planned old identity
   (`live-changed`).
5. **validate**: every operation's path is its new identity, with hard links
   sharing their source's inode, and every declared account is consistent across
   passwd and group.
6. **generation**: `generations/<N>/` with its manifests and `db.pxg`, all
   fsynced.
7. **commit-written**, **commit-renamed**, **commit**: `current.t<N>` is written
   and fsynced, renamed over `current`, and the directory is fsynced. `current`
   naming t<N> is the commit decision; no other record contradicts it.
8. **cleanup:reserve**, **cleanup:reserve-prune**: when the transaction deletes
   the old `pax-kernel`'s kernel file, that package is packed from its manifest
   records and the file's backup into `kernel-reserve/` (written to a temporary,
   fsynced, renamed, the directory fsynced), byte for byte the same every time,
   and any other reserve is removed. The backup is the only other copy of the
   old kernel after the commit, so it never goes before the reserve is durable;
   a crash at either hook leaves the transaction for rescue to finish.
   The backup is found by the length and SHA-256 the old package's manifest gives
   the kernel file, not by its number. So the kernel is also kept when `intent`
   cannot be read: then the two generations say whether `pax-kernel` changed, and
   its old kernel file must be gone from the root. When it cannot be kept, because no
   backup has that file, or the previous generation cannot be read or does not list
   `pax-kernel` although `intent` says that its file went away, the cleanup goes on
   to its end, since the new generation is complete and stopping would help nobody. An
   older reserve stays. The verb then says so (X6, exit 10).
   **cleanup:backup**, **:stage**, **:intent**, **:dir**, **done**: `t<N>/` is
   removed through handles, deepest first, with each directory fsynced.

On an error before the commit, the verb undoes in-process (X6's undo) and exits 1
with `rolled back`. If the undo refuses, it says `rollback refused` and leaves
the transaction for `rescue`. An error after the commit leaves cleanup to
`rescue`.

## X6 — Recovery and the rescue entry

While `transactions/` holds anything, `install`, `remove`, `upgrade`,
`autoremove` and `verify` exit 8 `recovery-needed`. `status` reports it
read-only and exits 1. A `transactions/` that cannot be read (opened or listed) is never read as
empty: every verb above, and `status`, refuses `pending-unreadable PATH` (exit 1),
and `rescue` refuses it with exit 9; only a `transactions/` that is absent counts as
nothing pending. A name in it that is not UTF-8 counts as pending work, and `rescue`
refuses it. `verify` looks for pending work under the lock: it exits 7 while a writer
runs and 8 after one was cut. Only `rescue` acts:

- Nothing pending: `rescue: nothing to do`, zero writes, exit 0, unless PAX
  rolled back a failed trial of the installed kernel (below).
- `current` names t<N>: finish (X5 step 8), `rescue: finished t<N>`.
- t<N> without `intent`: nothing live was touched. `rescue: discarded t<N>`
  removes it, with any uncommitted generation and commit temporary.
- t<N> with a valid intent: undo. Undo first checks every backup's digest
  (`rescue-missing-backup`) and classifies every operation's live identity as old
  or new. Anything else refuses `rescue-unknown-state PATH`, with zero writes.
  Then, in reverse order:
  - it removes every temporary of the operation;
  - restores each new identity to its old one (from its backup, a recorded link
    target, recorded directory metadata, or by removal);
  - relinks hard links to their restored sources;
  - verifies every path is old again;
  - removes the intent first, with t<N> fsynced (`rescue:cleanup:intent`), so a
    power cut from here on leaves a t<N> without an intent, which rescue
    discards;
  - removes the uncommitted generation, `current.t<N>` and t<N>.

  It prints `rescue: undone t<N>`.

With nothing pending, rescue reconciles a failed kernel trial. It reads, and
never writes, pax-boot's record `var/lib/pax-boot/state` (only version 1:
another first line declines `state-version`, a v1 record without its 13
declared lines in order declines `state-malformed`) and the running kernel's
measured digest, the `kernel-sha256` line of `proc/pax-boot` under the root.
It acts only on a completed rollback of the installed kernel: no trial and no
pending menu, no `var/lib/pax-boot/attempts`, `failed` naming the installed
kernel file's digest, and a `default` that is another kernel with a name
pax-boot can use. When that default is the measured running kernel, the latest
earlier generation's `pax-kernel` with that kernel file is staged from the
reserve and checked against that manifest, then installed with the reason the
kernel package has now, every other package unchanged, as one transaction:

    rescue: reconciled pax-kernel V to V' at generation N: PAX rolled back the kernel trial (/var/log/pax-boot.log)

Otherwise, with nothing changed, it prints one line and exits 0, so the boot
continues on the running kernel:

    rescue: kernel not reconciled: REASON; at the maintenance prompt run: install pax-kernel=V'

REASON is `kernel-unmeasured`, `running-not-default`, `no-earlier-manifest`,
`no-reserve`, `reserve-digest` (a reserve that does not stage to its manifest,
before anything is written) or `transaction ERROR`, a transaction that failed and
was rolled back whole. An unread record names no
command (`rescue: kernel not reconciled: state-version`) and is printed only
when the measured running kernel is not the installed one. `confirmed` is not
consulted. A kernel package replaced before the reserve existed has none.

A replaced kernel that could not be kept is named once, on stderr, by whichever command
finished the transaction, after its own success line:

    paxage: kernel-not-kept: pax-kernel V, replaced by generation N, was not kept: REASON

REASON is `no backup has its kernel file`, `generation M cannot be read` or `its manifest
in generation M cannot be read`. If neither generation M nor the record can be read, it
cannot be known whether a kernel was replaced, and the line says that. The transaction is
finished and the root is whole; only a failed trial of the new kernel can no longer be
answered from the reserve. The exit is 10, neither success nor a refusal, so a script
does not take it for either. There is one exception: `rescue` on `/` while PAX starts exits 0
with the same line, because PAX's PID 1 takes every other exit for a blocked recovery
and does not start the system.

On a root with PAX's update lock (X13), `rescue` prints the line before it adds a missing
record of package set-up. If that last step refuses, its exit 1 stands.

Rescue exits 0 after work of its own only once nothing is left to recover. Still
under the lock, it reads `transactions/` again and checks that `current` names
the complete generation the work ended at. If the reconciliation's transaction
is still there (its rollback was refused, or it committed and could not finish),
rescue prints no advice, leaves the evidence and exits 9, which keeps a boot at
the rescue prompt:

    paxage: recovery-needed: t<N> pending; kernel not reconciled: transaction ERROR

A `transactions/` it cannot read gives `pending-unreadable PATH` in the same
place, and a pointer or generation that does not verify gives
`rescue-ambiguous-generation`. A later rescue finishes or undoes the transaction
once the cause is gone.

Rescue's own steps have hooks (`rescue:undo:<i>`, `rescue:relink:<i>`,
`rescue:generation`, `rescue:cleanup:*`) and tolerate a crash at any of them. A
malformed intent refuses `rescue-malformed-intent`. A `current` or generation
that does not verify refuses `rescue-ambiguous-generation`. A swapped ancestor
refuses `rescue-unknown-state`. Every refusal exits 9 and is repeatable once the
operator restores the named path.

`tools/check-pending-io` runs the shipped executable in a disposable Linux
VM. For each verb, including `trust reset`, it traces a control to locate the
first `openat` of `transactions` and, separately, its first `getdents64`.
On a root with an unprepared transaction it requires exactly one injected
EIO at the selected call. It checks the decoded descriptor path and the
directory's held device and inode. It compares the tree before and after,
including the pending sentinel, database, manifests, trust and cache.
Without a fault, rescue must discard the unprepared transaction once and
then report nothing pending. The same idle result is required when the
transaction directory is absent. `--historical` runs only the rescue pair
and controls for comparison with an older client.

## X7 — Actions

A package names compiled registry entries (`src/registry`), never ids or paths:

- `account`: a passwd line `name:x:uid:gid:gecos:home:shell` and a group line
  `name:x:gid:`. A shadow line `name:!:::::::` is added only where `etc/shadow`
  exists. These are whole-file replacements with backups inside the plan.
  - A name present with other ids refuses `account-conflict`.
  - An id used by another name refuses `account-id-conflict`.
  - An identical existing account is adopted.
  - Accounts are never deleted. They stay recorded after their package leaves.
  - A plan that places a package's file at `etc/passwd`, `etc/group` or
    `etc/shadow` and also changes that file for an account refuses
    `account-file-planned PATH` before staging. A package that ships these texts
    installs in a transaction of its own, before the packages that name accounts.
    The accounts then append to its text, and a later version with a new text is
    written beside the live file as a proposal (X9), never over it.
- `directory`: an owned directory with the registry's mode and owner. Missing
  ancestors are made 0755 by root and owned with it. On removal it goes only when
  empty.
- `cache`: recorded as pending in the next generation and never executed.

The registry's entries for PAX:

| Kind | Name | Entry |
|---|---|---|
| account | `root` | `root:x:0:0:root:/:/bin/pelt`, group `root:x:0:` |
| account | `lobo` | `lobo:x:990:990:lobo:/srv/lobo:/bin/false`, group `lobo:x:990:` |
| account | `burrowd` | `burrowd:x:989:989:burrowd:/nonexistent:/bin/false`, group `burrowd:x:989:` |
| directory | `var-log` | `var/log`, 0755, owner 0, group 0 |
| directory | `var-run` | `var/run`, 0755, owner 0, group 0 |

`root` and `lobo` are byte-equal to PAX's base passwd and group texts, so a root
holding them adopts both. Id 1000 is the first user an installer makes and is
never allocated here. The `test-daemon`, `test-spool` and `test-index` entries
exist for the transaction tests.

## X8 — Failpoints

The shipped `paxage` passes an inert hook set. The test-only `paxage-failpoint`
(built beside it, never installed) reads `PAXAGE_FAILPOINT`:

- `trace` prints `FAILPOINT <name> [detail]` for every hook passed.
- `NAME:crash` ends the process by a runtime trap at NAME (exit 134, no
  unwinding).
- `NAME:eio` and `NAME:enospc` fail the step at NAME with `io` or `no-space`.
- `NAME:pause` prints `PAUSED NAME` and waits on `PAXAGE_FAILPOINT_FIFO`. The
  word `crash` there traps.
- `looked` and `read` are two more points to stop at: after the first look at a root's
  lock files, and under the last lock before any state is read. They are not
  transitions, so a trace does not list them.
- `mark` writes one 512-byte record, `MARK <name> [detail]`, at offset 0 of
  `PAXAGE_FAILPOINT_MARK` at every hook. It fsyncs the record and prints it on
  stderr. On a block device served by the power-cut recorder (X11), each record
  is logged in order with the data writes.

## X9 — Ownership, configuration and removal

- **Conflicts.** A non-directory path owned by another package that stays
  refuses `file-conflict PATH owner=NAME`. An existing unowned non-directory
  refuses `unowned-collision PATH`. A directory that already exists with metadata
  other than the package's (mode, owner or group) refuses `directory-conflict PATH`,
  whether another package owns it or none does; a directory the same package
  owned before is changed to the new metadata by an upgrade. There is no
  overwrite option.
- **The client's directory.** Only the package `pxg` may own `usr/lib/paxage` or anything
  below it: the client is to take its own next version from there. An install or upgrade
  whose result holds another package with such a path refuses `client-path PATH` (exit 1)
  before it prints or writes anything. Removing such a package stays possible.
- **Configs.** Each `configs` path keeps a baseline B (the packaged digest).
  Upgrade compares the live digest L with B and the new packaged digest N:
  - L absent: the file stays absent;
  - L == B: N is installed;
  - N == B, or L == N: L is kept;
  - otherwise L is kept and `PATH.paxage-new` = N is written as an owned
    proposal. An unowned file of that name refuses `proposal-exists`.
- **Removal.** Remove deletes owned paths whose live identity is the recorded one.
  A modified file, config or not, stays as a recorded residual. A directory goes
  when empty and no remaining package owns it. `--purge` deletes the named
  packages' residual configs, printing `purge PATH`. Removing a package another
  one requires refuses `required-by`.
- **Essential packages.** `pax-base`, the base meta-package, is on a list
  compiled into paxage, and no transaction takes it away. A plan that would
  remove it refuses `essential pax-base` (exit 1) before it prints anything or
  writes anything: `remove`, with `--purge` or `--dry-run` too, and an install or
  upgrade that would replace it. `autoremove` counts it among the packages it
  keeps, with everything it requires, so it never offers it as an orphan. An
  upgrade to a newer `pax-base` is unaffected.
- **Upgrade.** Upgrade replaces a modified non-config owned file; its preimage is
  backed up until the commit.
- **Reasons and orphans.** The first selected package meeting each command-line
  request is explicit, including a provider; the rest of the closure is dependency.
  `autoremove` previews the packages unreachable from explicit and
  essential ones over required edges (provides included). `--yes` removes them,
  cycles included, in one generation.
- **Whole-snapshot upgrade.** `upgrade` resolves every explicit package against
  the trusted targets.

## X10 — The check

`tools/check-transactions` digests a root: every entry's path, type, mode, owner
(logical roots omit it), length, content SHA-256 or link target, and hardlink
class. Times are excluded, and so are `var/lib/paxage/trust/` and the cache.

For every hook a trace passes in install, upgrade and remove, the run is cut
there and `rescue` runs twice. It passes when:

- both rescues exit 0 and give identical digests;
- the second prints `nothing to do`;
- the digest equals the untouched root's before `commit-renamed` and the
  completed run's from it on.

The same check covers:

- every rescue hook, with the crash inside rescue;
- injected EIO and ENOSPC;
- ancestor swaps at each walk and temp step;
- concurrent writers and lock-owner death.

A failed write or sync names the host's reason when an operator can act on it:
`write PATH: no-space`, `sync PATH: io`, `backup-write <i>: no-space`, and
`restore-write PATH: no-space` from an undo. The injected rows name the same
words.

## X11 — The power-cut witness

`tools/check-powercut --vm` runs on Linux with KVM and the staged Ubuntu 24.04
guest. It cuts the power at every durable step and checks what the disk holds.

- **The recorder.** `tools/nbd-recorder` is written from the NBD protocol
  specification. The guest's data disk is its export, and the mark device is a
  second export. Every request on both is logged in arrival order: each write's
  offset, length and bytes, each flush, and the FUA flag.
- **Crash states.** For a cut at a log position, `tools/powercut-synth` keeps:
  - every write a flush before the cut covers, and every FUA write;
  - a chosen subset of the rest, each write whole or torn after a whole number
    of 512-byte sectors.

  The marks split each scenario into one window per step. Each window yields
  these states:
  - `before`: the durable state at the previous mark;
  - `after`: the durable state at this step's mark;
  - `after-all`: everything the step wrote;
  - `flushes`: the state at each flush inside the window;
  - `subsets`: four seeded subsets of one epoch's unflushed writes.
- **Scenarios.** Each runs on ext4 and on ext3, both mounted
  `data=ordered,noauto_da_alloc`:
  - install, upgrade and remove;
  - a rescue that undoes a crashed remove;
  - a rescue that finishes a committed upgrade;
  - two writers, cut while the lock holder holds the lock.
- **The check.** The guest rebuilds every state on a loop device, which replays
  the journal. It then runs `rescue` twice, remounts, and runs `e2fsck -fn`. A
  state passes when:
  - both rescues exit 0 and the second says `nothing to do`;
  - the three digests agree;
  - `verify` passes;
  - no transaction or temporary remains;
  - fsck is clean;
  - the digest is the old one in every window through `commit-written`, the new
    one from `commit`'s own state on, and either in between.
- **EIO.** The recorder fails the first write, then in a separate run the first
  flush, after the mark that precedes `backup:0`, `intent-written`,
  `apply:0:temp`, `generation` or `commit-written` in an upgrade, and
  `rescue:undo:0` in a rescue. The verb must exit nonzero, naming the error. The
  disk, preened as a boot would, must recover to the old tree twice.
- **ENOSPC.** A 32 MiB disk is filled while the upgrade pauses at `backup:0`,
  `apply:0:temp` or `generation`. The upgrade must exit 1 naming `no-space`. With
  the filler gone, rescue twice must give the old tree. The capacity check
  refuses a nearly full disk before any write.
- **Qualification.** ext2, and ext4 without a journal, refuse
  `unqualified-filesystem`.
- **The matrix.** `tools/check-transactions --all` runs as root in the guest on
  each filesystem.

## X12 — Unowned paths

`verify --root DIR --unowned` walks the whole root after the drift check and
reports every path nothing accounts for. A path is fine when one of these holds:

- **Recorded.** A record of the current generation names it: a file, directory,
  link or config of an installed package, a directory an action made (with the
  ancestors it made), a proposal, or a residual. While the generation records an
  account, `etc/passwd` and `etc/group` are recorded too, since an account action
  rewrites them whole (X7).
- **paxage's own.** `var/lib/paxage` and `var/cache/paxage`, and everything below
  them. This rule is built in and does not depend on the list.
- **The update lock's.** On a root with PAX's update lock (X13), `var/lib/pax-update` with
  its `lock` and `target`, `etc/pax-install/target-lock`, and
  `etc/pax-install/package-state` while it is valid. Another name beside them is judged
  like any other.
- **Implied.** It is a directory above a recorded path, above paxage's own, or
  above what an allow-list pattern matches. A file at such a name is not.
- **Allowed.** A pattern of the allow-list matches it.

Anything else is unowned. The ownership mode plays no part, so a logical root
and a privileged one give the same answer for the same tree.

**The allow-list** is `usr/share/pax/unowned-allowed`. It counts only when an
installed package records it as a regular file and the live file is that record.
A list that is absent, recorded by no package, or drifted is ignored, and
`verify` says so first with `unowned-allowed-ignored` and the reason: `absent`,
`unrecorded` or `drifted`. Only recorded paths and paxage's own are then fine,
so a missing list makes the check stricter, never weaker. The grammar:

- ASCII text: bytes 0x20 to 0x7E and newlines. At most 65,536 bytes, 1,024
  patterns and 4,096 bytes a line. Blank lines and lines that start with `#` are
  ignored.
- A pattern starts with `/` and names components separated by `/`. A component
  is never empty, `.` or `..`, and holds none of `\`, `?`, `[` and `]`, which are
  reserved. A pattern has no leading or trailing space.
- A pattern without `*` matches that path only: `/tmp` does not cover `/tmp/x`.
- `*` matches any run of bytes inside one component, including none: `/.*`
  covers the top-level dotfiles, `/etc/burrowd/ssh_host_*` the host keys.
- `**`, only as a whole last component after at least one other, matches every
  path strictly below what comes before it. `/**` alone is refused.

A list that breaks a rule refuses `unowned-allowed-invalid`, followed by
`line N:` and the reason: `relative`, `component`, `reserved`, `double-star`,
`everything`, `space`, `byte`, `length`, `count` or `size`.

**The walk** reaches every name one component at a time from the held root
handle (X3). Directory names are read as bytes, so a name that is not UTF-8 is
seen too; no record can name such a name, and the walk never enters it. A link
is judged by its own name and never followed. A directory on another device than
the root is judged and never entered. The walk enters the directories that are
recorded, implied, or allowed by a pattern without a final `**`, since what lies
below those is judged on its own. An unowned directory is reported once,
without its contents, and a directory that a final `**` covers is not entered
at all. The walk refuses `unowned-depth` with the path rather than enter a
directory 256 components deep, `unowned-limit` past 65,536 unowned paths,
`walk-denied PATH` for a directory it must enter but cannot read, and
`path-race PATH` when a directory changes identity while it is opened.

**The output.** After any `drift` lines, `verify` prints `unowned PATH` on stderr
for each unowned path, root-relative and in byte order. Printable ASCII stays as
it is, a backslash is doubled, and every other byte is written `\xHH`, so a name
with a newline or a control prints on one line and cannot pass for another. The
counts follow, `verify: N drifted paths` and `verify: M unowned paths`, each only
when nonzero, and the exit is 1. With nothing to report it prints `verify ok`
and exits 0. Every refusal also exits 1. `verify` without `--unowned` is
unchanged.

## X13 — Installed PAX systems and their update lock

PAX's boot-partition tool, its image updater and its installer change the same disk as
paxage. They and paxage take one lock, `var/lib/pax-update/lock`. Beside it,
`var/lib/pax-update/target` names the partition the lock belongs to, and
`etc/pax-install/target-lock` is a copy of that. PAX makes these files. paxage only reads
them: it never creates, changes, repairs or removes one.

**What counts.** The running PAX root is an installed system, with or without the lock
files. Any other root is one when a single one of the lock's names, or the record of
package set-up (below), exists on it. A root without any trace of them that is not running
is an ordinary root and works as the sections above say.

**The order.** Each lock is tried once. None is waited for, or given up and taken again
in another kind. `status` and `verify` share the first two; every other command has them
alone.

1. **The root directory itself**, when the root is mounted below a running system or in
   PAX's rescue or installer session, and for `init` on any root that is not running. It
   stands in for the lock on a disk that has none yet. The running root's own directory is
   never taken.
2. **The update lock**, when the root has one.
3. **The disk.** The lock must name the partition that really is mounted there (below).
4. On the running root, the disk's journal and paxage's two copies (X1). A boot or image
   update may replace them, and it holds the update lock while it does.
5. **paxage's own lock** (X4).

Then paxage looks at every name that decided the kind of root once more, and refuses
`target-lock-changed` if anything differs. It looks again, at the disk too, before the
first change to packages or state.

**What works where.** On an installed system that is mounted but not running, only
`status`, `verify` and `rescue` work; any other command, and an option that is not for
such a system, refuses `offline-target`. A root with the lock's files needs the root user:
`needs-root`.

**The disk.** The mounted volume must be the second partition of its disk, mounted as a
whole, with the size the kernel reports for it. Both copies of the partition table must
be sound and agree. A damaged copy is named, and the other is never used in its place. A
disk that was made larger afterwards is accepted. The partition's id must be the one the
lock names.

**The refusals.** 7 means only that another program holds a lock now.

| Words | Exit | Meaning |
|---|---|---|
| `locked: root claim` | 7 | another program holds the root directory: one of PAX's tools or another paxage |
| `locked: target lock` | 7 | another program holds the update lock |
| `locked: another paxage holds` | 7 | another paxage holds this root's own lock |
| `lock-io`, `lock-unsupported` | 1 | the root directory or paxage's own lock cannot be taken, and nobody is known to hold it |
| `target-lock-io`, `target-lock-unsupported` | 1 | the same for the update lock |
| `target-lock-incomplete` | 1 | giving this system its lock was cut short |
| `target-lock-malformed` | 1 | the lock files are damaged or disagree, or they are lost while the record of package set-up is there |
| `target-lock-version` | 1 | the lock files are of a version this paxage does not know |
| `target-lock-unreadable` | 1 | one of the names cannot be looked at |
| `target-lock-foreign` | 1 | the lock names another partition: this is a copy of another system |
| `target-lock-changed` | 1 | the root, its lock or its disk changed while the command ran |
| `target-disk-unproven` | 1 | the disk could not be proved; the reason follows |
| `mount-table-cut` | 1 | the kernel's mount table does not fit its page, so it proves nothing |
| `offline-target` | 1 | this command or option is not for a system that is mounted but not running |
| `needs-root` | 1 | the root has the lock's files, and the caller is not the root user |
| `state-lost` | 1 | the package database is gone, but something shows that there was one |
| `package-state-invalid` | 1 | the record of package set-up is damaged |
| `reserved-path` | 1 | a package or an option names one of the lock's paths |

**The record of package set-up.** On a root with the lock, `init` writes
`etc/pax-install/package-state` once the new state is published, and `rescue` writes it
when it is missing and nothing is left to recover. If `rescue` cannot write it, it warns
`package-state-missing` and its exit does not change. The record is two fixed lines in a regular
file, 0644, root:root, one link. It is written to `package-state.new`, synced and renamed.

- **Without `var/lib/paxage`**, the record, its `.new` name, an object in the package
  cache or a packaged kernel shows that the database was lost. Every command refuses
  `state-lost`, `init` included, so that no empty database is built over a full system.
- **A damaged record beside a whole database** is never repaired or replaced here.
  `rescue` finishes work that was begun, starts no kernel reconciliation, prints
  `warning: package-state-invalid` and exits 0, so that the machine starts. `status`
  prints the same warning and exits 1. `verify` and every command that changes packages refuse. A
  record that cannot be opened or read is damaged.

**Not supported yet: a PAX whose base is made of packages.** The base of the systems PAX
ships comes with the image and belongs to no package. paxage protects these paths of it:

- the boot loader's files in `usr/lib/limine`, and the kernel modules;
- `bin/init`, `bin/login`, `bin/passwd`, `bin/su` and `bin/sudo`;
- the account, sudo, login and mount settings in `etc`;
- PAX's tools and settings for installing, starting and updating;
- paxage's own two copies.

If an installed package owns one of them, paxage does not work on that system once it runs or
carries the update lock. The same holds for a package with a set-ID file or a package action.
Every command that reads the packages refuses `live-root-policy` with the path, or with the
package's name and `actions`, and exits 1. `rescue` names it in `rescue-ambiguous-generation` and
exits 9, so the system stops at the rescue prompt when it starts. Nothing is written. Mounted
and without the lock, such a system works as an ordinary root. Do not give it the lock.

**Reserved paths.** On any kind of root, a package that holds
`etc/pax-install/target-lock`, `etc/pax-install/package-state`, `var/lib/pax-update` or a
`.new` name of one of them, or a path below, refuses `reserved-path PATH` before anything
is written. So does a command whose `--root`, `--state`, `--keys`, `--cache`, `--repo`,
`--stage`, `--out` or `--into`, or whose `pack` output, is such a path, at any depth of any
tree, with links followed.

A paxage from before this section knows only its own lock. It keeps out other paxage
processes, but not PAX's tools.

## X14 — The client's own replacement

The package `pxg` owns one ordinary file, `usr/lib/paxage/pxg`. No package owns the client itself, `bin/pxg`, or the
recovery copy, `usr/lib/pax-recovery/pxg`: X1's protected paths are the same for `pxg` as for every package. After an
`install` or `upgrade` has done its own work, the client may copy that file over `bin/pxg`. It does so only when all of
this holds:

- the root is the running system, at the maintenance prompt, and is enrolled with `https://pkg.lupp.us/pax/`;
- the command brought a new `pxg` package, or named `pxg`;
- the package's client is newer than the accepted one. An older one stays a package, and the command says so, unless it
  was asked for by its version: `install pxg=VERSION`. The same goes for one that failed its trial before;
- the file has the length and SHA-256 that the installed package's manifest records, and is root's, 0755, with one link;
- it passes its own `self-test` ([CLI](CLI.md) C18) as the release its package names, and reads every format in use here.

**The record,** `var/lib/paxage/client`, is five lines, root's, 0600, one link. It is written beside itself, synced and renamed.

    paxage-client 1
    active VERSION SHA256
    trial VERSION SHA256 | trial -
    attempt 0 | attempt 1
    failed VERSION SHA256 REASON | failed -

**The order.** Each step is synced before the next, and a cut leaves both copies whole:

1. a copy of the new client beside the old one, `bin/.pxg-next`, hashed while it is written;
2. the record, with the new client on trial;
3. a second name for the outgoing client, `var/lib/paxage/client.outgoing`. PAX does not list a file that is removed while it
   runs, so without this a power cut would lose its space. The next `rescue` removes it;
4. another look: the lock, the disk, the phase, both copies, the package's file, the new copy and the record;
5. **one rename over `bin/pxg`**, and a sync of `bin`.

Before step 5 every error takes back what was made. After it the command prints

    client: V is on trial, and U stays as the recovery copy. To finish: exit, then retry, or restart

and ends. The recovery copy is not touched. While a client is on trial, `init`, `install`, `upgrade` and `remove` refuse
`client-trial` (exit 1), so the recovery copy never meets what a newer client wrote. `status`, `verify` and `rescue` work.

If the client is not put in place although it was to be, the package stays installed, the client stays as it was, and the exit
is 11 with the reason:

| Refusal | Means |
|---|---|
| `client-file` | the package's file is not what its manifest records |
| `client-self-test` | the new client did not start, failed its self-test, is another release, or does not read a format in use here |
| `client-no-trial` | the new client is from before the self-test and cannot be tried |
| `client-record` | the two copies and the record do not fit together |
| `client-not-placed` | a step failed, or something moved before the last one |

**The trial.** At the next start, or after `exit` and `retry` at the maintenance prompt, PAX runs the recovery copy, which is
still the old client. After it has recovered whatever else was open, it writes `attempt 1`, lets go of the locks and runs
`/bin/pxg trial --root /`. The new client then does everything that `rescue` needs, short of writing: PAX's phase, the lock, the
proof of the disk, the journal, the current generation and each installed manifest. It has 60 seconds. PAX's init stops the whole
recovery after 300, so a client that hangs has to be stopped well before.

- **It ends with 0:** the recovery copy takes the locks again, looks at both copies and the record again, and replaces itself with
  the new client, by a whole copy and one rename. It says `client: V passed its trial and is the recovery copy too`.
  When the disk has no room for that copy, the part that was made is removed and the trial is written down as not begun, so the
  next start tries again.
- **It ends in any other way,** or not at all: the recovery copy puts itself back as `bin/pxg`, writes down why, and says
  `client: V failed its trial (REASON); U is back`. The package stays installed. The same client is not tried again unless it is
  asked for by its version.

**A failed trial never keeps the system from starting.** `rescue` exits as it would have without it. There are two exceptions: a
client that could not be stopped exits 9, `client-trial`, because two programs may never write at once; and a lock that somebody else
took meanwhile exits 7. A trial that was begun and left no result, after a power cut, counts as failed at the next start.

What a start finds, and does:

| `bin/pxg` | Recovery copy | Record | Then |
|---|---|---|---|
| accepted | accepted | nothing open | nothing |
| accepted | accepted | on trial, attempt 0 | the replacement was cut before the rename: it is forgotten |
| new | accepted | on trial, attempt 0 | the trial |
| new | accepted | on trial, attempt 1 | the trial left no result: the old client is put back |
| accepted | accepted | on trial, attempt 1 | it was put back, and that is written down |
| new | new | on trial, attempt 1 | it was followed, and that is written down |
| one program, not named in the record | the same | any | replaced by hand or by an image: it becomes the accepted one |
| missing, damaged, or not named in the record | accepted | any | the recovery copy puts itself there and says so |
| anything else | | | `client-unpaired`: a warning, and nothing is changed |

**A damaged client is repaired, a damaged recovery copy is not.** The recovery copy only takes the client's place when its own hash
is the accepted one. So a client that was replaced by hand is put back too, once there is a record. To set one by hand, write the
same file over both copies: the next start then takes it as the accepted one. When the recovery copy itself is damaged, nothing here
helps: PAX does not start without it, or starts it as it is.

**Going back.** `install pxg=VERSION` goes to an older client through the same self-test and the same trial, and the next start
follows it. Its package must be one whose client has a trial and reads everything the system uses.

Without a record nothing of this happens. A disk that is mounted and not running is judged by the digests alone; none of its
programs is ever started, and an open trial waits for that system's own start.

A record that a later client wrote refuses changes with `client-record-version` (exit 1): only that client may judge it.

**What the client runs.** Only the module `start` starts, waits for or stops another program, and only these two:
`/usr/lib/paxage/pxg self-test --expect RELEASE` and `/bin/pxg trial --root /`. The paths and the arguments are fixed. There is
no shell, no search path, an empty environment and an empty input. No package, repository, option or setting names a program or an argument.

**The helper.** When a program is to get descriptors of its own, as the new client does, wolf's runtime starts it with a `fork`, and
for that PAX copies all of the caller's memory. `install` holds the
manifests of everything that is installed, so there may be no room for a second one. On the running system `install` and `upgrade`, and `rescue` where there is a record, make a helper as their
first step, before they open anything of the root or take a lock. The helper waits for one order and becomes the new client. Without an
order it ends with the command, and the command waits for it. When there can be no helper the command goes on, and only starting a client is
refused: `client-self-test` with the reason, or a failed trial with it.
The new client leads a process group of its own. A signal that it sends to its group does not reach the command, and Ctrl-C does not reach it.
