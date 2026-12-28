# Solver v1

## S1 — Snapshot and completeness

`DIR/snapshot.pxg` is an immutable F2 `snapshot { schema: 1, features: [], arch,
slot, packages, installed, holds, budget }`. packages contains F3 manifest
literals; no count of them is refused, though one file holds only so much (F2). installed and holds contain unique package IDs, spelled
`name@arch/slot=version`, each referring to exactly one manifest; holds is a
subset of installed. arch and slot are default request identity, never a host
probe. budget is positive, at most 100,000,000; default fixtures use 1,000,000.
No input directory is modified. No live installed state or trust is inferred.

Search is complete over all subsets of this bounded snapshot when enough budget
is available. A valid final set satisfies all requested requirements, all selected
packages' required edges, exact architecture and ABI slot constraints, symmetric
conflicts, holds and at most one version per `(name, arch, slot)`. It retains each
installed slot unless a selected package explicitly replaces the named old
package. Replacement is a proposed named removal, not deletion or overwrite: an installed
target cannot remain selected alongside its replacing package. Holds therefore
prevent such a replacement, and so does a want for the replaced name unless the
replacing package also provides it. Install and upgrade pass every explicitly
installed package as a want (CLI C13), so no plan replaces one; a live upgrade
names such a replacement when it refuses (TRANSACTIONS X1), and upgrade on a
directory root reports it (CLI C13). Optional dependencies do not
extend the hard closure. A package from another architecture cannot be selected;
multiple explicit ABI slots of the target architecture may coexist.

## S2 — Deterministic policy and work bound

Candidates sort by version (descending, V1), then name, architecture, slot (ASCII
ascending) to break ties. Depth-first backtracking satisfies the first unmet obligation:
holds, wants in request order, selected packages' required edges, then installed slots
in installed order. For an installed slot, either a same-slot candidate or an explicitly
replacing candidate can discharge it. Candidates already selected are not selected
twice. Conflicting partial choices backtrack. When every candidate for an obligation has
failed, the search goes back to the last choice that has a part in the failure: the
package whose requirement it was, a choice a candidate clashes with, or one that failed
below for such a reason. Other versions of a choice in between could not help, so this
skips only choices without a plan, and the plan found is the one that going back a step
at a time would find. For the same reason, once something was rejected, it passes over every
version that a request for exactly one version rules out: when only versions of one package can
meet that request, no plan has another version of it. So asking for exact versions of many
installed packages takes about as many steps as there are packages. Thus the first complete plan uses latest compatible candidates;
this is not a global version-sum optimization or a minimum-download claim. Optional
edges never create obligations.

One recursive search node consumes one budget unit, including the root and leaf. A node
allocates nothing: the snapshot is indexed by name once, and the lists of choices are
used again, so a search's memory does not grow with the nodes it visits
(`tools/check-solver-rss`). An obligation looks only at packages with the name it asks
for, or that provide or replace it, so thousands of versions of other packages cost
nothing. The budget is the only bound. It limits time: some snapshots need more steps
than anyone will wait for. install and upgrade use 1,000,000, a matter of seconds, and
`--budget N` (CLI C13) sets another. Exceeding budget returns no plan:
`budget-exceeded`, exit 4. An exhaustive search with no valid leaf returns
`unsatisfiable`, exit 3. Neither returns a partial plan.

A list that is too long to read whole is searched a part at a time. The caller gives the
packages it has read, the versions it has only seen listed, and where its lists stop. The
search takes the same steps as over the whole list, and stops where it would need what is
missing: who meets a need or may stand in for an installed package, the manifest of a listed
version, or older versions. The caller adds that and searches again from the start. It never
settles for an older version, or another package, while an unread one may come first. So the
last search has the plan, the refusal, the explanation and the count of nodes that the whole
list gives, and the budget, which counts that search alone, ends it at the same node. The
unit rows compare the two on 10,000 graphs, each with a sufficient and a small budget.

## S3 — Explanation and independent checker

A refusal identifies its category, snapshot package count, searched node count,
and the request-ordered wants and sorted hold/installed identities. UNSAT is a bounded exhaustive
proof for this exact snapshot, not a claim that no external package could help.
The explanation includes the first rejected leaf's named constraint (`want`,
`dependency`, `conflict`, `slot`, `architecture`, `hold`, `installed`) with the
responsible identity. Budget refusal says search incomplete explicitly.
A successful plan lists selected identities and proposed removals by name,
old identity and replacement reason. No implicit filesystem action.

A separately written checker validates selected IDs and all S1 constraints
without calling the search or its feasibility predicates. Solver and checker
share only data types, version policy and schema parsing. No plan is emitted
unless the checker accepts it; disagreement is `internal-plan-error`, exit 5.
Tests also enumerate every subset of at least 10,000 seeded small graphs,
compare existence and candidate policy, and check every returned plan. The seed
and graph count are printed. Handwritten rows cover budgets, ABI, holds, virtual
versions, symmetric conflicts, proposed replacements and optional edges.
