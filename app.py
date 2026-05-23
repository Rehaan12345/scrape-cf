from __future__ import annotations

import asyncio
import io
import posixpath
import re
import zipfile
from dataclasses import dataclass
from typing import Iterable
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse, StreamingResponse


BASE_URL = "https://cityclerk.lacity.org/lacityclerkconnect/index.cfm"
USER_AGENT = "scrape-cf/1.0"
REQUEST_TIMEOUT_SECONDS = 60.0

app = FastAPI(title="Council File PDF Scraper")


@dataclass(frozen=True)
class DownloadedPdf:
    filename: str
    source_url: str
    content: bytes


@dataclass(frozen=True)
class PdfLinkSummary:
    all_pdf_urls: list[str]
    unique_pdf_urls: list[str]


def build_record_url(council_file: str) -> str:
    return f"{BASE_URL}?fa=ccfi.viewrecord&cfnumber={council_file}"


def sanitize_filename(filename: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", filename).strip("._")
    return cleaned or "document.pdf"


def unique_filenames(filenames: Iterable[str]) -> list[str]:
    seen: dict[str, int] = {}
    unique: list[str] = []

    for filename in filenames:
        count = seen.get(filename, 0) + 1
        seen[filename] = count

        if count == 1:
            unique.append(filename)
            continue

        stem, dot, suffix = filename.rpartition(".")
        if not dot:
            stem = filename
            suffix = ""

        deduped = f"{stem}-{count}.{suffix}" if suffix else f"{stem}-{count}"
        unique.append(deduped)

    return unique


def extract_pdf_links(html: str, page_url: str) -> PdfLinkSummary:
    soup = BeautifulSoup(html, "html.parser")
    seen: set[str] = set()
    all_pdf_urls: list[str] = []
    unique_pdf_urls: list[str] = []

    for anchor in soup.find_all("a", href=True):
        href = anchor["href"].strip()
        if not href:
            continue

        absolute_url = urljoin(page_url, href)
        parsed = urlparse(absolute_url)
        if not parsed.scheme.startswith("http"):
            continue

        if not parsed.path.lower().endswith(".pdf"):
            continue

        all_pdf_urls.append(absolute_url)

        if absolute_url in seen:
            continue

        seen.add(absolute_url)
        unique_pdf_urls.append(absolute_url)

    return PdfLinkSummary(
        all_pdf_urls=all_pdf_urls,
        unique_pdf_urls=unique_pdf_urls,
    )


async def fetch_record_html(client: httpx.AsyncClient, council_file: str) -> str:
    response = await client.get(build_record_url(council_file))
    response.raise_for_status()
    return response.text


async def download_pdf(client: httpx.AsyncClient, url: str) -> DownloadedPdf:
    response = await client.get(url)
    response.raise_for_status()

    content_type = response.headers.get("content-type", "").lower()
    if "pdf" not in content_type and not urlparse(str(response.url)).path.lower().endswith(".pdf"):
        raise HTTPException(status_code=502, detail=f"Non-PDF response returned for {url}")

    raw_name = posixpath.basename(urlparse(str(response.url)).path) or "document.pdf"
    return DownloadedPdf(
        filename=sanitize_filename(raw_name),
        source_url=str(response.url),
        content=response.content,
    )


async def scrape_council_file_pdfs(council_file: str) -> list[DownloadedPdf]:
    headers = {"User-Agent": USER_AGENT}
    timeout = httpx.Timeout(REQUEST_TIMEOUT_SECONDS)

    async with httpx.AsyncClient(headers=headers, timeout=timeout, follow_redirects=True) as client:
        html = await fetch_record_html(client, council_file)
        page_url = build_record_url(council_file)
        pdf_link_summary = extract_pdf_links(html, page_url)
        pdf_links = pdf_link_summary.unique_pdf_urls

        if not pdf_links:
            raise HTTPException(
                status_code=404,
                detail=f"No PDFs found for council file {council_file}",
            )

        downloads = await asyncio.gather(*(download_pdf(client, link) for link in pdf_links))
        resolved_names = unique_filenames([item.filename for item in downloads])

        return [
            DownloadedPdf(
                filename=resolved_name,
                source_url=item.source_url,
                content=item.content,
            )
            for item, resolved_name in zip(downloads, resolved_names, strict=True)
        ]


def build_zip_bytes(downloads: list[DownloadedPdf]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for item in downloads:
            zf.writestr(item.filename, item.content)
    buffer.seek(0)
    return buffer.getvalue()


@app.get("/health")
async def healthcheck() -> JSONResponse:
    return JSONResponse({"status": "ok"})


@app.get("/council-files/{council_file}/pdf-links")
async def get_pdf_links(council_file: str) -> JSONResponse:
    headers = {"User-Agent": USER_AGENT}
    timeout = httpx.Timeout(REQUEST_TIMEOUT_SECONDS)

    async with httpx.AsyncClient(headers=headers, timeout=timeout, follow_redirects=True) as client:
        html = await fetch_record_html(client, council_file)
        pdf_link_summary = extract_pdf_links(html, build_record_url(council_file))

    if not pdf_link_summary.unique_pdf_urls:
        raise HTTPException(
            status_code=404,
            detail=f"No PDFs found for council file {council_file}",
        )

    return JSONResponse(
        {
            "council_file": council_file,
            "record_url": build_record_url(council_file),
            "total_pdf_links_found": len(pdf_link_summary.all_pdf_urls),
            "total_repeated_links": len(pdf_link_summary.all_pdf_urls) - len(pdf_link_summary.unique_pdf_urls),
            "unique_pdf_count": len(pdf_link_summary.unique_pdf_urls),
            "pdf_urls": pdf_link_summary.unique_pdf_urls,
        }
    )


@app.get("/council-files/{council_file}/pdfs")
async def get_pdfs_zip(council_file: str) -> StreamingResponse:
    try:
        downloads = await scrape_council_file_pdfs(council_file)
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 404:
            raise HTTPException(
                status_code=404,
                detail=f"Council file page not found for {council_file}",
            ) from exc
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    zip_bytes = build_zip_bytes(downloads)
    filename = sanitize_filename(f"{council_file}-pdfs.zip")

    return StreamingResponse(
        io.BytesIO(zip_bytes),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
