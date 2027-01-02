"""Headless power transport for a single laser in air. No GUI or implicit scene conversion."""

import hashlib
import json
import platform
from dataclasses import asdict
from pathlib import Path

import numpy as np
import scipy

import baffle_profile
import bench

from .illumination import (
    ILLUMINATION_SCHEMA,
    BaffleDiagnostics,
    IlluminationTracker,
    resolve_diagnostics_config,
)
from .model import MODEL, Absorber, Detector, Face, Frame, Laser, Mirror, Scene, Settings
from .nee import (
    ESTIMATOR_SCHEMA,
    DetectorEstimatorSettings,
    compare_estimators,
    estimate_direct_scatter,
)
from .overlap import (
    OVERLAP_SCHEMA,
    OverlapAccumulator,
    SpatialOverlap,
    compare_spatial_overlap,
)
from .result import Ledger
from .transport import propagate


def _surface_snapshot(surface):
    if isinstance(surface, Absorber) and type(surface.plate) is baffle_profile.ProfileBaffle:
        return dict(
            kind="Absorber",
            id=surface.id,
            geometry="profile",
            baffle=surface.plate.to_dict(),
        )
    return dict(kind=type(surface).__name__, **asdict(surface))


def scene_from_snapshot(snapshot: dict) -> Scene:
    """Reconstruct only this trace model. Never infer optical components from a bench file."""
    if not isinstance(snapshot, dict):
        raise ValueError("Expected an optical trace scene with model " + MODEL)
    if snapshot.get("model") != MODEL or set(snapshot) != {"model", "laser", "surfaces"}:
        raise ValueError("Expected an optical trace scene with model " + MODEL)
    laser = dict(snapshot["laser"])
    laser["frame"] = Frame(**laser["frame"])
    objects = []
    for surface in snapshot["surfaces"]:
        if not isinstance(surface, dict) or "kind" not in surface:
            raise ValueError("Each optical surface must be a JSON object with a kind")
        data = dict(surface)
        kind = data.pop("kind")
        if kind == "Absorber":
            if "geometry" not in data:
                if set(data) != {"id", "plate"}:
                    raise ValueError("Expected id and plate for a Plate absorber")
                data["plate"] = bench.Plate(**data["plate"])
                objects.append(Absorber(**data))
            elif data.get("geometry") == "profile":
                if set(data) != {"id", "geometry", "baffle"}:
                    raise ValueError("Expected id, geometry and baffle for a profile absorber")
                baffle = baffle_profile.ProfileBaffle.from_dict(data["baffle"])
                objects.append(Absorber(data["id"], baffle))
            else:
                raise ValueError(f"Unsupported absorber geometry {data.get('geometry')!r}")
        elif kind in ("Detector", "Mirror"):
            data["frame"] = Frame(**data["frame"])
            if kind == "Mirror":
                for side in ("front", "back"):
                    data[side] = Face(**data[side])
                objects.append(Mirror(**data))
            else:
                objects.append(Detector(**data))
        else:
            raise ValueError(f"Unknown optical surface {kind}")
    return Scene(Laser(**laser), tuple(objects))


def _digest(obj):
    serialized = json.dumps(obj, sort_keys=True, allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(serialized.encode()).hexdigest()


def _revision():
    # Fingerprint the actual solver, including installed copies without a Git checkout.
    files = [
        Path(__file__).with_name(f)
        for f in (
            "__init__.py",
            "model.py",
            "transport.py",
            "result.py",
            "illumination.py",
            "overlap.py",
        )
    ]
    files.extend((Path(bench.__file__), Path(baffle_profile.__file__)))
    return _digest({f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in files})


def trace(
    scene: Scene,
    settings: Settings = Settings(),
    *,
    baffle_diagnostics: bool | BaffleDiagnostics | None = False,
    overlap: SpatialOverlap | None = None,
) -> dict:
    """Return a JSON-ready optical trace. One physical cosine child per first diffuse split."""
    if not isinstance(scene, Scene) or not isinstance(settings, Settings):
        raise TypeError("Expected optical_trace.Scene and optical_trace.Settings")
    diag_cfg = resolve_diagnostics_config(baffle_diagnostics)
    overlap_acc = OverlapAccumulator(scene, settings, overlap) if overlap is not None else None
    snapshot = dict(
        model=MODEL,
        laser=asdict(scene.laser),
        surfaces=[_surface_snapshot(s) for s in scene.surfaces],
    )
    snapshot = json.loads(json.dumps(snapshot, allow_nan=False))
    seeds = [
        int(child.generate_state(1)[0])
        for child in np.random.SeedSequence(settings.seed).spawn(settings.replicates)
    ]
    ledger = Ledger(scene, settings)
    tracker = (
        IlluminationTracker(scene, settings, snapshot, diag_cfg)
        if diag_cfg is not None
        else None
    )
    for i, seed in enumerate(seeds):
        def _record(path, rep=i):
            ledger.record(rep, path)
            if overlap_acc is not None:
                overlap_acc.record(rep, path)

        if tracker is not None:
            propagate(
                scene,
                settings,
                seed,
                _record,
                absorber_callback=lambda path, meta, rep=i: tracker.record(rep, path, meta),
            )
        else:
            propagate(scene, settings, seed, _record)
    out = dict(
        model=MODEL,
        scene=snapshot,
        scene_sha256=_digest(snapshot),
        settings=asdict(settings),
        samples_per_replicate=2**settings.order,
        scramble_seeds=seeds,
        engine_sha256=_revision(),
        software=dict(
            python=platform.python_version(),
            numpy=np.__version__,
            scipy=scipy.__version__,
            platform=platform.system(),
        ),
        medium="air (n=1)",
        polarization="linear launch reference only, polarization-independent faces",
        launch_radius_mm=(scene.laser.radius_mm(0) if settings.launch == "gaussian" else 0),
        propagation=(
            "paraxial TEM00 Gaussian waist and slope samples"
            if settings.launch == "gaussian"
            else "collimated axial point"
        ),
        estimator="scrambled Sobol, physical branches only, one cosine-weighted scatter generation",
        uncertainty="Standard error of replicate powers. Null for zero observations or one replicate. "
        "Zero sampled power does not establish extinction.",
        **ledger.result(),
    )
    if tracker is not None:
        out.update(tracker.result(ledger.families, scene.laser.power_w))
    if overlap_acc is not None:
        out["spatial_overlap"] = overlap_acc.result(out["detectors"][overlap.detector_id])
    return out
