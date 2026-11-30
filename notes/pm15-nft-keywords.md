# pm15 — nft keywords as identifiers

Footprint: `tools/u1-network-policy` and its offline check only.

## The finding

The first native self-test of the N1 brokers refused the rendered ruleset at
`nft --check`, before anything was applied:

```
/dev/stdin:4:8-15: Error: syntax error, unexpected redirect, expecting string or last
```

Line 4 was ` chain redirect { type nat hook output priority dstnat; policy accept;`.
nftables 1.0.9's scanner returns `redirect` as a keyword token in every scanner
state, so its parser never sees an identifier there. Every later error in that
output was a cascade from the same line.

The offline stand-in accepted any word as a chain name (`chain (\w+)`), so no
offline row could see it.

## The fix

| Commit | Change |
|---|---|
| `3abe0f3` | red row: the renderer emits no nft keyword as a table, set, chain or counter name |
| `5921e7a` | the nat chain is called `divert`; rule ids and counters unchanged |
| `a067998` | red row: the stand-in refuses a keyword identifier, by name |
| `0916d10` | the stand-in refuses `table`, `set` and `chain` names that are keywords |

The written prediction for this fix came after these four commits, not before
them as this work's rule asks. Each row was still committed red before its fix,
and its red run was recorded at the time: `3abe0f3` failed with
`['redirect'] != []`, and `a067998` failed because the stand-in said
`chain grammar` instead of naming the keyword.

`NFT_KEYWORDS` in `tools/u1-network-policy` holds the 161 word tokens that
nftables 1.0.9's `src/scanner.l` matches outside every start condition. Its
start conditions are inclusive, so these are keywords in every state. The words
that are keywords only inside a start condition (189 of them, such as `out`
inside an `ipsec` expression) are not in the list; no declaration position is
inside one.

The list is pinned three ways:

- the source tarball `nftables-1.0.9.tar.xz`, sha256
  `a3c304cd9ba061239ee0474f9afb938a9bb99d89b960246f66f0c3a0a85e14cd` (the same
  bytes as Debian's `nftables_1.0.9.orig.tar.xz`);
- `src/scanner.l`, sha256
  `ba7bfeeddba033e3172b4f56b6ba3f2847e887608a7de1cf7b24063d50dfc4bc`;
- the sorted list, one word per line, sha256
  `d3081e4ab394a7497e779336e2127b5cce833609d76f428aba9e2c0781334edb`.

A row checks that digest and checks that the list contains `redirect`, `table`,
`chain`, `set`, `counter`, `meta`, `ip` and `inet`. It also checks that the list
does not contain `out`, `nat`, `filter`, `output` or `input`. Without those
rows the guard could pass because the list was empty or wrong.

Every identifier the renderer emits was checked against the list:

| Kind | Name | Keyword? |
|---|---|---|
| table | `u1_` + 12 hex digits | no |
| set | `peers` | no |
| chain | `divert` | no |
| chain | `out` | no (only inside `ipsec`) |
| chain | `inbound` | no |
| chain | `forwarding` | no |
| counter | none; every counter is anonymous | — |

## Debt: a real nft check in CI

The stand-in's guard covers identifiers only. It is not nft's grammar, and the
next grammar mistake of another kind would pass it the same way. This debt
lands with the pull request from this branch:

- **Leaf.** In a Linux CI job, render the ruleset for the documentation lease
  and check it with the distribution's own nft, in a fresh network namespace:
  `sudo unshare -n nft --check --file -`. The job records `nft --version`.
  Ubuntu 24.04 ships nftables 1.0.9.
- **Plant.** Render the same text with the nat chain named `redirect`. The leaf
  must go red, and its output must contain `unexpected redirect`.
