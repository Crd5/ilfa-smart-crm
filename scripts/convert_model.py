"""Convert a binary STL into static/molar.bin for the 3D tooth on the overview page.

The source model is the CC0 "Molar tooth study model" by Innerscene.
Shared vertices are merged so the browser can compute smooth normals.
File layout: uint32 vertex count, uint32 index count, float32 xyz..., uint16 indices...
"""

import struct
import sys

import numpy as np


def main(source: str, target: str) -> None:
    data = open(source, "rb").read()
    (count,) = struct.unpack_from("<I", data, 80)
    triangles = np.frombuffer(data, dtype=np.dtype([("n", "<3f4"), ("v", "<9f4"), ("a", "<u2")]), count=count, offset=84)
    corners = triangles["v"].reshape(-1, 3)
    vertices, indices = np.unique(corners.round(4), axis=0, return_inverse=True)
    vertices = vertices - (vertices.max(0) + vertices.min(0)) / 2
    vertices = vertices / np.abs(vertices).max()
    with open(target, "wb") as file:
        file.write(struct.pack("<II", len(vertices), len(indices)))
        file.write(vertices.astype("<f4").tobytes())
        file.write(indices.astype("<u2").tobytes())
    print(f"Вершин: {len(vertices)}, треугольников: {count}.")


if __name__ == "__main__":
    main(*sys.argv[1:3])
