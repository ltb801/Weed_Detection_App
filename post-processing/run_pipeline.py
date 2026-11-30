"""
One command: weed detections + orthomosaic  ->  files for the DJI controller.

    detections (.json COCO or .shp) --[step 2]--> weeds.shp --[step 3]--> full-res Rx --[step 4]--> DJI/Rx/<name>_Rx.tif + .tfw
    boundary (--boundary / --auto_boundary / --draw_boundary) --[step 1]------------------------->  DJI/ShapeFile/<name>_Boundary.*

Output layout (same as reference/DJI/):
    <out_dir>/DJI/Rx/<name>_Rx.tif, <name>_Rx.tfw            <- copy to the controller
    <out_dir>/DJI/ShapeFile/<name>_Boundary.shp/.shx/.dbf/.prj/.cpg  <- copy to the controller
    <out_dir>/intermediate/                                   <- weeds.shp, full-res map, auto boundary

Example:
    python run_pipeline.py --name field \
        --ortho path/to/orthomosaic.tif \
        --detections path/to/detections.json --categories Weed --max_area 100000000 \
        --boundary path/to/field_boundary.shp \
        --rate 70 --resolution 0.000005
"""
import argparse
import math
import os

import geopandas as gpd
import numpy as np
import rasterio

from scripts.coco_to_shapefile import coco_to_shapefile
from scripts.create_prescription_map import create_prescription_map
from scripts.resize_prescription_map import resize_prescription_map


def parse_args():
    p = argparse.ArgumentParser(description="Detections + orthomosaic -> DJI prescription map and boundary",
                                formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    p.add_argument('--ortho', required=True, help="Orthomosaic GeoTIFF the detections were made on (map/result.tif)")
    p.add_argument('--detections', required=True,
                   help="COCO JSON (SAHI / gui output) or weed polygon shapefile (SLICE_DET polys_merged.shp)")
    p.add_argument('--name', default='field', help="Field name used for the output file names")
    p.add_argument('--out_dir', default=None, help="Output folder (default: outputs/<name>)")

    b = p.add_mutually_exclusive_group(required=True)
    b.add_argument('--boundary', help="Use an existing boundary shapefile")
    b.add_argument('--auto_boundary', action='store_true', help="Trace the boundary from the orthomosaic (step 1a)")
    b.add_argument('--draw_boundary', action='store_true', help="Click the boundary on the orthomosaic (step 1b)")
    p.add_argument('--draw_scale', type=int, default=10, help="Preview downscale factor for --draw_boundary")

    p.add_argument('--categories', nargs='*', default=['Weed'], help="COCO categories to spray (JSON input only)")
    p.add_argument('--max_area', type=float, default=None,
                   help="Drop boxes larger than this many pixels (JSON input only), e.g. 100000000")
    p.add_argument('--rate', type=float, default=50, help="Spraying rate for weed areas")
    p.add_argument('--scale', type=float, default=10, help="Pixel-size multiplier for the Rx map")
    p.add_argument('--resolution', type=float, default=None,
                   help="Rx pixel size in CRS units (overrides --scale), e.g. 0.000005 degrees")
    p.add_argument('--resample', default='nearest', help="Resampling mode for the Rx map (nearest, max, ...)")
    return p.parse_args()


def describe_outputs(rx_path, boundary_path):
    """Print a short summary so the result can be compared with reference/DJI/."""
    print("\n================ Summary ================")
    with rasterio.open(rx_path) as src:
        values = np.unique(src.read(1))
        res_x = abs(src.transform.a)
        crs = src.crs
        if crs and crs.is_geographic:
            lat = (src.bounds.top + src.bounds.bottom) / 2
            approx = f" (~{res_x * 111320 * math.cos(math.radians(lat)):.2f} m)"
        else:
            approx = ""
        print(f"Rx map:   {rx_path}")
        print(f"          {src.width}x{src.height} px, pixel {res_x:.10g}{approx}, CRS {crs}, values {values.tolist()}")
        rx_bounds = src.bounds
    bnd = gpd.read_file(boundary_path)
    print(f"Boundary: {boundary_path}")
    print(f"          {len(bnd)} polygon(s), CRS {bnd.crs}")
    print("Reference (reference/DJI): 520x345 px, pixel 0.0000084349 (~0.9 m), CRS EPSG:4326, values [0, 20, 50]")

    if crs is None or crs.to_epsg() != 4326:
        print("WARNING: the reference files are in EPSG:4326 (WGS84 lat/lon); this output is not.")
    minx, miny, maxx, maxy = bnd.total_bounds
    if minx < rx_bounds.left or maxx > rx_bounds.right or miny < rx_bounds.bottom or maxy > rx_bounds.top:
        print("WARNING: the boundary extends outside the Rx map - check you used the matching orthomosaic.")
    if len(values) == 1:
        print("WARNING: the Rx map contains a single value - no weeds were burned in.")


def main():
    args = parse_args()
    out_dir = args.out_dir or os.path.join('outputs', args.name)
    inter_dir = os.path.join(out_dir, 'intermediate')
    rx_dir = os.path.join(out_dir, 'DJI', 'Rx')
    shp_dir = os.path.join(out_dir, 'DJI', 'ShapeFile')
    for d in (inter_dir, rx_dir, shp_dir):
        os.makedirs(d, exist_ok=True)

    # Step 1 - boundary
    print("\n=== Step 1: field boundary ===")
    if args.boundary:
        boundary_src = args.boundary
        print(f"Using existing boundary: {boundary_src}")
    elif args.auto_boundary:
        from scripts.generate_boundary import generate_boundary
        boundary_src = os.path.join(inter_dir, 'boundary_auto.shp')
        generate_boundary(args.ortho, boundary_src)
    else:
        from scripts.generate_simplified_boundary import draw_boundary
        boundary_src = os.path.join(inter_dir, 'boundary_drawn.shp')
        if not draw_boundary(args.ortho, boundary_src, args.draw_scale):
            raise SystemExit("No boundary drawn - aborting.")

    # Step 2 - detections -> weed polygons
    print("\n=== Step 2: weed polygons ===")
    if args.detections.lower().endswith('.json'):
        weeds_shp = os.path.join(inter_dir, 'weeds.shp')
        coco_to_shapefile(args.detections, args.ortho, weeds_shp, args.categories, args.max_area)
    else:
        weeds_shp = args.detections
        print(f"Using existing weed shapefile: {weeds_shp}")

    # Step 3 - full-resolution prescription map
    print("\n=== Step 3: full-resolution prescription map ===")
    full_rx = os.path.join(inter_dir, 'prescription_map_full.tif')
    create_prescription_map(weeds_shp, args.ortho, full_rx, args.rate)

    # Step 4 - resize to the final Rx map
    print("\n=== Step 4: resize for the controller ===")
    rx_path = os.path.join(rx_dir, f'{args.name}_Rx.tif')
    resize_prescription_map(full_rx, rx_path, args.scale, args.resolution, args.resample)

    # Package the boundary next to the Rx map, in the Rx map's CRS
    with rasterio.open(rx_path) as src:
        rx_crs = src.crs
    boundary = gpd.read_file(boundary_src)
    if boundary.crs is not None and rx_crs is not None and boundary.crs != rx_crs:
        boundary = boundary.to_crs(rx_crs)
    boundary_path = os.path.join(shp_dir, f'{args.name}_Boundary.shp')
    boundary.to_file(boundary_path, driver='ESRI Shapefile')

    describe_outputs(rx_path, boundary_path)
    print(f"\nCopy these two folders to the controller:\n  {rx_dir}\n  {shp_dir}")


if __name__ == '__main__':
    main()
