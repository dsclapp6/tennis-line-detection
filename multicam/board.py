"""Printable targets: the lens board (ChArUco) and the ground markers.

    .venv/bin/python board.py          # writes print/lens_board.pdf and print/ground_markers.pdf

Print at any scale: the lens board only needs to be flat, and only marker CENTRES are measured.
"""
import os
import cv2

BOARD = cv2.aruco.CharucoBoard((6, 8), 0.030, 0.022, cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_5X5_100))
GROUND = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
BOARD_W, BOARD_H = 0.180, 0.240   # metres, as printed
MARKER = 0.170                    # printed side of a ground marker; only the renderer relies on it


def main():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_pdf import PdfPages
    page = (8.27, 11.0)   # inches: fits inside both US Letter and A4
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "print")
    os.makedirs(out, exist_ok=True)

    def sheet(pdf, img, w, h, caption, cross=False):
        fig = plt.figure(figsize=page)
        w, h = w / 0.0254 / page[0], h / 0.0254 / page[1]
        ax = fig.add_axes([(1 - w) / 2, (1 - h) / 2 + 0.01, w, h])
        ax.imshow(img, cmap="gray", vmin=0, vmax=255, interpolation="nearest", aspect="auto"); ax.axis("off")
        if cross:   # ticks outside the marker, so its centre can be found with a ruler
            for x, y in (((1 - w) / 2 - .035, .51), ((1 + w) / 2 + .005, .51)):
                fig.add_artist(plt.Line2D([x, x + .03], [y, y], color="k", lw=.6))
            for y in (.51 - h / 2 - .03, .51 + h / 2 + .005):
                fig.add_artist(plt.Line2D([.5, .5], [y, y + .025], color="k", lw=.6))
        fig.text(0.5, 0.025, caption, ha="center", fontsize=9)
        pdf.savefig(fig); plt.close(fig)

    same = dict.fromkeys(("Creator", "Producer", "CreationDate"))   # no date or version inside, so a rerun writes the same file
    with PdfPages(f"{out}/lens_board.pdf", metadata=same) as pdf:
        sheet(pdf, BOARD.generateImage((1800, 2400)), BOARD_W, BOARD_H, "Lens board. Glue to something flat and stiff.")
    with PdfPages(f"{out}/ground_markers.pdf", metadata=same) as pdf:
        for i in range(8):
            sheet(pdf, cv2.aruco.generateImageMarker(GROUND, i, 600), MARKER, MARKER,
                  f"Ground marker {i}. Keep the white border. Measure to the centre (where the ticks cross).", True)
    print(f"wrote {out}/lens_board.pdf and ground_markers.pdf")


if __name__ == "__main__":
    main()
