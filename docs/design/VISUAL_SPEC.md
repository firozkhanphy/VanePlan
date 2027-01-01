# VanePlan — technical drawing design specification

## 1. Product and visual intent

Build a serious Windows-first precision optical engineering workstation, not a web dashboard. Match the sole approved visual reference, `references/01-original-layout.webp`: compact native-desktop layout, cool neutral white/light-gray surfaces, crisp dark text, restrained engineering blue for selected objects and primary application actions, and a technical pencil/ink/CAD illustration style in the interactive viewport. Keep the original image unchanged as a reference. The one explicit visual exception for implementation is red for the unscattered primary beam and green for paths after a scattering event. Preserve this distinction everywhere that paths are shown.

The original mockup is the only aesthetic target. Preserve its pencil-drawing look and blue/white layout; do not reinterpret it as a new visual style. The image is a concept, not a verified application screenshot.

This visual spec supplements the existing desktop optical-trace development brief. It does not replace its functional requirements, scientific contracts, scope or acceptance tests. It does not authorize changes to the headless engine, profile adapter, shared numerical solvers, packaging, main branch or releases. Check current repository instructions and ownership first. Do not undo another agent's uncommitted changes or introduce a renderer rewrite without evidence that it is necessary.

## 2. Desktop layout and interaction

- Menu bar and compact toolbar: standard File/Edit/View/Experiment/Trace/Analysis actions as supported, familiar outline icons, modest separators, clear Run Trace action in blue. Cancel and disabled states must be distinct. Do not add dead controls to match an image.
- Left dock: searchable component hierarchy, stable IDs/readable names, selection and visibility, grouped sources, optics, detectors and construction items. Layer visibility controls are separate from physical enable/disable state. Dock width is adjustable.
- Center: largest area belongs to an interactive orthographic/isometric/perspective bench as supported. Provide fit, orbit, pan, zoom, reference views, measurements, optional grid, global/local axes, normals and paths. Keep viewport controls concise and labels legible; prevent label clutter through selection-dependent detail and visibility controls.
- Right dock: selected component inspector. Group transform, geometry and supported optical properties; keep units next to fields and values aligned. Use the actual coordinate convention and show local axes/normal. Do not introduce unsupported controls or invent an Euler rotation convention.
- Bottom dock: tabbed numerical work area with detector summary, maps, path families, comparison, sampling/ledger and log as supported. Allow resizing or collapsing it to maximize the bench; avoid forcing every result pane to remain visible at once.
- Bottom status bar: current document, scene state, trace status, run identity/settings summary and errors as appropriate. Display only actual values.
- Use fine one-pixel separators, nearly square controls, compact rows, consistent padding and predictable focus indication. Avoid oversized rounded cards, saturated backgrounds, glass effects, neon styling, gradients in application chrome, or excessive decoration. Mild surface shading is permitted on the optical illustrations themselves.
- Prefer Segoe UI on Windows with platform fallback. Use tabular numerals or a readable fixed-width font for dense aligned numerical data where appropriate. No external font assets are required. UI typography should be compact but readable, not miniature. Size in logical pixels and respect OS scaling.

## 3. Semantic theme

Use `theme-tokens.json` as a starting point for a single source of truth for theme colors, tuned to the original reference. These proposed defaults are not exact colors extracted from the reference. Map tokens to the existing Qt stylesheet/palette and viewport rendering as appropriate. Keep blue reserved for UI focus, selection, primary actions and optionally geometry selection outlines. Use semantic red/green only for optical paths and context-appropriate warnings or status indicators, with explicit text/shape cues to avoid ambiguity. Do not recolor the application's blue selected tabs or run button red or green simply because the beams use those colors.

Selection should remain readable on blue-tinted rows. Disabled controls must not look actionable. Check contrast and focus visibility for real rendered controls, not just the reference image. Detector heatmaps need a quantitative color scale with units; do not make a map red or green merely to match the path legend. Preserve underlying values and map coordinates.

## 4. Viewport art direction: technical pencil/CAD illustration

The goal is the original reference's precise grayscale engineering illustration, not photorealistic metallic props, cartoon icons, glowing futuristic equipment or a glossy 3D product render.

- Use light grayscale surfaces, a fine graphite silhouette, finer internal feature edges, subtle directional grayscale shading, restrained contact shadows and occasional fine hatching where it helps distinguish surfaces. Use a white/off-white background and faint gray construction grid. Maintain clean edges when zoomed and rotated; no paper texture, scribbles, depth-of-field or bloom.
- Selectively draw meaningful rims, aperture boundaries, front/back faces, and relevant section edges. Use depth-aware visibility and anti-aliasing; don't let outlines obscure small apertures. Emphasize the selected object with a restrained blue outline, not a full blue recolor.
- Make coordinate arrows and units precise. Distinguish normals, measurement arrows and construction guides from traced rays using shape, gray color and dashed/dotted line patterns.
- Keep component labels short by default (ID and name). Reveal supported parameters on selection or optional annotations. Use unobtrusive white/gray leader callouts with thin dark lines. Avoid overlapping labels and provide controls to hide them.
- All rendered analysis-relevant geometry, ray endpoints and detector surfaces must follow the actual scene poses, dimensions, normals and trace records. Display meshes and illustrative drawings must never determine physical intersections or numerical results.

