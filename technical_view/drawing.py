"""Display-only orthographic drafting primitives. No solver queries or scene writes.

Project the faces of the housings, mounts and optical components into small
screen tiles. A shared depth buffer handles interleaved parts and open bores.
All positions here are in mm until projected. No mesh enters a simulation.
"""

from dataclasses import dataclass

import numpy as np
from PySide6.QtGui import QImage

from .theme import VIEW

X, Y, Z = np.eye(3)
WORLD = np.eye(3)


def rgb(key):
    return tuple(bytes.fromhex(VIEW[key].removeprefix("#")))


# Linear interpolation in a fixed, low-to-high detector ramp. Zero stays dark.
RAMP = np.array(
    [
        [13, 19, 61],
        [19, 41, 143],
        [21, 112, 207],
        [26, 192, 202],
        [209, 234, 91],
        [255, 199, 52],
        [207, 54, 17],
    ]
)


def heat(values, peak):
    v = np.clip(np.asarray(values, float) / (peak or 1), 0, 1)
    return np.stack([np.interp(v, np.linspace(0, 1, len(c)), c) for c in RAMP.T], axis=-1).astype(
        np.uint8
    )


@dataclass
class Camera:
    origin: np.ndarray
    basis: np.ndarray  # columns are right, screen-down and toward eye
    offset: np.ndarray
    scale: float

    def project(self, points):
        return (np.asarray(points) - self.origin) @ self.basis[:, :2] * self.scale + self.offset

    def depth(self, points):
        return (np.asarray(points) - self.origin) @ self.basis[:, 2]


