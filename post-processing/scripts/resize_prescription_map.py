"""
Step 4 - Downsample the prescription map to a size the DJI controller can handle.

The geographic extent is kept; pixels get bigger. Output is an uncompressed float32
GeoTIFF + .tfw, the same format as reference/DJI/Rx/<name>_Rx.tif.

Originally: SpatialNetForge/resize_prescription_map.py
Changes:   - .tfw is written by GDAL (TFW=YES), matching the reference byte-for-byte
             (the old hand-written one was half a pixel off).
           - New --resolution option sets the output pixel size directly, in CRS units
             (degrees for EPSG:4326). Your last Rx map used 0.000005 (about 0.5 m);
             the Pix4Dfields reference uses about 0.0000084 (about 0.9 m).
           - -o is now the full output path (.tif).

Resampling: 'nearest' (default, as before) keeps one sample per output pixel, so very
small weeds can disappear at large scales. 'max' marks an output pixel as sprayed if
any weed pixel falls inside it.

Usage:
    python resize_prescription_map.py -i outputs/prescription_map_full.tif \
        -o outputs/field_Rx.tif --resolution 0.000005
"""
import argparse
import os

from osgeo import gdal


def resize_prescription_map(in_path, out_path, scale=10, resolution=None, resample='nearest'):
    """Resample `in_path` to a coarser grid and save as `out_path` (+ .tfw)."""
    inds = gdal.Open(in_path)
    if inds is None:
        raise FileNotFoundError(f"Could not open {in_path}")

    # origin_x, pixel_width (x-res), rotation_x, origin_y, rotation_y, pixel_height (y-res)
    gt = inds.GetGeoTransform()
    if resolution:
        xres = yres = float(resolution)
    else:
        xres, yres = abs(gt[1]) * scale, abs(gt[5]) * scale

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    ds = gdal.Warp(out_path, inds, format='GTiff', xRes=xres, yRes=yres, resampleAlg=resample,
                   creationOptions=['TFW=YES'])
    if ds is None:
        raise RuntimeError(f"gdal.Warp failed for {in_path}")
    print(f"Input pixel size:  {abs(gt[1]):.10g} x {abs(gt[5]):.10g}")
    print(f"Output pixel size: {xres:.10g} x {yres:.10g} -> {ds.RasterXSize}x{ds.RasterYSize} px")
    ds = None  # close and save
    inds = None
    print(f"Resized prescription map saved: {out_path} (+ .tfw)")
    return out_path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Downsample a prescription map GeoTIFF")
    parser.add_argument('-i', '--input', required=True, type=str, help="Input prescription map .tif")
    parser.add_argument('-o', '--output', required=True, type=str, help="Output .tif path")
    parser.add_argument('--scale', default=10, type=float,
                        help="Multiply the pixel size by this factor (ignored if --resolution is set)")
    parser.add_argument('--resolution', default=None, type=float,
                        help="Output pixel size in CRS units, e.g. 0.000005 degrees")
    parser.add_argument('--mode', default='nearest', type=str, help="Resampling mode: nearest, max, mode, ...")
    args = parser.parse_args()

    resize_prescription_map(args.input, args.output, args.scale, args.resolution, args.mode)