## 5. Component rendering catalog

Create a reusable procedural display representation for the currently supported objects. These are drawing specifications, not fixed-size bitmap sprites or new physics requirements. A real interactive object should be rendered from its current parameters and local frame, not pasted as a pre-rendered illustration.

| Component | Technical illustration and editable geometry |
| --- | --- |
| TEM00 laser | Simple cylindrical or compact rectangular grayscale housing with a distinct circular launch face. Place the launch marker exactly at the defined launch plane. Draw the forward direction. If enabled and supported, show the calculated launch radius or Gaussian guide with an explicitly illustrative contour. The housing is symbolic unless the model defines it physically. |
| Finite plane mirror | Finite circular reflective face with fine rim and subtle light gray shading. Use actual disk radius, center and normal; identify front/back via normal marker and face treatment. If a body or mount is drawn, distinguish it from the physical interaction surface. |
| Circular absorbing Plate stop | Charcoal/dark-gray annular material, precise inner aperture and outer boundary, actual thickness when nonzero. The opening must be visibly empty; in a zero-thickness case do not imply a modeled finite volume. Render the aperture and local normal faithfully. |
| Terminating detector | Physically accurate active circular sensor disk with an oriented U/V frame. A square illustrative housing may surround it only if visually distinguished from the active disk. Use actual pixel/area data for maps when results exist. Clearly indicate the active front and the inactive back. |
| Construction items | Thin gray axes, dashed guides, faint reference grid, and dimension arrows, always explicitly non-physical. |
| Profile baffles (future, when authorized) | Cylinder, cone, single/double bevel, knife edge and custom profile may use the same style, with geometry generated from the supported profile contract. Show sectional drawings for documentation and editing where useful. Do not add profile editing or alter the engine in the Plate-only desktop milestone. |

Optional mounts and base plates inspired by the original mockup are decorative, not optics. They must be hideable or omitted where they could mislead about clearances or physical scale. Do not assume mount dimensions from the concept artwork.

For component-library icons and help/inspector illustrations, prefer separate editable SVG assets with the same graphite outlines and gray shading. Keep component IDs, names, axes, and supported parameter semantics consistent. Static SVG assets can supplement documentation and selection menus; they are not a substitute for the procedural 3D geometry. If the project later adopts external 3D models, review licensing, units, local frames and separation of visual and analysis geometry before importing them. This package does not contain production-ready SVGs or 3D meshes.

## 6. Beam and path rendering — mandatory color convention

- **Red, solid, strong stroke:** unscattered launch and subsequent specular path segments until the first diffuse scattering event. Display travel arrows. Main beam line weight may be visually emphasized; it is not a quantitative width or intensity measurement.
- **Green, thinner stroke:** segments after the first actual diffuse scattering event, including any subsequent supported specular segments. Use lower opacity or a lighter stroke for unselected sampled paths and a stronger green stroke with arrows for the selected recorded path.
- **Neutral gray, dashed:** construction or alignment guides, clearly labelled as not traced. Do not show a fabricated ray as a computed path.
- Include a small text-and-line legend: Main beam (unscattered); Scattered path (after diffuse scatter); Construction guide. Use line weight, pattern, arrows and explicit event descriptions in addition to color.
- A blocked path must stop at its recorded termination. No invented bounces from perfectly absorbing surfaces or detector backs. An aperture transmission is not a surface reflection. Display only actual stored representative paths when showing computed path families; distinguish the representative path from a selected pixel if they differ.
- Detector result tables, maps, uncertainty and ledger come from the engine's immutable run result, not from rendered path count, line opacity, artwork, or colors. A selected path should not change totals. Missing sampled events and stale results must be visible and accurately described.

## 7. Engineering implementation and acceptance

1. Inspect the live branch, existing Qt widgets, viewport renderer, desktop state and current task ownership. Reuse them where feasible. Centralize semantic theme values and share drawing primitives instead of scattering hard-coded colors or duplicating geometry code. Preserve legacy workflows, files and accessibility.
2. Implement the same folded-mirror scene through the real editable workflow and real optical-trace API. Use the original development brief's actual geometry and expected scale checks, not the mockup's synthetic data and dimensions.
3. Produce actual application screenshots of the populated setup, selected mirror or stop, selected recorded scattered path, and detector comparison. Record window size, display scale, platform, source revision and settings; distinguish offscreen captures from interactive Windows verification. Check at laptop size and 100%, 125%, 150% scaling where available.
4. Visually confirm the original approved blue/white layout and grayscale pencil style, with red main paths and green scattered paths. Verify that label placement, small apertures, active faces and selected outlines remain legible as the camera rotates and zooms. Check that results do not crowd out the viewport and that controls fit, resize and have keyboard focus.
5. Test path classification, scene edits and real geometry rendering, selection linkage, visibility toggles and detector-map correctness. Run the existing targeted desktop tests, full suite and smoke test specified in the development brief. Record untested platforms and any deviations. Do not claim a mockup is an executed screenshot or claim the style has passed a test that was not run.
6. Push meaningful checkpoint commits and a durable handoff with remaining work. If the design work overlaps the in-progress desktop assignment, integrate it in that task under its existing owner or schedule a separate follow-up after the existing PR; never create competing writers for the same files. No merging or release without maintainer approval.
