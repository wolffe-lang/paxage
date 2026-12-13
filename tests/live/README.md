# Live-root prerequisites

These are standalone acceptance tests, not an alternate installer. The client
still refuses `/`. Run these explicitly while implementing the matching client;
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
network source and a linked or mismatched recovery pair for their own reasons.
`live-root-clock`, `live-root-repository`, `live-root-pair` and `live-root-policy`
are proposed test expectations, not current commands or documented errors.
A generic live refusal is not evidence of a policy check. Real enrollment unlocks
signed policy and package lifecycle cases. If it fails, those cases are blocked,
not counted as passes or as separate failures caused by missing state.

These disks are constructed transaction states. They do not simulate device
flushes, a physical cut or a cut during recovery. Those need a separate witness.
