# post-processing: weed detections → DJI prescription map

Turns weed detections on an orthomosaic into the two things the DJI controller loads:

| Output | What it is | Made by |
|---|---|---|
| `DJI/Rx/<name>_Rx.tif` + `.tfw` | Prescription map: single-band float32 GeoTIFF, spray rate per pixel (0 = no spray) | steps 2 → 3 → 4 |
| `DJI/ShapeFile/<name>_Boundary.shp` (+ `.shx .dbf .prj .cpg`) | Field boundary polygon | step 1 |

The layout copies the known-good example in [reference/DJI/](reference/DJI/), which was exported from Pix4Dfields.

## Folder contents

```
post-processing/
├── run_pipeline.py                  # one command for steps 1–4, packages the DJI/ folder
├── requirements.txt
├── scripts/
│   ├── generate_boundary.py             # 1a  boundary traced automatically from the orthomosaic
│   ├── generate_simplified_boundary.py  # 1b  boundary drawn by clicking corners (interactive window)
│   ├── coco_to_shapefile.py             # 2   COCO detections JSON  → weed polygons .shp
│   ├── create_prescription_map.py       # 3   weed polygons         → full-resolution Rx GeoTIFF
│   └── resize_prescription_map.py       # 4   full-resolution Rx    → controller-sized Rx GeoTIFF
├── reference/DJI/                   # Pix4Dfields example the controller accepts (Rx/ + ShapeFile/)
└── examples/QLD_Stinkweed/          # your earlier run (May 2024)
    ├── detections/coco.json                    # SAHI output, 309 boxes (Weed/Crop/Vegetation)
    ├── detections/stinkweed_map_shapefile/     # the 244 weed polygons made from it
    └── DJI/Rx/prescription_map_stinkweed_resized.tif/.tfw   # your final Rx map (rate 70)
        DJI/ShapeFile/field_boundary.*                       # your hand-drawn boundary
```

Every script works on its own (`python scripts/<name>.py --help`) and can also be imported by `run_pipeline.py`.

**Not included in this folder:**
- **Detection** stays in [../SpatialNetForge/](../SpatialNetForge/) (`SLICE_DET.py` + `job.yaml`). It writes `outputs/<run>/shps/polys_merged.shp`, which can go straight into `--detections`.
- **The orthomosaic** (`../ortho/data/<field>/map/result.tif`, close to 1 GB) is passed in by path.

## Setup

```sh
conda create -n weed-post -c conda-forge python=3.10 gdal rasterio geopandas shapely opencv matplotlib numpy
conda activate weed-post
```

## Run everything (recommended)

From inside `post-processing/`:

```sh
python run_pipeline.py --name <FieldName> \
    --ortho ../ortho/data/<field>/map/result.tif \
    --detections <coco.json  or  polys_merged.shp> \
    --draw_boundary \
    --rate 50 --resolution 0.000005
```

The boundary must come from exactly one of these:
- `--boundary <existing.shp>`
- `--auto_boundary`: traces the edge of the orthomosaic
- `--draw_boundary`: click the field corners in a window, then close it

The auto boundary follows the *image* edge, which is usually larger than the field. For spraying, a drawn boundary is tighter.

Output goes to `outputs/<FieldName>/`. **Copy `DJI/Rx/` and `DJI/ShapeFile/` to the controller.** The run ends with a summary that compares the output with the reference and warns about a wrong CRS, a boundary outside the map, or an empty map.

### Reproduce your QLD Stinkweed result

```sh
python run_pipeline.py --name QLD_Stinkweed \
    --ortho ../ortho/data/Stinkweed/map/result.tif \
    --detections examples/QLD_Stinkweed/detections/coco.json --categories Weed --max_area 100000000 \
    --boundary examples/QLD_Stinkweed/DJI/ShapeFile/field_boundary.shp \
    --rate 70 --resolution 0.000005
```

Tested: this reproduces `examples/QLD_Stinkweed/DJI/Rx/prescription_map_stinkweed_resized.tif` **pixel for pixel** (965×612) in about 30 s. The only difference is the half-pixel `.tfw` correction described below.

## Options worth knowing

| Option | Meaning |
|---|---|
| `--rate` | Spray rate written into weed pixels. Your QLD run used **70**; the reference uses 20 and 50. |
| `--resolution` | Rx pixel size in CRS units (degrees for EPSG:4326). `0.000005` is about 0.5 m (your run); `0.0000084` is about 0.9 m (the reference). Prefer this over `--scale`. |
| `--scale` | Multiplies the orthomosaic pixel size instead. Your orthomosaic pixels aren't square, so this gives non-square Rx pixels. |
| `--resample` | `nearest` (default, as before) can drop small weeds when downsizing. `max` marks a pixel as sprayed if any weed falls in it (safer coverage). |
| `--categories` / `--max_area` | COCO filtering. Your run kept `Weed` and dropped one huge box (area > 1e8 px). |

## Running the steps one by one

```sh
python scripts/generate_simplified_boundary.py --tif_path ORTHO.tif --shp_path out/field_boundary.shp
#   or: python scripts/generate_boundary.py --geotiff_path ORTHO.tif --shp_path out/field_boundary.shp
python scripts/coco_to_shapefile.py --coco_path coco.json --geotiff_path ORTHO.tif --shp_path out/weeds.shp --categories Weed
python scripts/create_prescription_map.py --shp_path out/weeds.shp --tif_path ORTHO.tif --spraying_rate 50 --out_path out/rx_full.tif
python scripts/resize_prescription_map.py -i out/rx_full.tif -o out/DJI/Rx/Field_Rx.tif --resolution 0.000005
```

## What changed from the original scripts

The originals are untouched in `../ortho/` and `../SpatialNetForge/`.

- **`.tfw` world files are now written by GDAL.** The old hand-written ones gave the *corner* of the top-left pixel. The standard, which the DJI reference follows byte for byte, is the *centre*. Old maps were shifted by half a pixel, about 0.25 m at 0.5 m pixels.
- **The full-resolution map is DEFLATE-compressed** (lossless): 4 MB instead of 3.4 GB, and it uses much less RAM. The final Rx map is still uncompressed, like the reference.
- **`generate_boundary.py` fixes:**
  - The old output had unclosed polygon rings, so GIS readers rejected it.
  - It now keeps only the largest outline.
  - It simplifies the outline from about 57,000 vertices to a few dozen (`--simplify_px`, default 50).
- **`coco_to_shapefile.py`** takes paths as arguments instead of hard-coded values, filters by category and area, and keeps `Category`/`Confidence` columns.
- **`generate_simplified_boundary.py`** no longer crashes when you click outside the image.
- **Arguments:** `--out_dir` is now `--shp_path` / `--out_path` (full file paths). `resize -o` is also a full `.tif` path.

## Open questions

- Nothing in the project confirms that one of *your* Rx maps was ever loaded on the controller. Only the Pix4Dfields reference is known to work. The new output has the same format (float32, single band, EPSG:4326, uncompressed, `.tfw`).
- The reference boundary has `height`, `line_space` and `name` attributes (Pix4Dfields). Yours has only `dummy`/`ID`. It's unknown whether the controller needs them.
- The reference Rx map's extent is clipped to the boundary; this pipeline's covers the whole orthomosaic.
