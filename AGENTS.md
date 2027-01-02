# Working on VanePlan

VanePlan is a local optical design application for precision laser interferometry. The central engineering question is how a change in baffle geometry affects the science beam and light returning to the readout. A good answer needs both a model of the path and evidence for the quantity being compared.

## Start a task

1. Read [STATUS.md](STATUS.md) for what runs today, then [ROADMAP.md](ROADMAP.md) for the next acceptance gate. Check the relevant [contracts](ARCHITECTURE.md), [references](VALIDATION.md) and [v0.3.0 audit](AUDIT_ASSESSMENT.md). Use the live tree, tests, open issues and PRs to check whether the snapshot has changed.
2. Fetch the intended base. Inspect `git status --short --branch`, `git log -8 --oneline` and the diff from that base. Preserve uncommitted changes. Check for narrower instructions in the paths you will touch.
3. Identify the observable, units, model limits, files in scope, non-goals and a falsifiable acceptance test. For a numerical change, reproduce the baseline failure or shortfall first. Avoid mixing a numerical change with a package move, UI rewrite or changed benchmark inputs.
4. Work on one dedicated branch or worktree per task. For example, after `git fetch origin`, use `git worktree add -b fix/grazing-contact ../vp-grazing origin/main` with a unique branch and directory. Never reset someone else's tree, force-push shared work, push directly to main, merge, publish a release or deploy without explicit maintainer authorization.

## Coordinate through GitHub

These rules apply to every contributor. Use the existing issue or PR as the shared record. State the owner, base SHA, branch, files, dependencies and next handoff. Check for competing work before editing. If scopes overlap, agree on one writer and transfer ownership explicitly. A reviewer can work from a separate checkout and independent calculations. Do not copy edits into another contributor's branch.

- Use the live PR list and [current handoff](STATUS.md#current-handoff) to identify ownership. A prior assignment covers its stated task only. The maintainer decides product direction, merges and releases. A coordinator can divide work and propose decisions. No agent inherits another agent's approval.
- Use one active coordinator. ChatGPT Work normally coordinates. Gemini Tasks can cover a handoff using public read access. The acting coordinator checks active scopes, then returns a short decision or assignment to the maintainer. The authorized writer records it on GitHub. Never pass credentials between agents. On return, reconcile with live changes before assigning anything else.
- Codex, Antigravity and additional contributors own specific tasks. Resume interrupted work on its existing branch after checking the head. For a transfer, state who takes over and what remains. Identify the implementer and reviewer explicitly when the publishing account is shared. A review applies to the stated head. Check the GitHub head SHA even if the PR description quotes an earlier revision.
- Keep handoffs short. Review a scientific change once against an independent reference, then check the changed behavior and affected integrations on revisions. Reopen broader questions when new evidence changes an engineering conclusion, breaks a workflow or affects reproducibility. Put unrelated findings on the roadmap.
- Agree on changed units, schemas, coordinates, estimator semantics and observable names before parallel implementation. Record the decision, rejected alternatives, evidence and migration impact in [ARCHITECTURE.md](ARCHITECTURE.md) or a linked decision record. Mark experiments as proposals until reviewed.
- A different reviewer should evaluate scientific changes against an independent derivation or oracle, including boundary cases. Agreement between two translations of the same algorithm is a parity test. It cannot establish physical validity.
- For review, include the exact revision and commands, inputs, outputs before and after, uncertainty, platform and dependency versions, skips, remaining risks, and the next actionable task. If a benchmark changes, explain why and keep the previous reference reproducible. Resolve substantive review comments before requesting merge.

## Scientific standards

The current objective is [scattered power in a fixed spatial region](ARCHITECTURE.md#spatial-overlap-power), subject to science throughput and clearance constraints. Keep phase, field propagation and noise prediction out of routine design runs. Do not infer them from a power map.

- State which result is a geometric bound, a numerical estimate, an analytic solution within assumptions, a rendering, or a measurement. Keep **inconclusive** distinct from **clear** and **intersects**. An unsuccessful lower-bound test alone cannot establish a collision.
- Preserve the quantity being measured. A shared wall length, a weighted ray residual, direct receiver power, complex mode amplitude and an equivalent displacement spectrum are different observables. State the denominator for every ratio and the plane, normalization and phase reference for every field.
- Carry units through APIs and reports. The released commands use mm, degrees, mrad, nm, mW and ppm where specified. Convert only at explicit boundaries. Never reinterpret legacy JSON as SI. Validate finite ranges, frames, normals, topology and sampling inputs. Report unsupported physics and loss of information.
- Quantify discretization, floating-point, sampling and model uncertainties separately. Use analytic limits, invariants, independent references and refinement studies. Record seeds and sample counts. Zero sampled events alone give no physical extinction guarantee. Check finalists on new samples.
- Keep the Python reference usable. Require numerical parity, representative end-to-end benchmarks including transfer costs, and Windows verification before adopting acceleration. Scientific kernels must run headlessly. Rendering precision must never drive a clearance or phase calculation.

## Verify and hand off

Run `python -m unittest -v` in the checkout. See [VALIDATION.md](VALIDATION.md) for installation, optional dependencies, CLI checks and benchmark gates. Inspect skipped tests. Run targeted reference cases for touched models and cross-language parity for any shared tube change. Exercise the installed entry points when packaging changes. Record untested platforms explicitly. A documentation-only PR should check examples, links, claims against the pinned source and the actual file diff.

Keep examples synthetic or explicitly cleared for redistribution. Do not commit proprietary optics, CAD, measurement files, credentials, personal paths, generated studies or private conversations. Keep analysis local unless explicitly authorized otherwise. Inspect `git diff --check` and `git diff --stat origin/main...HEAD` before handoff.

Update the affected guide, validation cases and current status with behavioral changes. Record released changes in [CHANGELOG.md](CHANGELOG.md) when appropriate. Avoid rewriting the historical audit to describe a later fix. Link the fixing PR and new evidence from STATUS instead. A handoff should be usable from a fresh checkout without a chat transcript.

## Keep the project resumable

Include handoff edits in the PR that changes behavior. Record a planning-only decision in a small documentation change when no implementation PR owns it.

- Update the top of [STATUS.md](STATUS.md) with the date, PR or verified revision, what now works, remaining risk, next owner and one concrete next step. Distinguish open work, merged source and published releases. After a merge, the coordinator checks the links and the actual integration result.
- Keep the order and dependencies of future work in [ROADMAP.md](ROADMAP.md). Label proposals. Record accepted design choices and their reasons in [ARCHITECTURE.md](ARCHITECTURE.md), and changed evidence in [VALIDATION.md](VALIDATION.md). Keep earlier baselines identifiable.
- A new chat should start from the live repository and those files. Check current heads, CI and ownership before acting. Never require access to old chats, private local paths or an agent's temporary workspace.
