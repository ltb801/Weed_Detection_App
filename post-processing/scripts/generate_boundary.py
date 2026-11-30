"""
Step 1a - Automatically trace the field boundary of an orthomosaic.

The black (value 0/1) area around a DJI Terra orthomosaic is treated as "outside the
field". The outline of everything else is saved as a polygon shapefile in the
orthomosaic's CRS.

Originally: ortho/generate_boundary.py
Changes:   polygon rings are now closed (the old output was rejected by GIS readers),
           contours with fewer than 3 points are skipped, only the largest outline
           is kept unless --keep_all is given, and the outline is simplified
           (--simplify_px, default 50 px, about 0.7 m at 1.3 cm/px). Reading/writing now uses rasterio and
           geopandas (like the other scripts) instead of GDAL's ReadAsArray, which
           breaks when GDAL and NumPy versions don't match.

Usage:
    python generate_boundary.py --geotiff_path path/to/orthomosaic.tif \
                                --shp_path outputs/field_boundary.shp
"""
import argparse
import os

import cv2
import geopandas as gpd
import numpy as np
import rasterio
from shapely.geometry import Polygon


def generate_boundary(geotiff_path, shp_path, keep_all=False, simplify_px=50):
    """Trace the non-black area of `geotiff_path` and write it to `shp_path`.

    Returns the number of polygons written.
    """
    with rasterio.open(geotiff_path) as src:
        # Assumes the relevant information is in the first band and that the no-data
        # border is black (0).
        arr = src.read(1)
        transform = src.transform
        crs = src.crs

    # Pixels > 1 become 255, everything else 0 (same threshold as the original script).
    _, thresholded = cv2.threshold(arr, 1, 255, cv2.THRESH_BINARY)
    del arr

    contours, _ = cv2.findContours(thresholded.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    contours = [c for c in contours if len(c) >= 3]
    if not contours:
        raise ValueError("No field area found - is the image entirely black?")
    if not keep_all:
        contours = [max(contours, key=cv2.contourArea)]

    # The raw outline follows every pixel step (tens of thousands of vertices), which is
    # far too detailed for a flight controller. Simplify: no vertex moves more than
    # `simplify_px` pixels from the original outline.
    if simplify_px > 0:
        contours = [cv2.approxPolyDP(c, simplify_px, True) for c in contours]
        contours = [c for c in contours if len(c) >= 3]

    # Pixel (column, row) -> map coordinates; Polygon closes the ring automatically.
    polygons = [Polygon([transform * (float(x), float(y)) for x, y in c[:, 0, :]]) for c in contours]

    gdf = gpd.GeoDataFrame({'ID': list(range(len(polygons)))}, geometry=polygons, crs=crs)
    os.makedirs(os.path.dirname(os.path.abspath(shp_path)), exist_ok=True)
    gdf.to_file(shp_path, driver='ESRI Shapefile')
    n_vertices = sum(len(p.exterior.coords) - 1 for p in polygons)
    print(f"Boundary shapefile saved: {shp_path} ({len(polygons)} polygon(s), {n_vertices} vertices)")
    return len(polygons)


def parse_args():
    parser = argparse.ArgumentParser(description="Generate a field boundary shapefile from an orthomosaic GeoTIFF")
    parser.add_argument('--geotiff_path', required=True, help="Orthomosaic GeoTIFF (e.g. .../map/result.tif)")
    parser.add_argument('--shp_path', required=True, help="Output shapefile path (.shp)")
    parser.add_argument('--keep_all', action='store_true',
                        help="Keep every separate outline instead of only the largest one")
    parser.add_argument('--simplify_px', type=float, default=50,
                        help="Max deviation (pixels) when simplifying the outline; 0 = keep every pixel step")
    return parser.parse_args()


if __name__ == '__main__':
    args = parse_args()
    generate_boundary(args.geotiff_path, args.shp_path, keep_all=args.keep_all, simplify_px=args.simplify_px)
