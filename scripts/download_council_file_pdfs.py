from __future__ import annotations

import io
import sys
import zipfile
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


API_BASE = "http://127.0.0.1:8000"
DESTINATION_ROOT = Path("/Users/rehaananjaria/Visic/CouncilFiles")
START_SUFFIX = 2
END_SUFFIX = 33
USER_AGENT = "scrape-cf-batch/1.0"


def council_file_numbers() -> list[str]:
    return [f"17-0090-S{suffix}" for suffix in range(START_SUFFIX, END_SUFFIX + 1)]


def download_zip(council_file: str) -> bytes:
    url = f"{API_BASE}/council-files/{council_file}/pdfs"
    request = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(request, timeout=120) as response:
        return response.read()


def extract_zip_bytes(zip_bytes: bytes, destination: Path) -> None:
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        zf.extractall(destination)


def main() -> int:
    DESTINATION_ROOT.mkdir(parents=True, exist_ok=True)
    failures: list[str] = []

    for council_file in council_file_numbers():
        destination = DESTINATION_ROOT / council_file
        destination.mkdir(parents=True, exist_ok=True)

        try:
            zip_bytes = download_zip(council_file)
            extract_zip_bytes(zip_bytes, destination)
            print(f"downloaded {council_file} -> {destination}")
        except (HTTPError, URLError, TimeoutError, zipfile.BadZipFile) as exc:
            failures.append(f"{council_file}: {exc}")
            print(f"failed {council_file}: {exc}", file=sys.stderr)

    if failures:
        print("failures:", file=sys.stderr)
        for failure in failures:
            print(failure, file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
