"""Reproduce the README figure from synthetic inputs. Run from repository root."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ink, teal, orange, grey = "#122941", "#007669", "#ba4925", "#47617A"
plt.rcParams.update({"font.size":11, "text.color":ink, "axes.labelcolor":grey,
                     "xtick.color":grey, "ytick.color":grey, "axes.spines.top":False,
                     "axes.spines.right":False, "axes.edgecolor":"#bac9d0"})
fig, (a, b) = plt.subplots(1, 2, figsize=(12, 5))
fig.subplots_adjust(left=.085, right=.965, bottom=.16, top=.71, wspace=.30)
for ax in (a, b):
    ax.grid(axis="y", color="#E4EAED")
    ax.set_axisbelow(True)
    ax.tick_params(length=0, pad=6)


def save(title, caption):
    fig.text(.028, .895, title, weight="bold", fontsize=20)
    fig.text(.03, .817, caption, color=grey, fontsize=12)
    fig.savefig("benchmark.png", dpi=150)


from vaneplan import tube, clear_radii, optimize, residual

z = np.arange(10., 200., 10.)
bores = clear_radii(z, 12, 2, .5)
r, w, _ = tube(z)
rows = optimize(z, r, w, bores, max_vanes=3, spacing_mm=25)
rv, wv, _ = tube(z, n=32768, seed=91)
test = [residual(rv, wv, bores, row["indices"]) for row in rows]
xx = np.array([0, 200])
edge = clear_radii(xx, 12, 2)
a.fill_between(xx, -edge, edge, color=teal, alpha=.14)
a.plot(xx, edge, color=teal)
a.plot(xx, -edge, color=teal)
a.text(100, 0, "Protected field   ±2°", ha="center", va="center", color=teal)
for sign in [-1, 1]:
    a.axhline(30*sign, lw=2, color=ink)
    for i in rows[-1]["indices"]:
        a.plot([z[i], z[i]], sign*np.array([bores[i], 30]), lw=4, color=orange)
        if sign == 1:
            a.text(z[i], 33, str(int(z[i])), ha="center", color=orange)
a.set(xlim=(0, 200), ylim=(-36, 39), xlabel="Distance from pupil (mm)", ylabel="Transverse position (mm)")
x = np.arange(1, 4)
for shift, values, color, label in [(-.17, [row["residual"] for row in rows], teal, "Design"),
                                    (.17, test, orange, "Held out")]:
    y = np.array(values[1:])*100
    b.bar(x+shift, y, width=.32, color=color, label=label)
    for loc, val in zip(x+shift, y):
        b.text(loc, val+.45, f"{val:.3g}%", ha="center", color=color, fontsize=10)
b.set(xticks=x, ylim=(0, 27), xlabel="Vane count, optimized separately", ylabel="Residual weight (%)")
b.legend(frameon=False)
save("Three vanes block the design sample, yet some rays pass",
     "VanePlan    /    Three-vane layout at left   ·   4,096 design rays   ·   32,768 independent rays   ·   Specular tube")
