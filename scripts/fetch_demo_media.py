"""Download varied illustrative media for the local demo community.

Images come from Picsum (Unsplash) with unique seeds. Videos come from
test-videos.co.uk and filesamples.com (public sample clips). All files are
stored under data/demo_media/ which is ignored by git. They are illustrative
demo attachments, not measurements or evidence of real events.

Usage:
    .venv/Scripts/python.exe scripts/fetch_demo_media.py
    .venv/Scripts/python.exe scripts/fetch_demo_media.py --images 300
"""

from __future__ import annotations

import argparse
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MEDIA_CACHE = ROOT / "data" / "demo_media"

VIDEOS = [
    (
        "video_01.mp4",
        "https://test-videos.co.uk/vids/bigbuckbunny/mp4/h264/360/Big_Buck_Bunny_360_10s_1MB.mp4",
    ),
    (
        "video_02.mp4",
        "https://test-videos.co.uk/vids/sintel/mp4/h264/360/Sintel_360_10s_1MB.mp4",
    ),
    (
        "video_03.mp4",
        "https://test-videos.co.uk/vids/jellyfish/mp4/h264/360/Jellyfish_360_10s_1MB.mp4",
    ),
    (
        "video_04.mp4",
        "https://filesamples.com/samples/video/mp4/sample_640x360.mp4",
    ),
]


def _download(url: str, destination: Path, min_bytes: int = 1000) -> bool:
    if destination.is_file() and destination.stat().st_size >= min_bytes:
        return False
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "WitnessWorldLocalDemo/1.0 (illustrative demo media)"},
    )
    with urllib.request.urlopen(request, timeout=45) as response:
        data = response.read()
    if len(data) < min_bytes:
        raise RuntimeError(f"Downloaded file is too small: {url}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".part")
    temporary.write_bytes(data)
    temporary.replace(destination)
    return True


def ensure_media(image_count: int = 300, include_videos: bool = True) -> dict[str, int]:
    MEDIA_CACHE.mkdir(parents=True, exist_ok=True)
    images = []
    for index in range(1, image_count + 1):
        name = f"varied_{index:03d}.jpg"
        url = f"https://picsum.photos/seed/ww-commons-{index:03d}/640/480"
        images.append((url, MEDIA_CACHE / name))

    def fetch_image(item: tuple[str, Path]) -> int:
        url, destination = item
        try:
            return 1 if _download(url, destination, min_bytes=5000) else 0
        except Exception as exc:  # noqa: BLE001
            print(f"Image failed: {destination.name}: {exc}", file=sys.stderr, flush=True)
            return 0

    downloaded_images = 0
    with ThreadPoolExecutor(max_workers=8) as pool:
        for result in pool.map(fetch_image, images):
            downloaded_images += result

    downloaded_videos = 0
    if include_videos:
        for name, url in VIDEOS:
            try:
                if _download(url, MEDIA_CACHE / name, min_bytes=100_000):
                    downloaded_videos += 1
            except Exception as exc:  # noqa: BLE001
                print(f"Video failed: {name}: {exc}", file=sys.stderr, flush=True)

    available_images = len(list(MEDIA_CACHE.glob("varied_*.jpg")))
    available_videos = len(list(MEDIA_CACHE.glob("video_*.mp4")))
    print(
        f"Media ready: {available_images} varied images, {available_videos} videos "
        f"(downloaded {downloaded_images} images, {downloaded_videos} videos).",
        flush=True,
    )
    return {"images": available_images, "videos": available_videos}


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch varied local demo media")
    parser.add_argument("--images", type=int, default=300)
    args = parser.parse_args()
    if args.images < 1:
        print("Image count must be positive.", file=sys.stderr)
        return 2
    ensure_media(args.images)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
