# Live-root prerequisites

These are standalone acceptance tests, not an alternate installer. Run these explicitly with the matching client;
a red row exits nonzero. No test edits the client or grants it a live-root mode.

## Host

With the pinned toolchain and `tools/build` complete, run:

```sh
python3 -I tests/live/oracle_test.py
python3 -I tests/live/recovery.py
```

The host tests use synthetic roots under `target/`. They build a new local signed
repository. Compare the independent database and intent bytes to a real install
and a remove interrupted immediately after the pointer rename. Then test both
sides of the same transaction, including a second idle rescue. A refusal must
leave the tree intact. The inventory compares permissions, owners, contents,
link text and hard-link classes, not inode allocation or timestamps. Only the
install rollback checks exclude trust and cache, which are outside package undo.

The strict cases require semantic rejection of invalid operation names,
duplicate paths, noncanonical indices, disagreement between `current` and its
database, and a missing installed manifest. Rollback must not consume a
pre-existing temporary or split a link class. The trace must expose transaction
setup, the backup directory barrier and successful validation in order. The
synthetic controls intentionally still allow packages the live policy excludes.

## Booted PAX

Use a disposable Linux x86-64 container with KVM and a writable scratch area.
Build the client with `tools/build --static`. The PAX tree must supply the early
package gate, `tests/mpx5-init.d/rows.py`, a staged Limine, `tools/mkimage`,
`tools/qemu-run` and a console kernel. Build its static `init`, `login` and
`mkshadow` using its own builders; place them and a static build of `observer.c`
named `observer` in `BIN`. Use a fixed UTC guest RTC of 2026-12-13 01:00:00 via
`PAX_QEMU`. The repository is signed at 00:00 UTC on that day. No guest NIC is
needed. Use separate, short, fresh absolute output paths per firmware.

```sh
python3 -I tests/live/guest.py --pax "$PAX" --bin "$BIN" --elf "$ELF" --out "$OUT" --leg bios
```

Repeat with `--leg uefi` and another output path. `--fresh-only` is a setup
control, not the full test. Only disposable guest filesystems are modified.
The signing identity is an unprivileged scratch user. The client and recovery
entry are two independent copies of the same production executable, except for
the two explicit pair-refusal controls. The helper under `etc/pax-boot.d` is an
observer, never the recovery entry. The boot fixtures deliberately omit the
repository during recovery. The enrollment disk contains only the public test
repository and separate pin. Never export the output tree: it also holds test
keys, account fixtures and disk images.

A normal boot must recover before the observer and login. An ambiguous disk
must return a named diagnostic and a responsive rescue console without a
service or login. Authenticated maintenance must refuse a clock override, a
nonofficial origin and a linked or mismatched recovery pair for their own reasons.
A generic live refusal is not evidence of a policy check. Real enrollment unlocks
signed policy and package lifecycle cases. If it fails, those cases are blocked,
not counted as passes or as separate failures caused by missing state.

These disks are constructed transaction states. They do not simulate device
flushes, a physical cut or a cut during recovery. Those need a separate witness.

The kernel cases boot a root after PAX rolled back a kernel trial. On the
host, the client installs `pax-kernel` 1-1, whose file is the console kernel the
guest boots, and upgrades it to 2-1, which keeps 1-1's package as the reserve.
The case then writes PAX's version-1 boot record of the rolled-back 2-1 trial,
sets the database's origin to the official one and removes the trust directory,
as on an offline image. The guest kernel measures the file it booted, and the
case requires that digest to be 1-1's. `kernel-reconcile` must put the database
back on 1-1 from the reserve before the observer and login, and a second boot of
the same disk must find nothing to do. `kernel-no-reserve` has no reserve: it
must name the manual command and leave 2-1 installed. `kernel-unsettled` keeps a
directory among the reserves, so the reconciliation commits and its cleanup
stops: `rescue` must exit 9 and the boot must stay at the rescue prompt with no
service or login. With the directory removed offline, the next boot finishes the
transaction and the one after it is idle. No case writes a boot partition or runs
`pax-boot`.


## HTTPS on the installed root

`guest.py` also exercises `offline-idle`, `offline-discard`, `offline-undo`,
`offline-finish`, `offline-bad-intent` and `offline-other` without a NIC, CA
bundle, ordinary client or trust directory. The last two must remain blocked.

