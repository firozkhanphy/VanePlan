"""Measure the synthetic bench on the actual Qt event loop. Run from source."""

from time import perf_counter

from PySide6.QtCore import QEventLoop, QTimer, Qt

from bench_desktop import QApplication, STYLE, Window


def measure(window, name, start, orbit=False):
    """Include input capture, worker IPC and table updates, excluding the next repaint."""
    loop = QEventLoop()
    pulse = QTimer()
    pulse.setTimerType(Qt.TimerType.PreciseTimer)
    times = []
    timeout = QTimer()
    timeout.setSingleShot(True)
    timeout.timeout.connect(loop.quit)

    def heartbeat():
        times.append(perf_counter())
        if orbit and len(times) % 5 == 0:
            window.view.orient(window.view.az + 1, window.view.el)

    def complete(*_):
        if not window.jobs.busy:
            loop.quit()

    pulse.timeout.connect(heartbeat)
    window.jobs.completed.connect(complete)
    window.jobs.failed.connect(complete)
    window.jobs.changed.connect(complete)
    pulse.start(20)
    timeout.start(180000)
    times.append(perf_counter())
    start()
    if window.jobs.busy:
        loop.exec()
    times.append(perf_counter())
    pulse.stop()
    timeout.stop()
    for signal in (window.jobs.completed, window.jobs.failed, window.jobs.changed):
        signal.disconnect(complete)
    if window.jobs.busy or "failed" in window.activity.title.text():
        raise RuntimeError(window.activity.message.text())
    gaps = [b - a for a, b in zip(times, times[1:])]
    print(
        f"{name:28} {times[-1]-times[0]:7.3f} s  {len(times)-2:5} pulses  "
        f"{1000*max(gaps):6.1f} ms max gap",
        flush=True,
    )


def main():
    app = QApplication([])
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    w = Window()
    try:
        w.show()
        w.tabs.setCurrentIndex(2)
        w.compare.setChecked(True)
        measure(w, "Startup analysis", lambda: None)
        for index in (1, 3):
            if index != w.order.currentIndex():
                measure(w, "Higher sampling analysis", lambda: w.order.setCurrentIndex(index))
            measure(w, f"Sweep {2**w.samples():,} samples", w.scan, orbit=True)
            assert len(w.rows) == 171
            w.close_explorer()
        w.scales.setText("0.96 1 1.05")
        w.scan()
        # A warm worker receives the new sweep before the cancel timing starts.
        loop = QEventLoop()
        QTimer.singleShot(300, loop.quit)
        loop.exec()
        assert w.jobs.sent is not None
        measure(w, "Cancel to worker exit", w.activity.stop.click)
        assert not w.rows
    finally:
        w.close()


if __name__ == "__main__":
    main()
