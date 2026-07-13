#!/usr/bin/env python3
"""Run the MongoDB-backed on-demand destination image variant worker.

Production usage:
    IMAGE_VARIANT_ON_DEMAND_ENABLED=true python scripts/run_image_variant_worker.py

Process a single queued job and exit:
    IMAGE_VARIANT_ON_DEMAND_ENABLED=true python scripts/run_image_variant_worker.py --once
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
from pathlib import Path
import signal
import socket
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.config import settings
from app.core.database import close_mongo_connection, connect_to_mongo
from app.services.image_variant_service import (
    ensure_image_variant_indexes,
    process_next_image_variant_job,
    reset_stale_image_variant_jobs,
)
from app.services.r2_storage_service import ensure_r2_configured

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger("bro_dewata_image_variant_worker")


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Process on-demand R2 image variant jobs")
    parser.add_argument("--once", action="store_true", help="Process at most one job and exit")
    parser.add_argument("--max-jobs", type=int, default=0, help="Exit after N jobs; 0 means unlimited")
    return parser.parse_args()


async def _run(args: argparse.Namespace) -> None:
    if not settings.IMAGE_VARIANT_ON_DEMAND_ENABLED:
        raise RuntimeError(
            "IMAGE_VARIANT_ON_DEMAND_ENABLED is false. Enable it only after reviewing R2/MongoDB settings."
        )
    ensure_r2_configured()

    await connect_to_mongo()
    await ensure_image_variant_indexes()
    recovered = await reset_stale_image_variant_jobs()
    if recovered:
        logger.warning("Recovered %s stale image variant job(s)", recovered)

    worker_id = f"{socket.gethostname()}-{os.getpid()}-{uuid.uuid4().hex[:8]}"
    stop_event = asyncio.Event()

    def request_stop(*_args) -> None:
        stop_event.set()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, request_stop)
        except NotImplementedError:  # Windows event loop
            signal.signal(sig, request_stop)

    processed = 0
    logger.info(
        "Image variant worker started worker_id=%s version=%s allowlist=%s",
        worker_id,
        settings.IMAGE_VARIANT_VERSION,
        settings.IMAGE_VARIANT_ALLOWED_SLUGS or "all",
    )

    try:
        while not stop_event.is_set():
            result = await process_next_image_variant_job(worker_id)
            if result is None:
                if args.once:
                    break
                try:
                    await asyncio.wait_for(
                        stop_event.wait(),
                        timeout=max(0.25, settings.IMAGE_VARIANT_WORKER_POLL_SECONDS),
                    )
                except asyncio.TimeoutError:
                    pass
                continue

            processed += 1
            logger.info("Processed image variant job: %s", result)
            if args.once or (args.max_jobs > 0 and processed >= args.max_jobs):
                break
    finally:
        await close_mongo_connection()
        logger.info("Image variant worker stopped after %s job(s)", processed)


def main() -> None:
    args = _parse_args()
    try:
        asyncio.run(_run(args))
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        logger.exception("Image variant worker failed: %s", exc)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
