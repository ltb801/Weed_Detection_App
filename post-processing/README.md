# post-processing: weed detections → DJI prescription map

Turns weed detections on an orthomosaic into the two things the DJI controller loads:

| Output | What it is | Made by |
|---|---|---|
| `DJI/Rx/<name>_Rx.tif` + `.tfw` | Prescription map: single-band float32 GeoTIFF, spray rate per pixel (0 = no spray) | steps 2 → 3 → 4 |
| `DJI/ShapeFile/<name>_Boundary.shp` (+ `.shx .dbf .prj .cpg`) | Field boundary polygon | step 1 |

The pipeline packages both outputs in the directory structure expected by DJI controllers.

## Folder contents

```text
post-processing/
|-- run_pipeline.py                  # runs steps 1-4 and packages the DJI folder
|-- requirements.txt
|-- scripts/
|   |-- generate_boundary.py         # 1a  trace a boundary from the orthomosaic
|   |-- generate_simplified_boundary.py  # 1b  draw a boundary interactively
|   |-- coco_to_shapefile.py         # 2   COCO detections to weed polygons
|   |-- create_prescription_map.py   # 3   weed polygons to full-resolution Rx map
|   `-- resize_prescription_map.py   # 4   full-resolution to controller-sized Rx map
|-- examples/                        # optional local inputs; ignored by Git
|-- outputs/                         # generated results; ignored by Git
`-- reference/                       # optional local comparison data; ignored by Git
```

Every script works on its own (`python scripts/<name>.py --help`) and can also be imported by `run_pipeline.py`.

Input imagery and detection results are supplied by path and are not committed with this module:

- `--ortho` accepts the source orthomosaic GeoTIFF.
- `--detections` accepts either COCO JSON detections or an existing georeferenced weed-polygon shapefile.
- The detections and boundary must use the same source imagery as the orthomosaic.

## Setup

```sh
conda create -n weed-post -c conda-forge python=3.10 gdal rasterio geopandas shapely opencv matplotlib numpy
conda activate weed-post
```

## Run everything (recommended)

From inside `post-processing/`:

```sh
python run_pipeline.py --name field \
    --ortho path/to/orthomosaic.tif \
    --detections path/to/detections.json \
    --draw_boundary \
    --rate 50 --resolution 0.000005
```

The boundary must come from exactly one of these:
- `--boundary <existing.shp>`
- `--auto_boundary`: traces the edge of the orthomosaic
- `--draw_boundary`: click the field corners in a window, then close it

The auto boundary follows the *image* edge, which is usually larger than the field. For spraying, a drawn boundary is tighter.

Output goes to `outputs/<name>/`. Copy `DJI/Rx/` and `DJI/ShapeFile/` from that directory to the controller. The run ends with a summary and warns about a wrong CRS, a boundary outside the map, or an empty map.

## Options worth knowing

| Option | Meaning |
|---|---|
| `--rate` | Spray rate written into weed pixels. Choose a value suitable for the application and controller. |
| `--resolution` | Rx pixel size in CRS units. For geographic coordinates, the unit is degrees. This overrides `--scale`. |
| `--scale` | Multiplies the source pixel size when `--resolution` is not provided. |
| `--resample` | `nearest` keeps one sample per output pixel. `max` marks a pixel as sprayed if any source weed pixel falls inside it. |
| `--categories` / `--max_area` | Filters COCO detections by category name and maximum bounding-box area. |

## Running the steps one by one

```sh
python scripts/generate_simplified_boundary.py --tif_path path/to/orthomosaic.tif --shp_path outputs/field_boundary.shp
# or: python scripts/generate_boundary.py --geotiff_path path/to/orthomosaic.tif --shp_path outputs/field_boundary.shp
python scripts/coco_to_shapefile.py --coco_path path/to/detections.json --geotiff_path path/to/orthomosaic.tif --shp_path outputs/weeds.shp --categories Weed
python scripts/create_prescription_map.py --shp_path outputs/weeds.shp --tif_path path/to/orthomosaic.tif --spraying_rate 50 --out_path outputs/prescription_map_full.tif
python scripts/resize_prescription_map.py -i outputs/prescription_map_full.tif -o outputs/DJI/Rx/field_Rx.tif --resolution 0.000005
```

## Implementation details

- GDAL writes the `.tfw` world files using pixel-centre coordinates.
- The full-resolution intermediate map uses lossless DEFLATE compression to reduce storage and memory pressure.
- The final controller map is an uncompressed, single-band float32 GeoTIFF with an accompanying world file.
- Automatic boundary generation closes polygon rings, skips invalid contours, keeps the largest outline by default, and simplifies it using `--simplify_px`.
- COCO conversion can filter detections by category and bounding-box area while preserving `Category` and `Confidence` attributes.

## Controller compatibility

- Confirm the coordinate reference system, pixel resolution, spray-rate values, and required boundary attributes for the target controller and mission.
- The generated Rx map covers the orthomosaic extent; it is not clipped to the field boundary.
- Inspect the generated files in GIS software before loading them onto operational equipment.
