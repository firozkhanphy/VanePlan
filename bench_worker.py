"""Private, headless VanePlan worker. One complete JSON request/response per line."""

import json
import sys

from bench import analyse, read_scene, sweep


def calculate(request):
    if "settings" in request:
        import optical_trace as optical

        scene = optical.scene_from_snapshot(json.loads(request["scene"]))
        return optical.trace(scene, optical.Settings(**request["settings"]))
    scene = read_scene(json.loads(request["scene"]))
    options = dict(order=request["order"], seed=request["seed"])
    grid = request["grid"]
    if grid is None:
        return analyse(scene, draw=28, **options)
    return sweep(scene, **grid, **options)


def main():
    # Keep sample arrays and NumPy temporaries local. Never write scene or report files.
    print('{"ready":true}', flush=True)
    for line in sys.stdin.buffer:
        request = json.loads(line)
        number = request["number"]
        try:
            response = json.dumps({"number": number, "result": calculate(request)}, allow_nan=False)
        except Exception as exc:
            response = json.dumps({"number": number, "error": str(exc) or type(exc).__name__})
        print(response, flush=True)


if __name__ == "__main__":
    main()