class Draft:
    """CPU drawing target. Front surfaces win independently at each pixel."""

    def __init__(self, camera, w, h, sampling):
        self.camera = camera
        self.sampling = sampling
        self.scale = camera.scale * sampling
        shape = (max(1, round(h * sampling)), max(1, round(w * sampling)))
        self.z = np.full(shape, -np.inf)
        self.owner = np.zeros(shape, np.int32)
        self.surface = np.zeros_like(self.owner)
        self.rgba = np.zeros((*shape, 4), np.uint8)
        self.face = 0
        self.item = 0
        self.light = np.array([-0.42, -0.75, 0.50])

    def tile(self, c, extents):
        p = self.camera.project(c) * self.sampling
        margin = self.scale * extents + 1
        lo = np.floor(np.maximum(p - margin, 0))
        hi = np.ceil(np.minimum(p + margin, self.z.shape[::-1]))
        if np.any(hi <= lo):
            return None
        x, y = lo.astype(int)
        w, h = hi.astype(int)
        return (
            np.s_[y:h, x:w],
            (np.arange(x, w) + 0.5 - p[0]) / self.scale,
            (np.arange(y, h)[:, None] + 0.5 - p[1]) / self.scale,
        )

    def ink(self, tile, mask, depth, shade, surface=None):
        target = self.z[tile]
        visible = mask & (depth >= target)
        if not visible.any():
            return
        self.face += 1
        target[visible] = np.broadcast_to(depth, target.shape)[visible]
        self.owner[tile][visible] = self.item
        self.surface[tile][visible] = self.face
        pixels = self.rgba[tile]
        if surface is None:
            v = np.broadcast_to(shade, target.shape)[visible]
            # Sparse directional engraving in shadow. No random paper noise.
            if self.sampling > 1:
                iy, ix = np.nonzero(visible)
                line = ((iy + tile[0].start + 0.63 * (ix + tile[1].start)) / self.sampling) % 3.2
                v = v - np.where((v < 214) & (line < 0.56), 14, 0)
            pixels[visible, :3] = np.clip(v, 20, 253).astype(np.uint8)[:, None]
        else:
            pixels[visible, :3] = surface(visible)
        pixels[visible, 3] = 255

    @staticmethod
    def inside(u, v, radii, shape):
        if shape == "solid":
            return False
        if shape == "box":
            return (abs(u) <= radii[0]) & (abs(v) <= radii[1])
        return (u / radii[0]) ** 2 + (v / radii[1]) ** 2 <= 1

    def plane(
        self,
        c,
        axes,
        radii,
        shape="ellipse",
        tone=225,
        opening="solid",
        hole=(0, 0),
        sensor=None,
        polish=False,
    ):
        a, b, normal = axes.T @ self.camera.basis
        if abs(normal[2]) < 1e-10:
            # A circular sheet viewed exactly along its plane still has a
            # projected rim. Ink its nearest edge at drafting line width.
            if shape == "ellipse" and radii[0] == radii[1]:
                r = radii[0]
                tile = self.tile(c, r * np.abs(normal[1::-1]))
                if tile is not None:
                    area, x, y = tile
                    along = normal[1] * x - normal[0] * y
                    distance = np.abs(normal[0] * x + normal[1] * y)
                    valid = (distance <= 0.65 / self.scale) & (np.abs(along) <= r)
                    depth = self.camera.depth(c) + np.sqrt(np.maximum(0, r * r - along * along))
                    self.ink(area, valid, depth, 60)
            return
        spans = np.abs(a[:2]) * radii[0] + np.abs(b[:2]) * radii[1]
        tile = self.tile(c, spans)
        if tile is None:
            return
        area, x, y = tile
        dz = -(normal[0] * x + normal[1] * y) / normal[2]
        u = a[0] * x + a[1] * y + a[2] * dz
        v = b[0] * x + b[1] * y + b[2] * dz
        valid = self.inside(u, v, radii, shape)
        if opening != "solid":
            valid &= ~self.inside(u, v, hole, opening)
        shade = tone - (x * 0.5 + y) * (12 / max(radii))
        if polish:
            # Thin drafting highlights aligned with the face, below the rim.
            phase = (0.85 * u + 0.52 * v) / radii[0]
            shade += np.exp(-(((phase + 0.32) / 0.18) ** 2)) * 28
            shade += ((phase > 0.02) & (phase < 0.06)) * 18
        color = None
        if sensor is not None:

            def color(mask):
                n = len(sensor)
                i = np.clip(((u[mask] / radii[0] + 1) * n / 2).astype(int), 0, n - 1)
                j = np.clip(((v[mask] / radii[1] + 1) * n / 2).astype(int), 0, n - 1)
                return sensor[j, i]

        self.ink(area, valid, dz + self.camera.depth(c), shade, color)

    def wall(self, c, axes, radii, shape, half, tone, inner=False):
        if half <= 0 or shape == "solid":
            return
        if shape == "box":
            for i, j in ((0, 1), (1, 0)):
                for sign in (-1, 1):
                    n = sign * axes[:, i]
                    facing = n @ self.camera.basis[:, 2]
                    if (facing < 0) != inner:
                        continue
                    side = np.column_stack((axes[:, j], axes[:, 2], n))
                    self.plane(
                        c + n * radii[i],
                        side,
                        (radii[j], half),
                        "box",
                        tone + 40 * ((n @ self.camera.basis) @ self.light),
                    )
            return
        a, b, n = axes.T @ self.camera.basis
        a, b = a / radii[0], b / radii[1]
        q = a[2] ** 2 + b[2] ** 2
        if q * min(radii) ** 2 < 1e-22:
            return
        span = np.hypot(a[:2] * radii[0] ** 2, b[:2] * radii[1] ** 2) + abs(n[:2]) * half
        tile = self.tile(c, span)
        if tile is None:
            return
        area, x, y = tile
        u, v = a[0] * x + a[1] * y, b[0] * x + b[1] * y
        disc = q - (u * b[2] - v * a[2]) ** 2
        root = np.sqrt(np.maximum(0, disc))
        dz = (-u * a[2] - v * b[2] + (-root if inner else root)) / q
        axial = n[0] * x + n[1] * y + n[2] * dz
        valid = (disc >= 0) & (abs(axial) <= half)
        if not valid.any():
            return
        ca, cb = (u + a[2] * dz) / radii[0], (v + b[2] * dz) / radii[1]
        lit = ca * (a @ self.light) * radii[0] + cb * (b @ self.light) * radii[1]
        lit /= np.maximum(1e-30, np.hypot(ca, cb))
        shade = tone + 46 * lit - 12 * (axial / half) ** 2
        self.ink(area, valid, dz + self.camera.depth(c), shade)

    def profile(self, origin, axes, profile):
        """Draw a rebated bore through the near face, in the existing depth tiles.

        For one screen sample the local transverse position and the bore radius
        both vary linearly from station to station. A sample inside both open
        disks sees through the entire convex frustum. The first disk it leaves
        gives the visible wall. These are display samples only.
        """
        n = axes[:, 2]
        r = profile.outer_radius
        mid = (profile.z_min + profile.z_max) * 0.5
        self.wall(origin + mid * n, axes, (r, r), "ellipse", profile.thickness / 2, 94)
        a, b, normal = axes.T @ self.camera.basis
        facing = normal[2]
        stations = profile.stations
        if facing >= 0:
            stations = stations[::-1]
        first, mouth = stations[0]
        face = origin + first * n
        self.plane(face, axes, (r, r), tone=60, opening="ellipse", hole=(mouth, mouth))
        if abs(facing) < 1e-10:
            return
        tile = self.tile(face, mouth * np.hypot(a[:2], b[:2]))
        if tile is None:
            return
        area, x, y = tile
        depth = -(normal[0] * x + normal[1] * y) / facing
        u = a[0] * x + a[1] * y + a[2] * depth
        v = b[0] * x + b[1] * y + b[2] * depth
        depth += self.camera.depth(face)
        margin = mouth**2 - u**2 - v**2
        inside = margin >= 0
        for (z0, r0), (z1, r1) in zip(stations, stations[1:]):
            if not inside.any():
                break
            step = (z1 - z0) / facing
            du, dv, dr = step * a[2], step * b[2], r1 - r0
            after = (u + du) ** 2 + (v + dv) ** 2 - r1**2
            wall = inside & (after >= 0)
            if wall.any():
                # Positive root in t/(1-t), with t measured from the nearer
                # station. Pick the form that avoids subtracting like signs.
                left, right = margin[wall], after[wall]
                k = right - left - (du * du + dv * dv - dr * dr)
                root = np.hypot(k, 2 * np.sqrt(left * right))
                num = np.where(k >= 0, 2 * left, root - k)
                den = num + np.where(k >= 0, root + k, 2 * right)
                t = np.divide(num, den, out=np.zeros_like(num), where=den > 0)
                radial = r0 + t * dr
                light = (
                    (u[wall] + t * du) * (a @ self.light) + (v[wall] + t * dv) * (b @ self.light)
                ) / radial
                slope = dr / (z1 - z0)
                shade = 118 + 48 * (slope * (normal @ self.light) - light) / np.hypot(1, slope)
                # Each bore segment gets a separate crease ID. Reuse the
                # mouth tile for all segments, including very short lands.
                colors = np.empty_like(depth)
                colors[wall] = shade
                surface = depth.copy()
                surface[wall] += t * step
                self.ink(area, wall, surface, colors)
            inside[wall] = False
            u += du
            v += dv
            depth += step
            margin = -after

    def solid(
        self,
        c,
        axes,
        radii,
        half,
        tone=202,
        shape="ellipse",
        opening="solid",
        hole=(0, 0),
        face=None,
    ):
        self.wall(c, axes, radii, shape, half, tone)
        self.wall(c, axes, hole, opening, half, tone * 0.65, inner=True)
        n = axes[:, 2]
        front = n @ self.camera.basis[:, 2] >= 0
        self.plane(
            c + (half if front else -half) * n,
            axes,
            radii,
            shape,
            tone + 16 if face is None else face,
            opening,
            hole,
        )

    def box(self, c, sizes, axes=WORLD, tone=209):
        self.solid(c, axes, sizes[:2], sizes[2], tone, "box")

    def drum(self, c, radius, length, axes=WORLD, tone=203):
        self.solid(c, axes, (radius, radius), length / 2, tone)

    def finish(self, selection):
        # Ink the near side of a crease once. Keep the inside of a bore open.
        s = self.surface
        line = np.zeros_like(s, bool)
        silhouette = np.zeros_like(line)
        # Inspect only transitions between adjacent pixels. Avoid copying
        # three complete buffers per direction (and wrapping opposite edges).
        for a, b in ((np.s_[:-1, :], np.s_[1:, :]), (np.s_[:, :-1], np.s_[:, 1:])):
            where = np.nonzero(s[a] != s[b])
            za, zb = self.z[a][where], self.z[b][where]
            boundary = self.owner[a][where] != self.owner[b][where]
            for side, near in ((a, za > zb), (b, zb > za)):
                line[side][where] |= near
                silhouette[side][where] |= near & boundary
        if self.sampling >= 1.65:
            from scipy.ndimage import maximum_filter

            silhouette = maximum_filter(silhouette, size=3) & (s != 0)
        self.rgba[line, :3] = rgb("outline")
        self.rgba[silhouette, :3] = (31, 33, 36)
        if selection:
            self.rgba[silhouette & (self.owner == selection), :3] = rgb("selectionOutline")
        h, w = s.shape
        return QImage(self.rgba.data, w, h, w * 4, QImage.Format.Format_RGBA8888)