Use the same inputs as above, with the PAX tree's public `user/paxage-root/1.root.json`,
OpenSSL 3, Python 3, and QEMU with user networking and `guestfwd`. Run in an
isolated Linux container with only loopback up. Use a plain absolute checkout
path without spaces. The test sets its own QEMU clock. Run once per firmware
with separate new output directories:

```sh
python3 -I tests/live/https.py --pax "$PAX" --bin "$BIN" --elf "$ELF" --out "$OUT" --leg bios
```

The guest's hosts file maps the official name only to a restricted guest
forward. Its one destination is a per-run TLS listener on host loopback. Only
the disposable guest trusts the private test CA. There is no public network
access. `enroll` uses the production image anchor and must reject the test
repository's unrelated signatures; enrollment itself makes zero connections.
The separate transfer cases use a prebuilt generation zero and public test
trust bound to the same name, never a special client. The server truncates or
alters the selected payload, replays an older signed timestamp or presents the
wrong certificate. The stale case advances the guest RTC past timestamp expiry.
After a failed download, status must show an empty generation with no pending
transaction. Retrying a broken payload must fetch it again and then verify the
installed bytes. The held cases (`bystander`, `held`, `new-dep`, `named-bare`,
`named-exact`, `reason`) first install from one signed snapshot, then switch the
listener to a second one with newer versions and new packages, and check the
installed set, generation and payload requests of one more install.
`named-exact-refused` is the row for a client that refuses every version change
of an installed name; it runs only when named. The upgrade cases (`u-` names)
install from a first upgrade snapshot, switch to a second, and run `upgrade NAME`
or `upgrade all` with the same checks: a named upgrade moves only that package
and may add dependencies, refuses a name that is not installed before any
request, and never downgrades; `upgrade all` moves everything in one generation,
leaves every package old when a payload fails its hash, and `--dry-run` writes
nothing, and refuses a plan that would replace an installed package. Several names
move together; a bare `upgrade`, or `all` beside a name, is a usage error. `u-reboot` boots the upgraded disk
again with no network device. The kernel cases (`k-` names) start from a
generation 1 the host writes with `pax-kernel` 1-1 installed, because a first
kernel install over HTTPS is refused: `upgrade pax-kernel` and `upgrade all`
move the kernel package to 2-1; installing `pax-kernel` on a root without it,
removing it, and installing a package that owns a second kernel are each refused
by path before any payload request. These cases need a PAX image whose maintenance
prompt accepts `upgrade`. Use `--case NAME` for a single row. Do not export the working
directory: it contains disposable test identities. These are not public-site,
full-disk or physical power-cut tests.

## The update lock on real disks

`tests/live/target_lock.py` runs the shipped client on partitions that its own disk proof has to accept, in guests of
a PAX live stick's kernel. It needs both static executables of `tools/build --static`, KVM, mtools, e2fsprogs, OVMF, a
static `cc` and the stick's image, which is only read:

```sh
python3 -I tests/live/target_lock.py --stick "$STICK" --pax "$PAX" --bin "$BIN" --elf "$ELF" --out "$OUT"
```

Each group boots its own fresh disks, on ext3 and ext4, under BIOS and UEFI. In `installed`, `/` is the first disk and a
second one is mounted beside it; in `rescue`, `/` is memory. `proof` offers the right disk, a larger one, a copied tree,
a nested copy and disks with one damaged table copy. `busy` holds one of the two locks alone, so an answer can only be
about that one. `reverse` stops the client under its locks and asks what others can have. `evidence` damages, removes
and restores the record of package set-up. `live` and `live-reverse` do the same on the running root, whose boot phase
the guest's first program, `target-lock.c`, writes as PAX's init does. `boot` uses PAX's own init: a maintenance
session, an ordinary start, and a start with a damaged record. `--group`, `--session`, `--fs` and `--leg` select rows.

A lock held by a test program shows what the client does, not that two programs agree. `tests/live/pax_boot.py` runs the
shipped client against PAX's shipped `pax-boot` on one disk, made by the helpers of PAX's own rows:

```sh
python3 -I tests/live/pax_boot.py --pax "$PAX" --tools "$TOOLS" --stick "$STICK" --out "$OUT"
```

