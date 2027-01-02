# VanePlan visual design handoff

The maintainer selected the original blue-and-white mockup as the sole visual reference. The [implementation handoff](IMPLEMENTATION.md) describes the integrated workstation, operational controls, measured performance and remaining verification. The [screenshots](screenshots/) are captures of the running application.

## Authoritative reference

`references/01-original-layout.webp` is the sole approved visual reference. Preserve its compact native desktop layout, white/light-gray panels, restrained blue UI accents, graphite pencil/CAD-style component illustrations, original component silhouettes, subtle grayscale shading, and technical drawing aesthetic. Inspect it at full size before implementing.

The image is deliberately unchanged. One previously specified functional color convention remains an explicit exception to its appearance: the primary unscattered optical path is red and scattered paths are green, as defined in `VISUAL_SPEC.md` and `theme-tokens.json`. Do not recolor the rest of the UI or make the component drawings glossy or photorealistic. The displayed numbers, geometry, controls and optical paths are illustrative, not scientific reference data.

## Implementation documents

- `VISUAL_SPEC.md`: design, interaction, rendering and acceptance requirements. The original image governs the aesthetic; written requirements govern scientific behavior and the explicit ray-color exception.
- `theme-tokens.json`: proposed initial semantic color and spacing values. Tune them against the sole reference and validate contrast in Qt; they are not exact sampled colors.

## Agent assignment

Read `VISUAL_SPEC.md`, inspect the original image, and reconcile with the live VanePlan repository. Preserve ongoing work, assign a single writer to overlapping desktop files, and implement this visual direction within the established optical-trace workflow. The reference is not an asset to paste into the viewport. Generate interactive component geometry from the authoritative scene, and use real simulation results for paths and detector maps.

When incorporating this package into the repository, place the specification, token file and single reference together under a dedicated design documentation directory (for example `docs/design/`). Follow AGENTS.md and record the actual implementation revision and remaining limitations in the relevant handoff. Replace superseded design references and links rather than keeping conflicting visual targets. No merge or release authorization is implied.
