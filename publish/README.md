# Publishing a paxage repository

These scripts run on the machine that serves a repository's files. They are written to be read and then run by the person who owns that machine; paxage itself signs nothing here.

- `install` sets the machine up: a publish user, its directories, the scripts, three systemd timers and, if asked, one restricted ssh key. Run `install --check` first. It changes nothing and says what it would do and what already exists. The top of the script lists, step by step, everything it changes on the system.
- `pxg-publish` is the one command that ssh key may run. It takes a signed batch (`metadata/N.targets.json`, the objects it names and the new pages of the package index, `index/SHA256`) as a tar stream on standard input, checks what the archive holds before it extracts anything, checks that each page is named by its hash, places the objects and then the pages create-only, commits the targets file, signs and commits the next snapshot and timestamp with the online keys, and verifies the whole repository as a client would.
- `pxg-resign timestamp` and `pxg-resign snapshot` write the next timestamp (daily) or snapshot (weekly, followed by the timestamp that names it). The two timers in `pxg-resign-*.timer` call them.
- `pxg-verify` reads the whole repository once a day, as a client does, and leaves one line, `checked.txt`, beside `metadata/`: when it ended, and `ok` with what it read or `failed` with the refusal. The canary reads that line from outside.
- `pxg-settings` holds the names every script reads (the repository directory, the key directory, the scratch directory, the paxage and OpenSSL commands); `/etc/pxg-publish.env` overrides them.

The online keys (snapshot and timestamp) are files the machine's administrator places in the key directory; no script here makes, reads for any other purpose, or moves a key. The targets key and the root keys stay offline and sign through `repo draft-targets`, `repo draft-root` and `repo attach`.

## Adding the daily check to a machine that is set up already

1. Look first: `./install --check --binary PXG`, where `PXG` is a paxage program that knows the package index. It says `would: install` for `pxg-verify` and its two units, and for whatever else is older on the machine.
2. As root: `./install --binary PXG --enable-timers`. Steps that are done already are skipped.
3. Try it once: `systemctl start pxg-verify.service`, then read `checked.txt` in the repository directory, or `journalctl -u pxg-verify.service`. The timer runs it at 05:41 UTC.

The check copies the files of the plain list into a scratch directory under `STATE` and removes it at the end, so `STATE` needs that much free space. It reads everything else where it is.