`TOOLS` holds static builds of that tree's `pax-boot`, `paxfat`, `paxgpt` and `pax-rescue`. `both` stops `pax-boot` while its
real `paxfat` writes the boot partition and asks the client, then the other way round. `killed` kills `pax-boot` there,
so only the lock its `paxfat` still holds keeps the client out; `killed-unmarked` does that on a disk without the update
lock. `loop` starts both together many times, each first in turn and with a growing lead. After each guest the host checks both partitions. In a rescue session the
disk is mounted by PAX's `pax-rescue mount`.

## The client replaces itself

`tests/live/self_upgrade.py` installs the package `pxg` in a PAX guest and lets PAX's own init start the recovery copy, which
holds the trial. The client in place is the shipped static one. The newer ones are built in the run from the same source tree:
one line gives another release, and four of them end their trial with an exit, a trap, a signal to their own process group or not
at all. The guest reaches the
official address with test keys, as in `https.py`, on a partitioned disk with PAX's update lock, as in `target_lock.py`:

```sh
python3 -I tests/live/self_upgrade.py --stick "$STICK" --pax "$PAX" --bin "$BIN" --elf "$ELF" --out "$OUT"
```

It needs a loopback-only container, KVM, OpenSSL 3, the toolchain in `.wolf-bin`, and what `target_lock.py` needs. After each start
the disk is read with its journal replayed: both copies of the client by their digests, the record of the replacement, and what
is left over. `--case`, `--fs` and `--leg` select rows. The case
`small` has 10,000 installed files and 768 MB of memory, where `install` fits once and not twice. It and `time` always use ext3: PAX cannot grow a directory
that `mke2fs` makes on ext4, and their install outgrows one block of the cache's. PAX's own formatter makes directories that it can grow. `FOUND` lines say how long after `rescue` the client's line came. That
is measured, not judged; `--case time` does it five times each with 3, 100 and 254 packages installed.

`tests/live/self_cut.py` takes the same options and cuts the power instead. It records every write of one start with
`tools/nbd-recorder`. After each flush it reads what the disk would hold: both copies, the record, files left without a name, and
what `e2fsck` says. PAX is then started from the first and last cut of each state of the replacement. A red cut's inputs are kept
in `OUT`, and `--image` makes that disk from them again.

## Public-site rows

`tests/live/public.py` runs against the public package site with the image's
own trust anchor and CA bundle, the host's clock and QEMU's user network. The
container needs DNS and TCP 443 to `pkg.lupp.us`, nothing else. The guest and
the host only make GET requests; nothing is signed or served. Give it the CA
bundle that `tools/mkroots` in PAX produces:

```sh
python3 -I tests/live/public.py --pax "$PAX" --bin "$BIN" --elf "$ELF" --roots ca-roots.der --out "$OUT" --leg bios
```

The host first checks that the site can give a verdict: an unexpired timestamp
with six hours left, the needed molt and huddle versions in the signed targets,
a chain that verifies against the pinned bundle, and a clock within five
minutes of the server's. Otherwise it exits 75 before any guest boots, as it
does when a guest command meets a network failure; 75 is not a verdict.
`--site-only` runs just that check. One disk takes ENROLL, INSTALL, BYSTANDER
and NAMED-EXACT in an online boot and OFFLINE in a second boot with no network
device. A failed ENROLL or INSTALL blocks the rows after it. `record.json`
holds each command's exit, time, new TCP connections, bytes and estimated
requests (read from QEMU's capture; HTTPS hides the requests themselves), the
signed metadata versions and installed file digests read from the disk, and
the host's own request count.

## The dress rehearsal

`rehearsal.py` takes a disk that a PAX image's own installer made, or with `--image` has a stick make one, and lets the client there replace itself from the public
repository: up, back to the image's release by name, and up again. It begins where a machine that never had a package does,
before `init`. With `--over STICK` that stick also tries to upgrade the machine while a client is on trial, which it must refuse. It changes nothing on the disk but root's password, in a
copy. It needs an image whose client has a trial and two such releases on the public site; until then it exits 75 and says
what is missing. `--stand-in` tries the script itself before that, on a disk of any image, with this tree's client and a test
repository. Neither is part of the hosted gate.
