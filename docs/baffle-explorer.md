# Explore baffle designs

Use the [desktop application from source](../README.md#start-with-the-optical-bench) to compare a lower bound on science-beam clearance against estimated diffuse power reaching a receiver. The released v0.3.0 ZIP predates this view.

## Try the demonstration bench

1. Choose **Example**, select **Aperture 1** and open **Baffle sweep**. Use **4,096** samples per pair.
2. Keep azimuth from −45° to +45° in 5° steps and scales 0.95, 1 and 1.05. Tick **Match area**, then choose **Sweep**. This compares 171 candidates in the background. Once it finishes, the explorer opens and inspection and filtering reuse its results.
3. Click a symbol or select a table row. Use the arrow keys in the table for adjacent rows. Hover to inspect coordinates. Repeat clicks in a cluster to cycle through nearby points.
4. Find the rectangle at −30°, scale 1.05. The example below uses the v0.3.0 engine with seed 17. It estimates 13.422 nW compared with 105.14 nW for the current design, with a clearance lower bound of +0.98451 mm. Identify designs by geometry, angle and scale. Row numbers and clearance results may change between solver versions.

![Synthetic demonstration sweep with a rectangular candidate selected in both plot and table](design-space.png)

## Work during a calculation

The bench analyses the committed scene when it opens and after edits or a change to **Samples**. You can start **Sweep** immediately. If analysis is still running, the sweep waits for the matching comparison. Starting the same sweep again reuses the pending or completed calculation.

Orbit, pan, zoom or switch tabs while the solver runs. The top strip shows the calculation phase, workload and elapsed wall time. The moving indicator signals activity. The solver supplies no completion percentage. During a sweep the metrics and rays still describe the committed bench. Editing the scene or changing sampling clears those results until the new analysis completes.

![A 65,536-sample sweep in progress on the synthetic bench](sweep-running.png)

- **Cancel** discards the active calculation and any queued sweep. No partial rows are shown. A completed bench analysis remains available when you cancel just the sweep. [See the cancelled state](sweep-cancelled.png).
- **Retry** starts a fresh attempt. After an input error, correct the scene or sweep settings first. Changing the selected component or the sweep settings discards the corresponding sweep. Run **Sweep** again for the new inputs.
- **Save as** saves the committed geometry even while calculations are running. **Export** needs a completed analysis and writes its numerical report without recalculating. Closing the window stops the worker after the usual unsaved-changes check.

## Decide which candidates to check

Click any table heading for ascending order, again for descending order and a third time to restore solver order. Angles, scales, aperture half sizes (U then V), clearance bounds and power use unrounded values. Power uses one common unit internally and keeps no-hit rows last in both directions. The candidate number stays tied to the original sweep through sorting, filtering, preview and application. The same headings work on the bench tab. CSV always retains the full solver order.

- **Horizontal position** gives the minimum clearance lower bound after reserve across enabled beam legs and baffles. The dashed line marks zero mm. Greater clearance is to the right.
- **Vertical position** gives estimated direct receiver power summed over enabled sources. Lower is preferable. Switch between logarithmic and linear power to inspect weak signals or compare absolute differences.
- **Shape** identifies the opening. Filled teal symbols pass the clearance check. Hollow amber symbols are unresolved. Crossed red symbols indicate an explicit solver violation. A negative lower bound alone leaves the result unresolved. A geometric violation does not quantify optical clipping.
- **Current** marks the committed scene when the receiver analysis is available at the same sample count and seed. The percentage uses the current receiver power as denominator. The CSV field `relative_to_removed` instead uses the power with the swept plate removed. A missing comparison or zero-hit estimate suppresses the percentage.
- **No hits** has its own strip below both power scales. No positive contribution was sampled. Nonzero transmission may still exist. Increase **Samples** and repeat the sweep before relying on a weak result.
- **Frontier only** shows the violet-ringed trade-offs. Across the complete sweep, another eligible design would have to provide at least as much clearance and at most as much estimated power, with a strict improvement in at least one, to displace a candidate. Exact ties remain. Eligibility requires clear status, positive sampled power and no reported refinement failure. The original solver provides no convergence flag. Filters do not redefine this set.

The frontier compares sampled estimates and clearance bounds on a finite grid. Statistical significance and a continuous optimum remain unestablished. Check close finalists at higher sampling and use fresh scrambles in the Python workflow. Increasing optical sampling cannot resolve a numerical clearance ambiguity.

## Preview and apply

Choose **Preview in 3D** to inspect the unapplied geometry. Orbit, pan or zoom as in the bench. Select another table row to change the preview. The viewport draws the prescribed beams and candidate geometry with no cached scatter paths. The diagram in the inspector shows the plate face in local coordinates. Its dimensions are half sizes along U and V in mm.

![Unapplied rectangular candidate in the geometry-only 3D preview](geometry-preview.png)

- **Cancel preview** or **Esc** returns to the plot without editing the scene, its analysis or undo history.
- **Apply design** commits a clear candidate and recalculates the bench. Use **Undo** to restore the previous scene. Review both **Beam clearance** and **Light transfer** before saving.
- **Back to bench** clears the filters and restores the complete table. **Explore** reopens the existing results. Changing the selected component, scene, sweep settings or sample count invalidates them.
- **Export CSV** always preserves the complete sweep in solver order, including filtered rows. Save the original bench separately to reproduce the study.
