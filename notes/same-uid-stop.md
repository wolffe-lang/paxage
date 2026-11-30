# The same-uid stop

Footprint: the docstrings of `tools/u1-network-capsule` and this note. No code.

## The finding

The capsule's documented sequence is:

1. The namespace-owning parent keeps only SETGID and SETUID (`drop_keep_setid`).
2. Each child takes its uid with `become()`.
3. The parent drops everything after its last child has started (`drop_all`).

After that, the parent is uid 0 with an empty effective set. The DNS broker
runs as uid 60001 and the SNI gate as uid 60002, and they hold nothing either.

A native run of the real broker and gate under this sequence passed its
privileged self-test and every workload row. It then stopped at the end: the
parent's SIGTERM to the broker returned EPERM. Its cleanup raised the same
error, so no stop record was written. That return's SHA-256 is
`c458bf7ea63765bf1b4715bf0ac05c1cbdc5eaf812f21e489bbd8c46f2ab465d`.

The documented sequence therefore leaves no way to stop the servers by signal.

## The kernel rule

Linux v7.2, `kernel/signal.c`:

```c
static bool kill_ok_by_cred(struct task_struct *t)
{
	const struct cred *cred = current_cred();
	const struct cred *tcred = __task_cred(t);

	return uid_eq(cred->euid, tcred->suid) ||
	       uid_eq(cred->euid, tcred->uid) ||
	       uid_eq(cred->uid, tcred->suid) ||
	       uid_eq(cred->uid, tcred->uid) ||
	       ns_capable(tcred->user_ns, CAP_KILL);
}
```

`check_kill_permission` returns EPERM for a signal to another thread group when
this is false. The one exception is SIGCONT within the sender's session.

Take a uid-0 parent with an empty effective set and a uid-60001 child. No uid
matches, and the parent does not hold CAP_KILL, so the signal is refused.

## The probe

Five cases ran on kernel 7.2.4, each in a throwaway `--network none` container.
The credentials came from the capsule's own functions, using its bytes at
`e1347ca` (SHA-256 `59e2fcb928665bf0d909f7b59019a93d31f9a91b06988867f4be272fc0dc0a53`). In k1 the probe set the CAP_KILL
residual itself, because the capsule keeps only SETGID and SETUID.

| Case | Sender | Target | Result |
|---|---|---|---|
| k1 | uid 0, effective set CAP_KILL only (0x20) | uid 60001 | sent; the child ended on SIGTERM |
| k2 | uid 0, nothing | uid 60001 | EPERM; the child ran to its own deadline |
| k3 | uid 0, nothing | uid 0 | sent |
| k4 | uid 60001, nothing, after the identity check | uid 60001 | sent |
| k5 | the whole stop below, with one request one start tick off | broker and gate | that request signalled nothing; the parent made no kill call |

The SHA-256 of each case's result file:

- k1 `7917cde3fcbffdd5fd539048338673279301c3d7cafbb45858ef1c038fa17a1d`
- k2 `976e7a99b2742a27a7c6ada0dfb187c0a5e625986c7f75ffd11ed9b2829d5f3b`
- k3 `a689cb1e3cad7f03bb628a9dea2cbe40eb8658f7111ed00b079917978ae8282d`
- k4 `70bf31c57c184782ba743504579bba86a716a41b0d98eb0f9947aed92e68b7bc`
- k5 `8cd8f3021b9bdbb4476b8d3f9669c77667485abbe07fd9cf61f18399d7dfb875`
- probe source `feac5ca599998e64938e212e2ed5a2137d4bc566acc0ee1d5b15a14eb71d7b70`

## The decision

The parent keeps nothing. Each server is stopped by a stop agent that runs
under the server's own uid. In the native run below, the agents are the two
probes, which run as 60001 and 60002 anyway.

1. The supervisor waits until the workload is done. It then reads each server's
   pid, its start time (field 22 of `/proc/PID/stat`) and the four Uid values of
   `/proc/PID/status`. It checks these against the process it forked.
2. It writes them as one request to the agent of that uid.
3. The agent reads the same three values from `/proc` itself. It sends SIGTERM
   only when all three match and the uid is its own. Otherwise it signals
   nothing and records `mismatch: signalled nothing`.
4. The supervisor reaps each server itself. It verifies exit 0 and exactly one
   end line with reason SIGTERM in that server's own record.
5. On a failure, a signal the parent may not send is recorded and never raised,
   and the stop record is always written.

Keeping CAP_KILL in the parent would also work, as k1 shows. It is not kept,
because the parent would then hold a capability for the whole workload.

## Why pid, start time and uid

- A pid alone can be reused after its process ends.
- A start time alone did not tell the broker from the gate in the native run.
  Both were forked in the same clock tick: start 389136555 in one mode,
  389143085 in the other.
- The uid limits each agent to processes of its own uid, which the kernel
  enforces anyway.

## The native result

A later native run used this stop. Its kit archive is
`9d4c3597e8d4f8b611c9681adf6eac3dab4b838f250d79159be2a3b176a005d4`, its manifest
`7ca65530422ddb9eae5c47bee7891f0404c4ac6bf9dd36f7b117be5d4d6f8d81` and its return
`49f871ad72d203c63e51c2a471df851abb79c587e96ef5b7347cd23a34a2ca33`. Each mode
first sent the gate's agent the gate's identity with the start time one tick
off, then the true one. In both modes:

- both true requests were signalled with errno 0;
- the mismatched request signalled nothing, and 0.3 s later the gate was still
  running with the same start time and no end line;
- the supervisor reaped both servers with exit 0 and found exactly one end
  line, reason SIGTERM, in each server's own record;
- the final process set was the parent alone;
- the parent made no kill call, since its only kill site is failure cleanup,
  which did not run.

The failure path was not exercised natively: recording a refused signal and
always writing the stop record are shown only by offline controls.

## Still open

Three questions remain open:

- the network profile for the next step;
- the limits the broker and gate put on real clients;
- whether the `nft_ct` and `nft_redir` modules persist across a reboot.
