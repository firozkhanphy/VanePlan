# Architecture for a precision optical bench

**Decision record · updated 2027-01-02.** [STATUS.md](STATUS.md) distinguishes source work from releases. The laser trace and desktop sections describe implemented choices. The wider contracts remain proposals unless marked as accepted.

## What is settled

| Status | Decision and consequence |
| --- | --- |
| Accepted direction | Serve precision laser interferometry first, including gravitational-wave instruments. General optical layouts, scattered-light mitigation and baffle optimization remain the product scope. A tube is one assembly among many. |
| Accepted direction | Support true slants, skew bores, conical and beveled profiles, arbitrary imported geometry, mandatory STEP and suitable mesh interchange. An existing design must be configurable, testable and comparable against its original. |
| Accepted direction · 2027-01-02 | Optimize spatially overlapping scattered power for baffle design. Defer coherent fields, phase, modal projection and motion-induced noise to a future interferometer workflow. |
| Accepted direction | Converge on a unified local Windows application with a headless scientific workflow. Incorporate the offline tube functions or retire the separate browser app after a migration path exists. Keep Python for scientific scripting, independent references and analysis. |
| Accepted direction · 2027-01-02 | Compact blue and white engineering controls, technical illustration of procedural components, red unscattered paths and green paths after scattering. Display hardware and strokes are schematic. The long-term rendering backend remains open. |
| Proposed contract | Versioned immutable scenes, SI kernel inputs, right-handed rigid transforms, typed observables, separate geometric, radiometric and field computations, replaceable kernels. Review these conventions before persisting a new schema. |
| Open experiments | Exact package layout, serialized schema name, CAD library, acceleration structure, solver choices, Rust adoption, viewport, installer and performance budgets. The Rust preference gives it priority for evaluation. No timing or compatibility result is implied. |

## Spatial overlap power

**Accepted objective.** Choose a receiving plane, active detector area D and a fixed spatial region R representing the reference beam footprint. Minimize

    P_overlap = ∫ over D ∩ R of E_scattered(u, v) dA    [W]

where irradiance is in W/m² and area in m². Count contributions with at least one physical scatter event, including subsequent specular legs. Keep the unscattered science beam separate. A valid candidate must preserve the study's required science throughput, clearance and mechanical margins. A low score obtained by blocking the science beam is infeasible.

The footprint is an engineering choice. A Gaussian has no finite edge. Document the size rule, offset and reference scene before comparing designs. Keep the same physical mask even if a candidate clips or shifts the beam. Full detector power equals the objective only when the whole active area is selected or all relevant scatter falls inside the mask. Relative phase and wavefronts can change coherent rankings. No conversion to coupled power, displacement or strain follows from this scalar.

**Proposed first implementation.** No persisted schema is approved here.

