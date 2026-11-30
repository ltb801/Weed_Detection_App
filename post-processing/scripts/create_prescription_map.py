"""
Step 3 - Rasterise the weed shapefile into a full-resolution prescription map.

Every pixel touched by a weed polygon gets the spraying rate; all other pixels are 0.
The output is a single-band float32 GeoTIFF on the same grid as the orthomosaic,
plus a .tfw world file.

Originally: SpatialNetForge/create_prescription_map.py
Changes:   - .tfw is written by GDAL (TFW=YES). The old hand-written .tfw used the corner
             of the top-left pixel; world files (and the DJI reference) use its centre,
             so old maps were shifted by half a pixel.
           - Output is DEFLATE-compressed (lossless). Your last uncompressed full-res
             map was 3.4 GB; this one is a few MB. The final, resized Rx map
             (step 4) is still written uncompressed, like the reference.
           - Uses far less memory (no longer reads the image band or builds int64 arrays).
           - Weed polygons are reprojected to the orthomosaic CRS if they differ.
           - --out_dir is now --out_path (a .tif path) and the rate may be a decimal.

Usage:
    python create_prescription_map.py --shp_path outputs/weeds.shp \
        --tif_path path/to/orthomosaic.tif \
        --spraying_rate 50 --out_path outputs/prescription_map_full.tif
"""
import argparse
import os

import geopandas as gpd
import rasterio
from rasterio.features import rasterize


def create_prescription_map(shp_path, tif_path, out_path, spraying_rate=50, compress=True):
    """Burn the weed polygons of `shp_path` onto the grid of `tif_path` and save to `out_path`."""
    weed_shapes = gpd.read_file(shp_path)
    print(f"Weed polygons: {len(weed_shapes)}")

    with rasterio.open(tif_path) as src:
        meta = src.meta.copy()

    if weed_shapes.crs is not None and meta['crs'] is not None and weed_shapes.crs != meta['crs']:
        weed_shapes = weed_shapes.to_crs(meta['crs'])

    # Background (non-weed areas) = 0, weed areas = spraying rate.
    shapes = ((geom, spraying_rate) for geom in weed_shapes.geometry if geom is not None)
    prescription_map = rasterize(shapes=shapes, fill=0, out_shape=(meta['height'], meta['width']),
                                 transform=meta['transform'], all_touched=True, dtype='float32')

    meta.update(driver='GTiff', dtype='float32', nodata=None, count=1)
    creation_options = {'TFW': 'YES'}
    if compress:
        creation_options.update(compress='deflate', tiled=True, BIGTIFF='IF_SAFER')

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with rasterio.open(out_path, 'w', **meta, **creation_options) as dst:
        dst.write(prescription_map, 1)

    print(f"Prescription map saved: {out_path} (+ .tfw), "
          f"{meta['width']}x{meta['height']} px, {(prescription_map > 0).sum()} sprayed px")
    return out_path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Create a full-resolution prescription map GeoTIFF")
    parser.add_argument('--shp_path', required=True, type=str, help="Weed polygons shapefile")
    parser.add_argument('--tif_path', required=True, type=str, help="The original orthomosaic .tif")
    parser.add_argument('--spraying_rate', default=50, type=float, help="Spraying rate for weed areas (VRA mission)")
    parser.add_argument('--out_path', required=True, type=str, help="Output .tif path")
    parser.add_argument('--no_compress', action='store_true', help="Write an uncompressed GeoTIFF (old behaviour)")
    args = parser.parse_args()

    create_prescription_map(args.shp_path, args.tif_path, args.out_path, args.spraying_rate,
                            compress=not args.no_compress)
