# On-demand destination image variants

The feature is disabled by default. A destination visit creates one MongoDB job only when the destination is enabled and its image metadata is incomplete. The web request keeps using the original image and never waits for Pillow or R2 uploads.

## R2 output layout

Original objects are not modified:

```text
bro_dewata/{slug}/1.webp
```

Variants are versioned and immutable:

```text
bro_dewata/{slug}/variants/v1/1-480.webp
bro_dewata/{slug}/variants/v1/1-768.webp
bro_dewata/{slug}/variants/v1/1-1280.webp
```

Gallery images use `320`, `768`, and `1280`. The first/hero image uses `480`, `768`, and `1280`.

## Safe canary configuration

Start with one destination:

```env
IMAGE_VARIANT_ON_DEMAND_ENABLED=true
IMAGE_VARIANT_ALLOWED_SLUGS=pemulan-bali-farm-cooking-school-ubud
IMAGE_VARIANT_VERSION=1
IMAGE_VARIANT_WEBP_QUALITY=80
IMAGE_VARIANT_MAX_IMAGES_PER_DESTINATION=10
IMAGE_VARIANT_WORKER_POLL_SECONDS=2
```

The existing R2 variables must also be configured:

```env
R2_ACCOUNT_ID=...
R2_ACCESS_KEY_ID=...
R2_SECRET_ACCESS_KEY=...
R2_BUCKET=...
R2_PUBLIC_BASE_URL=https://cdn.brodewata.com
```

## Worker

Run continuously as a separate process:

```bash
python scripts/run_image_variant_worker.py
```

Process one queued job during verification:

```bash
python scripts/run_image_variant_worker.py --once
```

The worker:

1. Atomically claims one MongoDB job.
2. Reads each original from R2.
3. Rejects small, extreme-ratio, invalid, or oversized images.
4. Generates WebP variants without upscaling.
5. Uploads variants with `Cache-Control: public, max-age=31536000, immutable`.
6. Updates `enrichment.image_items[].variants` using array filters.
7. Retries transient failures after 1 minute, 10 minutes, and 1 hour.

## Canary verification

1. Deploy with the feature disabled and confirm destination pages are unchanged.
2. Start the worker with the canary environment.
3. Enable the web process with the same canary slug.
4. Open the Pemulan destination once.
5. Confirm one document exists in `image_variant_jobs` for version `1`.
6. Confirm objects appear under `variants/v1/` in R2.
7. Confirm MongoDB contains `variant_status: completed`, `source_etag`, and `variants`.
8. Open the page again and inspect the hero `<img>` for `srcset`, `fetchpriority="high"`, and the versioned R2 URLs.
9. Confirm thumbnails use `loading="lazy"` and `fetchpriority="low"`.
10. Run PageSpeed again.

## Rollout

After the canary is stable, add several comma-separated slugs to `IMAGE_VARIANT_ALLOWED_SLUGS`. Remove the allowlist only after CPU, memory, MongoDB jobs, R2 uploads, and output sizes are stable.

## Rollback

Set:

```env
IMAGE_VARIANT_ON_DEMAND_ENABLED=false
```

Then stop the worker. Original images remain untouched and the page automatically falls back to them. Existing variant objects and MongoDB metadata can remain in place.