- Use the existing detector-local U,V frame in mm. Start with a disk specified by center and radius, rim included, intersected with the active area. Save detector ID, pose, acceptance, region definition, reference, constraints and sampling settings. Reject mismatched comparisons and flag any footprint outside the active area as truncated. Do not silently choose a beam radius or a detector.
- Classify each contributing hit at its continuous coordinates before binning. Sum normalized watts once per replicate, including all eligible path families. The viewport subset, selection filters and display grid cannot control this integral. A map-only approximation needs an explicit boundary error estimate.
- Report per-replicate inside, outside and total scatter, unscattered science power and its reference denominator. Use paired differences and [V4 uncertainty rules](VALIDATION.md#v4--uncertainty-and-study-decisions). Preserve unsupported, zero-sampled and unresolved cases. A detector-directed connection estimates a contribution. Never count it as another physical hit or add it to a forward estimate of the same paths.

## Headless optical trace · 2026-12-30

The primary workflow is standalone non-sequential stray-light simulation and baffle engineering. The [first experiment](docs/optical-trace.md) tests incident laser power, path attribution and the effect of an absorbing stop. It runs only when requested. A sequential lens designer and automatic conversion of legacy beams or prescribed emitters are outside scope.

- **API and identity.** `optical_trace.trace(Scene, Settings)` consumes frozen inputs and returns a JSON-ready result tagged `vaneplan.optical-trace/1`. One Laser, zero or more finite Mirror, Detector and Absorber instances, unique IDs and a canonical order. A planar face is addressed by component ID and front/back. `scene_from_snapshot` accepts this optical model only. The snapshot, source digest, engine file digest, software versions, settings and scramble seeds travel with each run. Branch IDs identify a replicate, launch and interaction lineage within that run.
- **Coordinates.** Use world XYZ, mm for positions, radii and geometrical path lengths, nm for vacuum wavelength, W for physical weights and W/m² for irradiance. This reference keeps legacy geometry in mm to use `bench.first_hit` without scaling its endpoints. This differs from the proposed future SI kernel below. `Frame` normalizes a normal and a transverse U and constructs V = normal × U. The signed waist position is positive downstream. Linear polarization angle is measured from U toward V in degrees and retained as launch metadata. There is one medium, air at index 1. No polarization evolution, phase or field payload is inferred.
- **Transport.** `transport.py` follows a batch for each common history. Test the nearest forward hit, split by the incident face, follow ideal specular reflections up to the configured count and emit at most one Lambertian generation per lineage. Absorb the remaining fraction. Score only terminating, front-facing detector hits. Emit no detector-directed estimate. This choice closes a physical power ledger at the cost of more samples for small targets. The two Sobol angular coordinates can be reused by mutually exclusive first-scatter histories of one launch. Estimate uncertainty between complete independent scrambles to keep those correlations.
- **Geometry policy.** Disk rims are included. An exactly parallel ray has no zero-thickness face crossing. Skip only the departing plane for the next straight segment, with no numerical path displacement. Reject a nearest disk contact at the origin or unresolved nearest-distance ties within 64 binary64 epsilons times the largest of 1 mm, the launch-point coordinate magnitudes at that step and the nearer distance. This guard assumes separated laboratory-scale optics. It cannot certify near-grazing contacts. The explicit `Absorber` adapter encloses a finite enabled Plate in a bounding sphere, queries the legacy closed segment through that sphere and converts fractional contact to mm. A start in plate material absorbs immediately. The [profile adapter](docs/trace-profile-absorbers.md) also supports analytical axisymmetric solids. Both absorber types terminate the ray.
- **Output.** `result.py` sums every terminal weight by physical sink, ordered history and detector bin. Representative paths retain vertices, parent IDs, directions and branch weights within one replicate. Full integrated values average the replicates and never depend on the display sample. Limits have separate power sinks. The two designs reuse identical sampling settings. The command and comparison live outside the solver. The desktop worker runs this API on a snapshot with cancellation and stale-result checks. Optional [illumination diagnostics](docs/baffle-illumination.md) attribute absorbed power by region without modifying the physical ledger.
- **Opt-in detector estimation.** [`estimate_direct_scatter`](docs/detector-nee.md) can follow specular reflections before a Lambertian event and estimates direct visibility from there to a detector. It excludes reflections after scatter. `compare_estimators` can return numerical differences even when it warns about mismatched path classes. Do not use those differences for validation or ranking unless the compared paths agree.

## Desktop decisions · 2027-01-02

- **Technical workstation.** The primary window extends `TraceWindow` with the technical viewport, the existing baffle editor and views of retained optical histories. The same launcher accepts `--classic`. Both windows use the same project and worker contracts. The installed application includes the drawing package and its theme data. See the [integration notes and timing protocol](docs/design/IMPLEMENTATION.md).
- **Assembly and active scene.** `StopTrial` keeps a temporary set of excluded absorber IDs. The job and active viewport scene omit them. Save writes every component after a warning and export writes the active run. Drawing-only visibility belongs to the viewport. It never removes an input. An included but hidden stop can terminate a recorded path.
- **Drawing geometry.** The technical renderer projects the two actual profile faces and solves for visible walls between consecutive station disks. The depth and ID buffers serve occlusion and picking. Labels, supports and camera framing use the placed solid. Measurements use the original transform origin. Supports are schematic. Neither supports nor drawing buffers reach the worker.

- **Optical baffle editing.** `bench_explorer.BaffleEditor` builds an isolated draft with the existing analytical constructors. Apply commits one `Part` through the workbench history. `bench_jobs.TraceProject` preserves the [optical absorber union](docs/trace-profile-absorbers.md#snapshot-format-and-compatibility). The optional `components[].baffle_kind` in a desktop project only restores a preset when it reconstructs the exact stored body. Otherwise the editor exposes the stations. The hint never enters worker inputs or optical reports. Fitting or recentering imported profiles could move the solid.
- **Display and participation.** `bench_view.BaffleDisplay` projects the actual station disks for the local preview and placed view. The section can stretch the axial scale for legibility. These are one-way views. Contact still uses the analytical absorber. Camera and guide state never filter a worker scene. A host viewport declares `supports_profiles` only when it can draw and pick these bodies. The editor and import guard use that capability before changing the project.

- **Implemented in [#5](https://github.com/firozkhanphy/VanePlan/pull/5).** Sorting and filters map to stable indices within one sweep. The plot, table, inspector and preview share the candidate identity. Preview is geometry only. Apply edits the scene through history. CSV preserves solver order. Keep sampled zero hits distinct from positive estimates.
- **Implemented in [#6](https://github.com/firozkhanphy/VanePlan/pull/6).** A reusable Qt-managed process per window runs the headless engine. Immutable job inputs and request numbers guard against stale results. Terminating the isolated process allows cancellation during a kernel call, with startup cost on the next job. Elapsed time and phase describe progress. Responsiveness and computation time are separate metrics.
- **Proposed UI approach.** The main window, explorer, activity panel and viewport each define colors locally. Before extending the toolset, map command scope and share reusable actions, spacing, typography and semantic color roles across new controls. Distinguish selection, beam identity, power, clearance and uncertainty using text or symbols as well as color. Keep drawing styles independent of computed results. Exercise the actual inspect, sweep, compare and apply workflow when extending the approved visual style.

## Boundaries and execution

A client submits a scene revision and a run specification. An application service validates and resolves them into an immutable snapshot, selects a capable engine and returns results bound to that snapshot. Separate the following responsibilities even if two initially live in one module.

| Proposed boundary | Owns | Dependency rule |
| --- | --- | --- |
| Domain and units | IDs, transforms, parameters, constraints, quantities, validity and provenance | No GUI, filesystem, solver or CAD objects |
| Geometry | Local shapes, instances, acceleration data, intersections, distances, contact and mesh error diagnostics | Does not decide material response or beam physics |
| Components and materials | Surfaces, ports, media, coatings, scatter laws, measured data and applicability | Depend on domain types and geometric hits |
| Solvers | Legacy screens, sequential paraxial optics, non-sequential transport, field propagation, receiver projection and noise transfer | Consume frozen inputs through explicit interfaces. No GUI callbacks in kernels |
| Studies | Parameter sweeps, optimization, sampling plans, tolerance scenarios, convergence and comparison | Reuse the same analysis service as individual runs. Keep design and validation samples distinct |
| Adapters | Legacy readers, scene persistence, STEP and mesh import, reports, measured data, optional native backends | Resolve units once and return diagnostics. Keep vendor objects private to adapters |
| Application and clients | Jobs, cancellation, progress, undo, caching, CLI, Python API and Qt desktop | Views consume results and visualization meshes. Analysis never reads geometry back from the viewport |

Keep current modules as entry points during migration. First add an adapter for one bounded task with parity tests. Move internals only when interfaces and installed entry points are covered. A future `src/vaneplan/` must avoid shadowing today's `vaneplan.py`. Test both a clean wheel and a source checkout. Do not silently route old studies through another model.

### Scene, job and result

- **Scene** holds schema/version, explicit unit convention, root frame, revision, components keyed by stable ID, assets, materials, sources, receivers, constraints, tolerance sets and extension data. Names are editable labels. Give each instance its own ID even when geometry is shared. Reject cycles, dangling references and ambiguous units before execution.
- **RunSpec** selects a scene digest, solver/model versions, enabled interactions, emitter and detector definitions, requested observables, wavelength set, sampling and stopping policies, error budgets, scenarios and backend. Unsupported combinations fail with the responsible object and a remedy. Disabled interactions must be visible in the report.
- **Result** records run ID, scene and spec digests, code revision, input and calibration digests, schema and adapter versions, precision, libraries, platform, backend, seeds, sample counts, timings, stopping condition, diagnostics and typed values with units, reference plane, denominator, validity and uncertainty. Distinguish invalid inputs, unsupported capability, incomplete, cancelled and complete runs. Preserve partial diagnostics without presenting a cancelled job as complete.
- Cache by content, including geometry tolerances, options and backend version. Never key by display name. Changes create a new revision. Publish a job's results to the active editor only if revision, target ID and run options still match. Write a temporary sibling file and validate before replacing the destination. An export must describe the run the user inspected.

## Conventions and adapters

| Quantity | Current external meaning | Proposed kernel contract |
| --- | --- | --- |
| Position, aperture, radius and path | mm, aperture half sizes. Weighted paths and tube stations along +z. Bench defaults along +X. | metres, binary64. Distinguish radius, diameter and half size at boundaries. No implicit scale in poses. |
| Orientation and pointing | Degrees for azimuth, elevation, roll and field angles. Beam pointing in mrad. | radians, dimensionless unit direction vectors. Store a proper rotation and translation. |
| Optical state | Vacuum wavelength in nm, 1/e² intensity waist radius in mm, intensity tail in ppm, source and receiver power in mW | Vacuum wavelength in m, power in W, fractions in [0,1], phase in radians, time in s, frequency in Hz. 1 ppm = 1e−6. |
| Scattering and readout | Direct diffuse transfer only. Weighted CSV weights need not be calibrated. | BRDF/BTDF in sr⁻¹ under the declared convention. Separate arbitrary statistical weights, watts, complex mode coefficients in √W and calibrated spectra. |

Use right-handed Cartesian frames. Write column vectors and `p_parent = R_parent_local p_local + t_parent_local`. Directions and normals use R alone. Compose child to parent, then parent to world. Inverse rotation is the transpose. Require orthonormal R and det R = +1. Normalize input quaternions if used, document order and canonical sign, reject a zero quaternion. Represent mirrored imports explicitly by changing geometry, winding and normals. Reject silent reflections in rigid transforms.

For legacy bench angles a, e, r, after conversion to radians, define

```math
n=(\cos a\cos e,\sin a\cos e,\sin e),\quad
u_0=(-\sin a,\cos a,0),\quad v_0=n\times u_0.
```

Columns of R are `u = u₀ cos r + v₀ sin r`, `v = v₀ cos r − u₀ sin r` and n. At zero legacy angles (u,v,n) = (+Y,+Z,+X), so zero editor angles do **not** give the identity matrix. Preserve a rotation at the poles even if Euler labels change. For row-major arrays of world points the equivalent local transform is `(P−t) @ R`.

- **Tube v1** uses `design` and optional `layout`. Missing layout requests optimization. An empty layout means a bare tube. For a legacy transverse frame choose (x,y,z) → (Y,Z,X), so a vector maps to bench coordinates (z,x,y). `bench.from_tube` preserves original design and resolved layout for rechecking. `tube_import` reports the source reserve and constraints outside the bench solver. Nominal bench geometry cannot clear a failed source check. Requalify changes in the tube solver.
- **Bench `vaneplan.bench/1`** preserves explicit legs and independent displaced returns. No optical component is inferred from connected endpoints. Preserve all old values and enabled flags. A proposed `vaneplan.scene/2` needs a reviewed schema, deterministic migration fixtures and version dispatch first. Unknown required features must fail visibly. Keep the original file and a loss report for every conversion.
- **Parametric axisymmetric baffles (`baffle_profile.py`, `vaneplan.bench/2` / `vaneplan.profile/1`).** Scenes without `baffles` continue to emit `vaneplan.bench/1` with no `baffles` key. Scenes containing one or more `ProfileBaffle` objects emit `vaneplan.bench/2` so older v1 readers reject them rather than silently reinterpreting conical bores as straight cylinders; `bench_desktop.py` explicitly rejects opening scenes with non-empty `baffles` (preserving the current scene, file association, dirty state, undo history and analysis results) in the legacy workflow. The optical project has its own profile editor and snapshot format. `AxisymmetricProfile` uses constant circular `outer_radius` (mm) and strictly increasing `(z, r)` bore stations (mm, `0 < r < outer_radius`, positive thickness; convenience constructors center at `z = 0`). Smooth contact normals satisfy `normal_local = normal_world @ baffle.axes` in the component's actual frame including roll, while edges, interior starts and misses report `NaN`. Excluded in this increment: variable outer profiles, vertical internal steps/undercuts, zero bore radius, zero overall thickness, CAD import, reflection/BRDF scattering and secondary rays. Available profile interfaces include `bore_radius(z)`, `meridional_polygon()`, `regions()`, `bounds_local()`, `tessellate(radial_segments)` (display-only, `analysis_authoritative: False`), `intersect_profile()`, `profile_distance()`, `segment_profile_contact()` and `to_dict()`/`from_dict()`.
- **Weighted CSV** preserves ordered complete paths, one distinct ID per split branch, one final weight per complete path and multiple crossings. A station row loses phase, path order and branch genealogy. Never infer them from the reduced table. Legacy zero for a missed station is distinct from a measured on-axis crossing in the new contract.

## Proposed interfaces

### Geometry, optical components and CAD

| Contract | Minimum data and behavior |
| --- | --- |
| `Geometry` | Geometry ID, local bounds, shape parameters or asset reference, topology kind (closed solid, oriented sheet or explicit edge), named regions and supported query types. `intersect(batch, interval)` returns nearest hits. `distance(points)` returns a value or bracket, method, error and validity. `tessellate(settings)` returns a derived mesh with provenance. |
| `Hit` | Status (hit, miss, ambiguous or unsupported), metric distance, instance and surface IDs, world position, outward geometric normal, incident side, local coordinates and error. Store shading normals separately. A sheet has a specified front. A closed solid has an interior. Resolve ties by contact policy or report all contenders. |
| `Component` | Stable instance ID, parent, local pose, geometry reference, enabled state, tags, per-region materials, incident/transmitted media, named optical ports, tunable parameters, constraints and tolerance references. Geometry is reusable across baffles, mirrors, windows, lenses, splitters and housings. |
| `OpticalInteraction` | Given hit, incoming state, wavelength, medium, polarization frame and sampling context, return zero or more reflected, transmitted, scattered or absorbed events with directions, medium changes, weights or complex response, probability densities and diagnostics. A prescribed beam leg stays available as a separate input. Optical connections and ideal elements must be explicit. |
| `CadAsset` | Source digest and format, translator and settings, declared units and scale, assembly tree with local placements, source part/face identifiers, topology checks, repair log and a map from source regions to analysis surfaces. Preserve the authoritative source independently of all derived meshes. |

An analytical plate, swept profile, solid with a skew bore and imported part may implement different query subsets. Use unsigned distance to **material** for clearance, zero in material. A separate signed distance may use negative inside a closed solid. An open sheet cannot promise inside/outside classification. Distinguish an exact distance, one-sided bound and unbounded estimate. If tessellation lacks a verified error, report refinement evidence or unresolved precision. A viewport mesh alone cannot certify clearance.

**CAD workflow.** Prototype STEP assembly and boundary representation (B-rep) import early, including part instances, units and face assignments. [Open CASCADE's STEP translator](https://dev.opencascade.org/doc/overview/html/occt_user_guides__step.html) is a candidate. Keep the STEP topology and assembly relationships when generating triangles. Evaluate STL and OBJ for mesh exchange, requiring a unit declaration when missing. Check duplicate and degenerate facets, winding, gaps, non-manifold edges, self-intersections and open shells. An explicit surface-only workflow may accept a sheet. Require sound volume semantics for refraction through a solid. Never silently heal or rescale.

Keep analysis tessellation separate from display level of detail. Record chordal and angular settings, normals, face-to-triangle correspondence and measured or guaranteed deviation. Refine near optical edges. Provide non-destructive instance placement, surface assignment, enabled regions, supported dimensions or parameterized replacement features and a baseline comparison. Imported CAD may lack a feature history. Do not promise arbitrary parametric edits. When reimport changes topology, flag ambiguous assignments for remapping. Validate optical behavior after reimport and save/load.

### Material and sampling laws

A `Material` identifies a versioned medium or surface model, its wavelength and incidence range, side, polarization convention, temperature if relevant, data origin, uncertainty and interpolation/extrapolation policy. Reject unsupported extrapolation by default. Keep refractive index and absorption separate from the surface law. Preserve measured tables, coordinates, units, calibration and validity. Do not equate ideal Lambertian source power with a measured surface BRDF.

- Directions for a BSDF evaluation point **away** from the surface. The incoming argument is the negative of the arriving ray direction. Work in a declared right-handed tangent frame and orient the local evaluation normal toward the incident medium. Retain the geometric normal and side.
- `evaluate(wi, wo, λ, state)`, `sample(wi, λ, state, random)` and `pdf(...)` must agree on support and measure. Declare a solid-angle density in sr⁻¹ for continuous lobes and a discrete probability for ideal events. Include lobe-selection probability. A continuous radiometric sample contributes `f |n·wo| / pdf` times incident weight under a power-normalized scattering convention. State index factors explicitly for transmission. Do not count a delta event again as a finite density.
- Test passivity with directional reflected plus transmitted power, absorption and any unmodelled fraction. Test reciprocity where physically applicable. A power-only BRDF supplies no unique phase. A coherent response requires a complex amplitude model including phase, polarization basis and coherence assumptions. Keep empirical and ideal models distinguishable.

### Batches and histories

The following is a logical structure-of-arrays boundary for N samples. Use contiguous native-endian, read-only numeric buffers at a native boundary, with explicit ownership and lifetime. The reference adapter validates dimensions, dtype, range, units, ID tables, normalized directions and finiteness. Empty batches are valid. No object arrays or per-ray Python callbacks in the hot loop.

| Record | Fields and semantics |
| --- | --- |
| `RayBatch` | `origin_m[N,3]`, `direction[N,3]`, `t_min_m[N]`, `t_max_m[N]`, `lambda0_m[N]` in float64. IDs for ray, parent, source, medium, sample and coherence group with documented null masks. Integer event depth and active/status arrays. Define finite limits or an explicit unbounded flag. |
| Payload | Tagged radiometric power contribution in W **or** dimensionless relative weight with reference **or** coherent path contribution under a specified field estimator. Store proposal measure, weight normalization, replicate and stream IDs. Coherent payload additionally needs phase reference, optical path residual, transverse basis and complex polarization amplitudes. No conversion by taking a square root of an arbitrary Monte Carlo weight. |
| `PathRecord` | Run, ray, parent, event and branch IDs, sequence, from/to surface and medium, event type, endpoints, directions, physical length, optical path increment, boundary phase, input and output payloads, sampling probability and termination reason. Preserve rejected, absorbed, escaped and truncated totals. Derive compact summaries without changing the estimator. |
| `ReceiverResult` | Detector and plane IDs, response model, observable type, units, source or coherence group, bare reference definition, total, uncertainty, sample and hit counts, path filters and diagnostics. Keep receiver-specific removed contributions separate from actual surface loads. A zero denominator yields an undefined ratio. |

A direction is unit length in propagation order. New intersection distances use metres. Legacy `first_hit` returns a fraction on the closed segment [0,1] or infinity. Convert by segment length and retain contact-at-start and rim rules. Handle zero-length input explicitly. For subsequent bounces track the originating surface and a scale-aware exclusion interval. A numerical origin offset must not add optical path or erase a nearby surface. Maintain stable identity through batching, splitting, compaction and parallel reductions.

### Fields, phase and noise

**Deferred proposal.** These conventions apply to future field work. The current power estimator requires no complex payload. The [standalone reference](docs/coherent-return.md) uses supplied modal coefficients.

A `Field` specifies plane pose, propagation direction, wavelength, medium, coherence group, time and phase reference, transverse basis, amplitude convention and representation. A sampled plane carries grid origin, shape, spacing, quadrature and complex128 amplitudes, for example `E[ny,nx,2]` with x along u and y along v. A modal representation carries basis definition, waist/curvature and complex coefficients. Document truncation, sampling and valid angular range at conversions.

Use the proposed time convention `Re(E exp(−iωt))`. Forward propagation contributes `+2π ΔOPL/λ₀`, with `ΔOPL = ∫ n_phase ds`. Record reflection, coating and Gouy phases separately or inside a specified propagator, exactly once. Track path differences relative to a declared reference before reducing phase modulo 2π. Keep unwrapped changes for motion. Check cancellation for large common paths. Geometric travel, phase optical path, group delay and Gaussian propagation are different quantities. For paraxial coordinates (height, nθ) in a uniform medium the translation matrix has B = L/n, while phase uses nL. State the beam-parameter convention before composing interfaces. See [ABCD conventions](https://www.rp-photonics.com/abcd_matrix.html).

For a paraxial power-normalized field, `∫ E†E dA` is watts and the unit-norm receiver mode u gives `a = ∫ u†E dA` in √W. Use a common plane, wavelength, basis and phase origin. Sum mutually coherent amplitudes before squaring, combine independent groups in power, and require a correlation model for partial coherence. Fields in physical V/m need their own flux conversion. Intensity alone cannot recover a complex amplitude.

A `NoiseSpec` adds a physical perturbation per moving surface, direction/sign, displacement time series or cross-spectral matrix, readout quadrature and a frequency-dependent calibration. Report the optical response first. Convert to equivalent displacement or strain only with a specified interferometer transfer. Declare one- or two-sided spectra, bandwidth, sampling, window and linearization range. Include the synthetic single-return benchmark in [VALIDATION.md](VALIDATION.md) before extending this to arbitrary paths.

### Tolerances and numerical policy

- A `ToleranceSet` is a versioned list of target IDs, parameter paths, local or parent frame, physical units, pivot, perturbation order, signed bounds or probability law, correlation groups, truncation and provenance. Distinguish shared alignment motion from independent manufacturing shifts. Include translation, tilt, decentre, radius, thickness, web, spacing and keep-outs where applicable.
- A `Scenario` resolves those inputs into one consistent realization across all components, paths and receivers. Return the realization or reproducible seed, active constraints, minimum margin, limiting object pair, collision state and reason. Keep nominal, bounded worst case, sampled yield and numerical uncertainty separate. Corner sampling alone is not a proof for nonmonotone geometry.
- A `NumericsPolicy` declares absolute length and relative tolerances, angular and parameter tolerances, contact and tie rules, geometry approximation budget, phase and power targets, refinement and resource limits. Scale predicates by local dimensions and floating-point error. Use stable roots and higher precision or a flagged ambiguous result near unresolved boundaries. Never conflate a solver tolerance with design reserve.
- A clearance result carries a lower bound, optional upper bound with witness, method, model, remaining error, stop reason and status. Positive lower bound proves separation in that model. A strictly negative upper bound establishes protected-volume intrusion. Exact contact uses the specified boundary rule. Zero-straddling, unknown or cap-limited cases lacking a decisive bound require review. Keep legacy `margin_mm >= 0` semantics identifiable when reading old output.

## Backend evaluation

**Recommendation for the next implementation.** Keep NumPy/SciPy as the executable reference and profile a representative end-to-end job. Reduce redundant intersections before measuring a native port. Retain the current overlay while evaluating a depth-aware viewport. No backend has won a benchmark.

### Computation

Python owns orchestration, scene adapters, experiment scripts, numerical references and reporting. Plausible native bottlenecks include batched primitive intersections, mesh traversal and repeated path updates. If profiling justifies it, trial one pure Rust kernel with a thin [PyO3](https://pyo3.rs/main/parallelism) adapter built as an optional extension via [maturin](https://www.maturin.rs/project_layout.html). Keep the core usable in Rust tests without a Python runtime. Avoid moving scientific workflows or wrapping an already fast vector operation without evidence.

Expose capability and version information. Use the same input and output contracts, validate once, and account for copies. Detach from Python only with safe buffer ownership and no interpreter-dependent work. Coordinate native, BLAS and job thread counts. Return structured errors and cancellation, never partial valid-looking numbers. A missing optional extension may select the declared reference backend with a diagnostic. An explicitly requested unsupported backend or failed calculation must surface the error.

Compare wall time including startup, allocation, marshaling and reporting, peak memory, deterministic repeatability, numerical error and wheel maintenance on clean Windows and Linux. Test single-thread and bounded parallel modes. Compare against a tuned vectorized baseline and an established library where appropriate. Require a reviewed benefit on representative jobs, parity on adversarial fixtures and a tested installation path before adoption. Keep a slower reference even if native code wins.

### Windows viewport

| Candidate | Why trial it | Risks and tests |
| --- | --- | --- |
| Current QPainter overlay | Already integrated, lightweight, useful diagnostic projection and fallback | No depth buffer. Handle end-on profiles, device scaling, labels and crowded selection. Establish baseline interaction cost. |
| [VTK with PyVista/Qt](https://docs.pyvista.org/api/plotting/qt_plotting) | Trial first for scientific mesh inspection, picking, clipping planes and overlays in a Qt application | Measure binary footprint, startup, data copies, Qt integration, precision, driver and remote-session behavior. |
| [Qt Quick 3D](https://doc.qt.io/qt-6/qtquick3d-requirements.html) | Candidate for interactive scenes using Qt's graphics abstraction and Direct3D on Windows | Measure QWidget/QML integration work, selection fidelity, graphics fallback, module distribution and license fit. |
| Qt OpenGL widget with custom drawing | Direct control of instancing, camera-relative coordinates and ID picking | Team owns shaders, depth policies, selection, text and driver maintenance. Verify supported Windows graphics contexts. |

Use identical camera paths, CAD scenes and ray overlays. Test orbit, pan, fit, orthographic end view, sectioning, selection through transparent objects and high-DPI labels. Keep scene transforms and picking verification in binary64, rebase display vertices near the camera if needed and measure world-coordinate error against analytical fiducials. Test integrated and discrete graphics plus a remote or software configuration. Reject candidates with wrong selections, unsupported deployment terms or no viable fallback. Compare interaction latency, memory, packaging and maintenance using the [validation protocol](VALIDATION.md). Record the selected trade-off and raw results in a follow-up decision record.
