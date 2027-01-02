"""Opt-in detector-directed (NEE) estimator for direct single-scatter Lambertian transfer.

This module estimates the expected power and spatial pixel distribution for paths of the form:
    Laser -> [<= max_specular specular reflections]* -> Lambertian face -> Detector (direct LOS)

It uses uniform area sampling on each finite circular Detector with independent scrambled Sobol
streams. Estimator outputs are kept strictly separate from optical_trace.trace() physical ray
branches, path families, and the physical energy ledger so contributions are never double-counted.

Unsupported path classes (reported explicitly in every result):
  - Unscattered / purely specular paths (scatter_order == 0); use optical_trace.trace().
  - Specular reflections after scattering (e.g. L -> diffuse -> specular -> D).
  - Multi-scatter paths (scatter_order >= 2).
  - Scattering from Absorber / Plate / ProfileBaffle faces (currently perfectly absorbing).
"""

from __future__ import annotations

import hashlib
import json
import math
import platform
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np
import scipy
from scipy.stats import qmc

import baffle_profile
import bench

from .model import MODEL, Absorber, Detector, Mirror, Scene, Settings
from .result import _pixel_area, _pixels, estimate
from .transport import _disk, _nearest, launch

ESTIMATOR_SCHEMA = "vaneplan.detector-nee/1"
_NEE_DOMAIN_TAG = 0x4E4545  # ASCII "NEE", separates streams even when seeds match
_MAX_TOTAL_ORDER = 20  # caps per-(replicate, detector, face) Sobol draw at 2^20 points


@dataclass(frozen=True)
class DetectorEstimatorSettings:
    """Configuration for uniform detector-area next-event estimation."""

    samples_per_hit: int = 1
    seed: int | None = None

    def __post_init__(self):
        sph = self.samples_per_hit
        if type(sph) is not int or sph < 1 or sph > 64 or (sph & (sph - 1)) != 0:
            raise ValueError("samples_per_hit must be a power-of-two integer in [1, 64]")
        if self.seed is not None and (
            type(self.seed) is not int or not 0 <= self.seed <= 2**32 - 1
        ):
            raise ValueError("seed must be None or an integer in [0, 2**32 - 1]")


