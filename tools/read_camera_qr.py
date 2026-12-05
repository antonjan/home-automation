#!/usr/bin/env python3
"""Read an IMOU sticker Safety Code from a local photograph."""

import argparse
import re
import sys

from PIL import Image, ImageOps
import zxingcpp


SAFETY_CODE = re.compile(
    r"""(?:^|[\s{,;&?])["']?(?:SC|safety[ _-]?code)["']?\s*[:=]\s*["']?([A-Z0-9]+)(?=["'\s,};&]|$)""",
    re.IGNORECASE,
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("photo", help="Path to a photo of the camera sticker")
    parser.add_argument("--raw", action="store_true", help="Also print the full decoded payload")
    args = parser.parse_args()

    try:
        with Image.open(args.photo) as original:
            image = ImageOps.exif_transpose(original).convert("L")
        barcodes = zxingcpp.read_barcodes(image)
        if not barcodes:
            barcodes = zxingcpp.read_barcodes(ImageOps.autocontrast(image))
    except (OSError, ValueError) as error:
        parser.exit(2, f"Could not read the photo: {error}\n")

    if not barcodes:
        print("No readable barcode. Try a closer, sharper photo with all edges visible.", file=sys.stderr)
        return 1

    codes = set()
    for barcode in barcodes:
        if args.raw:
            print(f"{barcode.format}: {barcode.text!r}")
        match = SAFETY_CODE.search(barcode.text)
        if match and match[1] not in codes:
            print(f"Safety Code: {match[1]}")
            codes.add(match[1])

    if not codes:
        print("A barcode was decoded, but it has no labeled Safety Code field.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
