"""Measure Qt event dispatch through synchronous paint on a traced horizontal bench.

From a checkout run python -m tools.drawing_performance. For comparison with an
older checkout put that root on PYTHONPATH and execute this file by path.
"""

import argparse
import cProfile
import json
import math
import pstats
import sys
import time

import numpy as np
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent, QWheelEvent
from PySide6.QtWidgets import QApplication

from optical_trace import trace
from technical_view.theme import font
from technical_view.viewport import TechnicalView
from technical_view.workbench import drawing_project


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frames", type=int, default=360, help="frames per gesture")
    parser.add_argument("--profile", action="store_true")
    parser.add_argument("--save", help="optional file for raw frame times in ms")
    args = parser.parse_args()
    print("Drawing implementation", sys.modules[TechnicalView.__module__].__file__)
    app = QApplication([])
    app.setStyle("Fusion")
    app.setFont(font())
    v = TechnicalView()
    project = drawing_project()
    v.parts = project.parts
    v.set_result(trace(v.scene, project.settings))
    v.resize(1000, 540)
    v.select("M1")
    v.fit(-65, 20)
    v.show()
    app.processEvents()
    print(
        "Qt",
        app.platformName(),
        "DPR",
        v.devicePixelRatioF(),
        "paths",
        sum(len(f["examples"]) for f in v.result["families"]),
    )
    samples = {}
    profile = cProfile.Profile()
    none = Qt.KeyboardModifier.NoModifier
    for gesture in ("orbit", "pan", "zoom"):
        v.fit(-65, 20)
        start = QPointF(500, 270)
        key = Qt.MouseButton.RightButton if gesture == "pan" else Qt.MouseButton.LeftButton
        if gesture != "zoom":
            app.sendEvent(
                v, QMouseEvent(QEvent.Type.MouseButtonPress, start, start, key, key, none)
            )
        times = []
        for i in range(-12, args.frames):
            if args.profile and i == 0:
                profile.enable()
            if gesture == "zoom":
                step = 120 if i % 12 < 6 else -120
                event = QWheelEvent(
                    start,
                    start,
                    QPoint(),
                    QPoint(0, step),
                    Qt.MouseButton.NoButton,
                    none,
                    Qt.ScrollPhase.ScrollUpdate,
                    False,
                )
            else:
                angle = math.tau * (i + 1) / 90
                point = start + QPointF(
                    round(140 * math.sin(angle)), round(39 * math.sin(angle * 2))
                )
                event = QMouseEvent(
                    QEvent.Type.MouseMove, point, point, Qt.MouseButton.NoButton, key, none
                )
            then = time.perf_counter_ns()
            app.sendEvent(v, event)
            v.repaint()
            if i >= 0:
                times.append((time.perf_counter_ns() - then) / 1e6)
        profile.disable()
        if gesture != "zoom":
            app.sendEvent(
                v,
                QMouseEvent(
                    QEvent.Type.MouseButtonRelease, start, start, key, Qt.MouseButton.NoButton, none
                ),
            )
        samples[gesture] = times
    v._settle.stop()
    times = []
    for i in range(12):
        v.fit(-65 + i, 20)
        then = time.perf_counter_ns()
        v.repaint()
        times.append((time.perf_counter_ns() - then) / 1e6)
    samples["settled"] = times
    for key, times in samples.items():
        print(key, len(times), "median/p95 ms", np.round(np.percentile(times, [50, 95]), 2))
    if args.save:
        with open(args.save, "w", encoding="utf-8") as out:
            json.dump(samples, out)
    if args.profile:
        pstats.Stats(profile).strip_dirs().sort_stats("cumtime").print_stats(28)
    v.close()


if __name__ == "__main__":
    main()