def _digest(obj: Any) -> str:
    serialized = json.dumps(obj, sort_keys=True, allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(serialized.encode()).hexdigest()


def _stream_key_int(label: str) -> int:
    return int.from_bytes(hashlib.sha256(label.encode("utf-8")).digest()[:8], "big")


def _nee_revision() -> str:
    files = [
        Path(__file__).with_name(f)
        for f in ("__init__.py", "model.py", "transport.py", "result.py", "nee.py")
    ]
    files.extend((Path(bench.__file__), Path(baffle_profile.__file__)))
    return _digest({f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in files})


def _surface_snapshot(surface: Any) -> dict[str, Any]:
    from dataclasses import asdict as _asdict

    if isinstance(surface, Absorber) and type(surface.plate) is baffle_profile.ProfileBaffle:
        return dict(
            kind="Absorber",
            id=surface.id,
            geometry="profile",
            baffle=surface.plate.to_dict(),
        )
    return dict(kind=type(surface).__name__, **_asdict(surface))


def _sample_detector_disk(
    detector: Detector,
    launch_ids: np.ndarray,
    total_order: int,
    samples_per_hit: int,
    sobol_seed: int,
    perm_seed: int,
) -> np.ndarray:
    """Draw uniform-area points on detector.frame from a block-permuted scrambled Sobol net.

    Randomly permuting the dyadic blocks breaks the van der Corput index correlation that
    otherwise couples separate Sobol generators indexed by the same launch_ids.
    """
    sobol = qmc.Sobol(2, scramble=True, bits=30, seed=sobol_seed)
    uv = sobol.random_base2(total_order) + 2.0**-31
    n_blocks = len(uv) // samples_per_hit
    perm = np.random.default_rng(perm_seed).permutation(n_blocks)
    uv = uv.reshape(n_blocks, samples_per_hit, 2)[perm][launch_ids]
    radius = detector.radius_mm * np.sqrt(uv[..., 0])
    angle = (2.0 * math.pi) * uv[..., 1]
    f = detector.frame
    c = np.asarray(f.center_mm, dtype=float)
    u_ax = np.asarray(f.u, dtype=float)
    v_ax = np.asarray(f.v, dtype=float)
    pts = (
        c[None, None, :]
        + (radius * np.cos(angle))[..., None] * u_ax[None, None, :]
        + (radius * np.sin(angle))[..., None] * v_ax[None, None, :]
    )
    return pts.reshape(-1, 3)


def _visible_mask(
    surfaces: tuple,
    source_id: str,
    detector_id: str,
    origins: np.ndarray,
    targets: np.ndarray,
    directions: np.ndarray,
    distances: np.ndarray,
) -> np.ndarray:
    """Return boolean visibility mask on finite segment (origins, targets)."""
    n = len(origins)
    visible = np.ones(n, dtype=bool)
    if n == 0:
        return visible
    eps = np.finfo(float).eps
    scale = np.maximum(1.0, np.max(np.abs(origins), axis=1))
    for occ in surfaces:
        if occ.id == source_id or occ.id == detector_id:
            continue
        active = np.flatnonzero(visible)
        if active.size == 0:
            break
        o_sub = origins[active]
        d_sub = directions[active]
        t_lim = distances[active]
        if isinstance(occ, Absorber):
            # Test the exact finite segment [origin, target] against Plate or ProfileBaffle.
            t_frac = bench.first_hit(occ.plate, o_sub, targets[active])
            visible[active[np.isfinite(t_frac)]] = False
        else:
            t_occ = _disk(occ, o_sub, d_sub)
            hit = np.isfinite(t_occ)
            if not np.any(hit):
                continue
            tol = 64.0 * eps * np.maximum(scale[active], np.minimum(t_occ, t_lim))
            coincident = hit & (
                (t_occ <= tol) | (np.abs(t_occ - t_lim) <= tol)
            )
            if np.any(coincident):
                raise ValueError(
                    f"Unresolved coincident surface {occ.id!r} on detector-directed shadow ray."
                )
            blocked = hit & (t_occ > tol) & (t_occ < t_lim - tol)
            visible[active[blocked]] = False
    return visible


def _evaluate_detector_connection(
    scene: Scene,
    settings: Settings,
    estimator: DetectorEstimatorSettings,
    replicate: int,
    det_base_seed: int,
    detector: Detector,
    source_obj: Mirror,
    side: str,
    specular_depth: int,
    launch_ids: np.ndarray,
    points: np.ndarray,
    normal: np.ndarray,
    diffuse_weight_w: float,
    total_order: int,
) -> tuple[float, np.ndarray, np.ndarray, int, int, int, int]:
    """Evaluate direct Lambertian-to-detector NEE for one illuminated Mirror face batch."""
    sph = estimator.samples_per_hit
    cand_count = len(launch_ids) * sph
    n_pix = detector.pixels * detector.pixels
    if cand_count == 0 or diffuse_weight_w <= 0.0:
        return 0.0, np.zeros(n_pix, dtype=float), np.zeros(n_pix, dtype=np.int64), 0, 0, 0, 0

    label = f"{detector.id}|{source_obj.id}|{side}|{specular_depth}"
    seq = np.random.SeedSequence([det_base_seed, _stream_key_int(label)])
    sobol_seed, perm_seed = (int(x) for x in seq.generate_state(2))
    det_pts = _sample_detector_disk(
        detector, launch_ids, total_order, sph, sobol_seed, perm_seed
    )
    src_pts = np.repeat(points, sph, axis=0)

    delta = det_pts - src_pts
    dist2 = np.einsum("ij,ij->i", delta, delta)
    dist = np.sqrt(dist2)
    nonzero = dist > 0.0
    w_hat = np.zeros_like(delta)
    w_hat[nonzero] = delta[nonzero] / dist[nonzero, None]

    cos_s = w_hat @ normal
    cos_d = -(w_hat @ np.asarray(detector.frame.normal, dtype=float))
    in_hemi = nonzero & (cos_s > 0.0) & (cos_d > 0.0)
    hemi_idx = np.flatnonzero(in_hemi)
    hemi_count = int(hemi_idx.size)
    if hemi_count == 0:
        return 0.0, np.zeros(n_pix, dtype=float), np.zeros(n_pix, dtype=np.int64), cand_count, 0, 0, 0

    vis_sub = _visible_mask(
        scene.surfaces,
        source_obj.id,
        detector.id,
        src_pts[hemi_idx],
        det_pts[hemi_idx],
        w_hat[hemi_idx],
        dist[hemi_idx],
    )
    vis_idx = hemi_idx[vis_sub]
    vis_count = int(vis_idx.size)
    blocked_count = hemi_count - vis_count
    if vis_count == 0:
        return (
            0.0,
            np.zeros(n_pix, dtype=float),
            np.zeros(n_pix, dtype=np.int64),
            cand_count,
            hemi_count,
            0,
            blocked_count,
        )

    # Uniform disk pdf_A = 1 / A_det cancels A_det in:
    # W = (P_inc * diffuse / M) * (1 / pi) * cos_s * cos_d * A_det / dist^2
    # Since A_det = pi * R^2, A_det / pi = R^2 (mm^2 / mm^2 dimensionless).
    prefactor = (diffuse_weight_w / sph) * (detector.radius_mm * detector.radius_mm)
    weights = prefactor * (cos_s[vis_idx] * cos_d[vis_idx]) / dist2[vis_idx]

    bins = _pixels(detector, det_pts[vis_idx])
    pix_w = np.bincount(bins, weights=weights, minlength=n_pix)
    pix_hits = np.bincount(bins, minlength=n_pix).astype(np.int64)
    return float(weights.sum()), pix_w, pix_hits, cand_count, hemi_count, vis_count, blocked_count


def estimate_direct_scatter(
    scene: Scene,
    settings: Settings = Settings(),
    *,
    estimator: DetectorEstimatorSettings = DetectorEstimatorSettings(),
) -> dict[str, Any]:
    """Estimate direct single-scatter Lambertian detector power via uniform detector-area NEE."""
    if not isinstance(scene, Scene) or not isinstance(settings, Settings):
        raise TypeError("Expected optical_trace.Scene and optical_trace.Settings")
    if not isinstance(estimator, DetectorEstimatorSettings):
        raise TypeError("Expected DetectorEstimatorSettings")

    sph = estimator.samples_per_hit
    total_order = settings.order + sph.bit_length() - 1
    if total_order > _MAX_TOTAL_ORDER:
        raise ValueError(
            f"order + log2(samples_per_hit) = {total_order} exceeds limit {_MAX_TOTAL_ORDER}"
        )

    snapshot = dict(
        model=MODEL,
        laser=asdict(scene.laser),
        surfaces=[_surface_snapshot(s) for s in scene.surfaces],
    )
    snapshot = json.loads(json.dumps(snapshot, allow_nan=False))

    est_seed = settings.seed if estimator.seed is None else estimator.seed
    launch_seeds = [
        int(child.generate_state(1)[0])
        for child in np.random.SeedSequence(settings.seed).spawn(settings.replicates)
    ]
    detectors = [s for s in scene.surfaces if isinstance(s, Detector)]
    mirrors = [s for s in scene.surfaces if isinstance(s, Mirror)]
    det_seeds: dict[str, list[int]] = {}
    for d in detectors:
        d_seq = np.random.SeedSequence([est_seed, _NEE_DOMAIN_TAG, _stream_key_int(d.id)])
        det_seeds[d.id] = [int(c.generate_state(1)[0]) for c in d_seq.spawn(settings.replicates)]

    rep_count = settings.replicates
    det_rep_w = {d.id: np.zeros(rep_count, dtype=float) for d in detectors}
    det_pix_w = {d.id: np.zeros(d.pixels * d.pixels, dtype=float) for d in detectors}
    det_pix_hits = {d.id: np.zeros(d.pixels * d.pixels, dtype=np.int64) for d in detectors}
    det_counts = {d.id: [0, 0, 0, 0] for d in detectors}  # cand, hemi, vis, blocked
    src_stats: dict[str, dict[str, Any]] = {d.id: {} for d in detectors}
    emitted_scatter_w = np.zeros(rep_count, dtype=float)

    def ensure_src(det_id: str, src_key: str) -> dict[str, Any]:
        bucket = src_stats[det_id]
        if src_key not in bucket:
            bucket[src_key] = {
                "watts": np.zeros(rep_count, dtype=float),
                "counts": [0, 0, 0, 0],
            }
        return bucket[src_key]

    for rep_i, l_seed in enumerate(launch_seeds):
        root, _ = launch(scene.laser, settings, l_seed)
        if not root.weight:
            continue

        def visit_specular(last, reflections: int):
            which, distance = _nearest(scene.surfaces, last)
            for index in np.unique(which):
                if index < 0:
                    continue
                obj = scene.surfaces[index]
                if not isinstance(obj, Mirror):
                    continue
                rows = np.flatnonzero(which == index)
                f = obj.frame
                front = last.outgoing[rows] @ f.normal < 0
                for side, subset, sign in (("front", rows[front], 1), ("back", rows[~front], -1)):
                    if not len(subset):
                        continue
                    ids = last.samples[subset]
                    direction = last.outgoing[subset]
                    point = last.points[subset] + distance[subset, None] * direction
                    normal = sign * np.asarray(f.normal, dtype=float)
                    face = getattr(obj, side)

                    if face.diffuse:
                        diff_w = last.weight * face.diffuse
                        emitted_scatter_w[rep_i] += len(ids) * diff_w
                        src_key = f"{obj.id}:{side}"
                        for det in detectors:
                            w_sum, p_w, p_h, c_n, h_n, v_n, b_n = _evaluate_detector_connection(
                                scene,
                                settings,
                                estimator,
                                rep_i,
                                det_seeds[det.id][rep_i],
                                det,
                                obj,
                                side,
                                reflections,
                                ids,
                                point,
                                normal,
                                diff_w,
                                total_order,
                            )
                            det_rep_w[det.id][rep_i] += w_sum
                            det_pix_w[det.id] += p_w
                            det_pix_hits[det.id] += p_h
                            dc = det_counts[det.id]
                            dc[0] += c_n
                            dc[1] += h_n
                            dc[2] += v_n
                            dc[3] += b_n
                            sb = ensure_src(det.id, src_key)
                            sb["watts"][rep_i] += w_sum
                            sc = sb["counts"]
                            sc[0] += c_n
                            sc[1] += h_n
                            sc[2] += v_n
                            sc[3] += b_n

                    if face.specular and reflections < settings.max_specular:
                        from .transport import Event

                        reflected = direction - 2 * np.outer(direction @ normal, normal)
                        reflected /= np.linalg.norm(reflected, axis=1)[:, None]
                        visit_specular(
                            Event(
                                obj.id,
                                side,
                                "specular",
                                ids,
                                point,
                                reflected,
                                last.weight * face.specular,
                            ),
                            reflections + 1,
                        )

        visit_specular(root, 0)

    det_out = {}
    notes = [
        "Direct single-scatter Lambertian estimator only; unscattered (scatter_order == 0) "
        "power must be read from optical_trace.trace()."
    ]
    if not scene.laser.power_w:
        notes.append("Laser off.")
    elif not emitted_scatter_w.any():
        notes.append("No illuminated diffuse Mirror face received sampled laser power.")
    if len(mirrors) > 1 and any(
        getattr(m, side).specular > 0.0 for m in mirrors for side in ("front", "back")
    ):
        notes.append(
            "Multiple mirrors present: specular-after-scatter paths (e.g. diffuse -> specular -> D) "
            "are excluded from this direct single-scatter estimator."
        )

    for det in detectors:
        n = det.pixels
        area = _pixel_area(det)
        total_pix = (det_pix_w[det.id] / rep_count).reshape(n, n)
        rep_w = det_rep_w[det.id]
        est = estimate(rep_w)
        if not np.isclose(float(total_pix.sum()), est["power_w"], rtol=1e-10, atol=1e-18):
            raise ArithmeticError(f"NEE pixel map mismatch on detector {det.id!r}")
        if np.any((area <= 0.0) & (total_pix > 0.0)):
            raise ArithmeticError(f"NEE contribution in zero-area pixel on detector {det.id!r}")
        irradiance = np.divide(total_pix, area, out=np.zeros_like(total_pix), where=area > 0.0)
        cand_n, hemi_n, vis_n, blk_n = det_counts[det.id]
        if vis_n == 0:
            notes.append(
                f"{det.id} has no visible sampled NEE connections. "
                "This does not establish zero physical transmission."
            )
        det_out[det.id] = {
            **est,
            "candidate_connections": cand_n,
            "in_hemisphere_connections": hemi_n,
            "visible_connections": vis_n,
            "blocked_connections": blk_n,
            "pixel_w": total_pix.tolist(),
            "pixel_visible_connections": det_pix_hits[det.id].reshape(n, n).tolist(),
            "area_m2": area.tolist(),
            "irradiance_w_m2": np.where(area > 0.0, irradiance, None).tolist(),
            "overflow_w": 0.0,
            "by_source_surface": {
                sk: {
                    **estimate(sb["watts"]),
                    "candidate_connections": sb["counts"][0],
                    "in_hemisphere_connections": sb["counts"][1],
                    "visible_connections": sb["counts"][2],
                    "blocked_connections": sb["counts"][3],
                }
                for sk, sb in sorted(src_stats[det.id].items())
            },
        }

    return {
        "model": MODEL,
        "estimator_schema": ESTIMATOR_SCHEMA,
        "estimator_type": "detector_directed_uniform_disk_nee",
        "counts_as_physical_ledger": False,
        "physical_ledger_note": (
            "Estimator contributions are statistical expectations for direct single-scatter "
            "Lambertian transfer only. They are not physical ray branches, must never be added "
            "to optical_trace.trace() detected power or energy-ledger sinks, and do not replace "
            "recorded physical ancestry."
        ),
        "supported_path_class": (
            "L -> [<=max_specular specular]* -> lambertian -> Detector (direct line of sight)"
        ),
        "unsupported_paths": [
            "Unscattered / purely specular paths (scatter_order == 0); use optical_trace.trace().",
            "Specular reflections after scattering (e.g. L -> diffuse -> specular -> D).",
            "Multi-scatter paths (scatter_order >= 2).",
            "Scattering from Absorber / Plate / ProfileBaffle faces (currently perfectly absorbing).",
        ],
        "scene": snapshot,
        "scene_sha256": _digest(snapshot),
        "settings": asdict(settings),
        "estimator_settings": asdict(estimator),
        "samples_per_replicate": 2**settings.order,
        "detector_samples_per_hit": sph,
        "launch_scramble_seeds": launch_seeds,
        "estimator_seed": est_seed,
        "engine_sha256": _nee_revision(),
        "software": {
            "python": platform.python_version(),
            "numpy": np.__version__,
            "scipy": scipy.__version__,
            "platform": platform.system(),
        },
        "uncertainty": (
            "Standard error of independent replicate power estimates. "
            "Null for zero observations or one replicate. "
            "Zero sampled visible connections do not establish extinction."
        ),
        "source_scattered_power_w": estimate(emitted_scatter_w),
        "detectors": det_out,
        "diagnostics": notes,
    }


def compare_estimators(
    scene: Scene,
    settings: Settings = Settings(),
    *,
    estimator: DetectorEstimatorSettings = DetectorEstimatorSettings(),
) -> dict[str, Any]:
    """Run forward trace() and detector-directed NEE on matched launch seeds and compare efficiency."""
    from . import trace

    t0 = time.perf_counter()
    fwd = trace(scene, settings)
    t_fwd = time.perf_counter() - t0

    t1 = time.perf_counter()
    nee = estimate_direct_scatter(scene, settings, estimator=estimator)
    t_nee = time.perf_counter() - t1

    mirrors = tuple(s for s in scene.surfaces if isinstance(s, Mirror))
    post_scatter_specular_possible = (
        settings.max_specular > 0
        and len(mirrors) > 1
        and any(getattr(m, side).specular > 0.0 for m in mirrors for side in ("front", "back"))
        and any(getattr(m, side).diffuse > 0.0 for m in mirrors for side in ("front", "back"))
    )
    path_class_caveat = (
        "Multiple mirrors with specular and diffuse faces are present (max_specular > 0): "
        "forward trace() by_scatter_order[1] includes post-scatter specular paths "
        "(L -> diffuse -> specular -> D) that direct-LOS NEE excludes. "
        "paired_z_score and difference_nee_minus_forward_w are not apples-to-apples "
        "if those paths reach a detector."
        if post_scatter_specular_possible
        else None
    )
    comp_notes = [path_class_caveat] if path_class_caveat is not None else []

    comparison = {}
    for det_id, n_det in nee["detectors"].items():
        f_det = fwd["detectors"][det_id]["by_scatter_order"][1]
        fw = np.asarray(f_det["replicate_w"], dtype=float)
        nw = np.asarray(n_det["replicate_w"], dtype=float)
        diff = nw - fw
        d_est = estimate(diff)
        se_f = f_det["standard_error_w"]
        se_n = n_det["standard_error_w"]
        z = (
            float(d_est["power_w"] / d_est["standard_error_w"])
            if d_est["standard_error_w"] not in (None, 0.0)
            else None
        )
        vrf = (
            float((se_f / se_n) ** 2)
            if (se_f is not None and se_n is not None and se_n > 0.0)
            else None
        )
        fom = (
            float((se_f * se_f * t_fwd) / (se_n * se_n * t_nee))
            if (vrf is not None and t_nee > 0.0)
            else None
        )
        comparison[det_id] = {
            "forward_power_w": f_det["power_w"],
            "forward_standard_error_w": se_f,
            "forward_hits": f_det["hits"],
            "nee_power_w": n_det["power_w"],
            "nee_standard_error_w": se_n,
            "nee_visible_connections": n_det["visible_connections"],
            "difference_nee_minus_forward_w": d_est["power_w"],
            "paired_standard_error_w": d_est["standard_error_w"],
            "paired_z_score": z,
            "variance_reduction_factor": vrf,
            "fom_ratio_vs_forward": fom,
            "path_class_caveat": path_class_caveat,
        }

    return {
        "forward_runtime_s": t_fwd,
        "nee_runtime_s": t_nee,
        "direct_los_path_class_match": not post_scatter_specular_possible,
        "path_class_caveat": path_class_caveat,
        "diagnostics": comp_notes,
        "forward": fwd,
        "nee": nee,
        "comparison": comparison,
    }
