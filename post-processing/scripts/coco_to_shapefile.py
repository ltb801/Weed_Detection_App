"""
Step 2 - Convert detection results (COCO JSON) into a georeferenced weed shapefile.

Each COCO bounding box [x_min, y_min, width, height] (pixels on the orthomosaic) is
turned into a polygon in the orthomosaic's CRS.

Originally: SpatialNetForge/coco_to_shapefile.py
Changes:   paths are now command-line arguments instead of hard-coded, and the class /
           max-area filtering you previously did by hand (gui/main.py) is built in.
           The output keeps Category and Confidence columns.

Skip this step if you ran SpatialNetForge/SLICE_DET.py: its polys_merged.shp is
already a georeferenced weed shapefile.

Usage:
    python coco_to_shapefile.py --coco_path path/to/detections.json \
                                --geotiff_path path/to/orthomosaic.tif \
                                --shp_path outputs/weeds.shp --categories Weed --max_area 100000000
"""
import argparse
import json
import os

import geopandas as gpd
import rasterio
from shapely.geometry import Polygon


def coco_to_shapefile(coco_path, geotiff_path, shp_path, categories=None, max_area=None):
    """Convert COCO detections to polygons and save them as a shapefile.

    categories: keep only these category names (None = keep all).
    max_area:   drop boxes whose pixel area is larger than this (removes the
                occasional box covering the whole field).
    Returns the GeoDataFrame that was written.
    """
    with open(coco_path, 'r') as file:
        coco_results = json.load(file)
    n_total = len(coco_results)

    if categories:
        coco_results = [r for r in coco_results if r.get('category_name') in categories]
    if max_area is not None:
        coco_results = [r for r in coco_results if r.get('area', 0) <= max_area]
    print(f"Detections: {n_total} in file, {len(coco_results)} after filtering")
    if not coco_results:
        raise ValueError("No detections left after filtering - check --categories / --max_area")

    with rasterio.open(geotiff_path) as dataset:
        transform = dataset.transform  # pixel -> map coordinates
        crs = dataset.crs

    polygons, names, scores = [], [], []
    for result in coco_results:
        x_min, y_min, width, height = result['bbox']
        corners = [(x_min, y_min), (x_min + width, y_min),
                   (x_min + width, y_min + height), (x_min, y_min + height)]
        polygons.append(Polygon([transform * c for c in corners]))
        names.append(result.get('category_name', ''))
        scores.append(float(result.get('score', 0)))

    gdf = gpd.GeoDataFrame({'Category': names, 'Confidence': scores}, geometry=polygons, crs=crs)
    os.makedirs(os.path.dirname(os.path.abspath(shp_path)), exist_ok=True)
    gdf.to_file(shp_path, driver='ESRI Shapefile')
    print(f"Weed shapefile saved: {shp_path} ({len(gdf)} polygons)")
    return gdf


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Convert COCO detections to a georeferenced shapefile")
    parser.add_argument('--coco_path', required=True, help="COCO-format detection JSON (list of annotations)")
    parser.add_argument('--geotiff_path', required=True, help="The orthomosaic the detections were made on")
    parser.add_argument('--shp_path', required=True, help="Output shapefile path (.shp)")
    parser.add_argument('--categories', nargs='*', default=None,
                        help="Category names to keep, e.g. --categories Weed (default: all)")
    parser.add_argument('--max_area', type=float, default=None,
                        help="Drop boxes larger than this many pixels, e.g. 100000000")
    args = parser.parse_args()

    coco_to_shapefile(args.coco_path, args.geotiff_path, args.shp_path, args.categories, args.max_area)
