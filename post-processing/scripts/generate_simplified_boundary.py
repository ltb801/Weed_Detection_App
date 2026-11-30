"""
Step 1b - Draw a simplified field boundary by clicking on the orthomosaic.

A downscaled preview of the GeoTIFF opens in a window. Click the corners of the field
in order, then close the window; the clicked points become one polygon shapefile.

Originally: ortho/generate_simplified_boundary.py (same idea as gui/src/boundary/generate_boundary.py)
Changes:   clicks outside the image are ignored instead of crashing, and --out_dir is
           now --shp_path (a .shp file path).

Usage:
    python generate_simplified_boundary.py --tif_path path/to/orthomosaic.tif \
                                           --shp_path outputs/field_boundary.shp --scale 10
"""
import argparse
import os

import geopandas as gpd
import matplotlib
import rasterio
from shapely.geometry import Polygon


def plot_and_capture_points(tif_path, scale):
    """Show a downscaled preview of the GeoTIFF and return the clicked points in map coordinates."""
    matplotlib.use('TkAgg')  # Or try 'Qt5Agg', 'GTK3Agg', etc., depending on your system
    import matplotlib.pyplot as plt

    with rasterio.open(tif_path) as src:
        # Read the data at a lower resolution
        low_res_data = src.read(1, out_shape=(src.height // scale, src.width // scale))
        transform = src.transform  # Original full-resolution transform

    fig, ax = plt.subplots(1, 1, figsize=(10, 10))
    ax.imshow(low_res_data, cmap='gray')
    ax.set_title('Click to select boundary points; close the window when done')
    points = []

    def onclick(event):
        if event.inaxes is not ax or event.xdata is None:
            return  # ignore clicks outside the image
        # Calculate the original resolution coordinates from the clicked position
        original_x = int(event.xdata * scale)
        original_y = int(event.ydata * scale)
        # Convert pixel coordinates to geographic coordinates using original transform
        lon, lat = transform * (original_x, original_y)
        print(f'Geo-coordinates: Longitude: {lon}, Latitude: {lat}')
        points.append((lon, lat))
        ax.plot(event.xdata, event.ydata, 'ro')
        fig.canvas.draw()

    fig.canvas.mpl_connect('button_press_event', onclick)
    plt.show()
    return points


def draw_boundary(tif_path, shp_path, scale=10):
    """Interactively capture a boundary polygon and save it. Returns True if a shapefile was written."""
    boundary_points = plot_and_capture_points(tif_path, scale)

    if len(boundary_points) <= 2:  # Need at least 3 points to form a polygon
        print("Not enough points to form a polygon.")
        return False

    with rasterio.open(tif_path) as src:
        crs = src.crs
    gdf = gpd.GeoDataFrame({'dummy': [1]}, geometry=[Polygon(boundary_points)], crs=crs)
    os.makedirs(os.path.dirname(os.path.abspath(shp_path)), exist_ok=True)
    gdf.to_file(shp_path, driver='ESRI Shapefile')
    print(f"Boundary shapefile saved: {shp_path}")
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Click the field corners to create a boundary shapefile")
    parser.add_argument('--tif_path', required=True, type=str, help="Path to image .tif file")
    parser.add_argument('--shp_path', required=True, type=str, help="Output shapefile path (.shp)")
    parser.add_argument('--scale', default=10, type=int, help="Downscale factor of the preview window")
    args = parser.parse_args()

    draw_boundary(args.tif_path, args.shp_path, args.scale)
