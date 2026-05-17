
import os
import re
import json
import time
import hashlib
import urllib.request
import urllib.error
from io import BytesIO
from urllib.parse import quote_plus

from PIL import Image

try:
    from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError  # type: ignore[import]
except ImportError:
    sync_playwright = None
    PlaywrightTimeoutError = Exception

JSON_FILE = "activity_list.json"
IMG_DIR = "static/uploads/activity"
JSON_IMAGE_PREFIX = "/static/uploads/activity"
MAX_IMAGES_PER_PLACE = 10
DEFAULT_TIMEOUT = 20000
HEADLESS = True


def safe_slug(value):
    value = (value or "").strip().lower()
    value = re.sub(r"[^a-z0-9]+", "-", value)
    value = re.sub(r"-+", "-", value).strip("-")
    return value or hashlib.md5(str(time.time()).encode()).hexdigest()[:12]


def normalize_google_image_url(url):
    if not url:
        return ""

    url = url.strip()

    if not is_google_image_url(url):
        return ""

    url = re.sub(r"=w\d+-h\d+[^&]*", "=s1600", url)
    url = re.sub(r"=s\d+[^&]*", "=s1600", url)

    return url


def is_google_image_url(url):
    if not url:
        return False

    return (
        "googleusercontent.com" in url
        or "lh3.googleusercontent.com" in url
        or "lh4.googleusercontent.com" in url
        or "lh5.googleusercontent.com" in url
        or "lh6.googleusercontent.com" in url
    )


def save_image_as_webp(content, save_path):
    with Image.open(BytesIO(content)) as image:
        if image.mode not in ("RGB", "RGBA"):
            image = image.convert("RGB")
        image.save(save_path, "WEBP", quality=85, method=6)


def download_image(url, save_path, page=None):
    try:
        if page:
            response = page.context.request.get(
                url,
                timeout=DEFAULT_TIMEOUT,
                headers={
                    "User-Agent": (
                        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) "
                        "Chrome/124.0.0.0 Safari/537.36"
                    ),
                    "Referer": "https://www.google.com/maps",
                },
            )

            if response.ok:
                content = response.body()
                if content and len(content) > 1024:
                    save_image_as_webp(content, save_path)
                    return True

        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124.0.0.0 Safari/537.36"
                ),
                "Referer": "https://www.google.com/maps",
            },
        )
        with urllib.request.urlopen(req, timeout=15) as response:
            content = response.read()
            if content and len(content) > 1024:
                save_image_as_webp(content, save_path)
                return True

    except Exception as e:
        print(f"   Gagal download gambar: {e}")

    return False


def json_image_path_to_local_path(image_path):
    if not image_path:
        return ""

    normalized_path = image_path.replace("\\", "/").strip()

    if normalized_path.startswith(JSON_IMAGE_PREFIX + "/"):
        file_name = normalized_path.rsplit("/", 1)[-1]
        return os.path.join(IMG_DIR, file_name)

    if normalized_path.startswith("/"):
        normalized_path = normalized_path.lstrip("/")

    return normalized_path


def has_existing_images(item):
    images = item.get("images")

    if not isinstance(images, list) or not images:
        return False

    for image_path in images:
        local_path = json_image_path_to_local_path(image_path)

        if (
            isinstance(image_path, str)
            and image_path.startswith(JSON_IMAGE_PREFIX + "/")
            and image_path.lower().endswith(".webp")
            and os.path.exists(local_path)
        ):
            return True

    return False


def accept_google_consent(page):
    selectors = [
        "button:has-text('Accept all')",
        "button:has-text('I agree')",
        "button:has-text('Terima semua')",
        "button:has-text('Saya setuju')",
        "form[action*='consent'] button",
    ]

    for selector in selectors:
        try:
            button = page.locator(selector).first
            if button.count() > 0 and button.is_visible(timeout=1500):
                button.click(timeout=3000)
                page.wait_for_load_state("domcontentloaded", timeout=DEFAULT_TIMEOUT)
                return
        except Exception:
            continue


def click_first_visible(page, selectors):
    for selector in selectors:
        try:
            locator = page.locator(selector).first
            if locator.count() > 0 and locator.is_visible(timeout=3000):
                locator.click(timeout=5000)
                return True
        except Exception:
            continue

    return False


def open_place_result_if_needed(page):
    selectors = [
        "a[href*='/maps/place/']",
        "div[role='article'] a[href*='/maps/place/']",
        "div.Nv2PK a[href*='/maps/place/']",
    ]

    for selector in selectors:
        try:
            locator = page.locator(selector).first
            if locator.count() > 0 and locator.is_visible(timeout=3000):
                locator.click(timeout=5000)
                page.wait_for_load_state("networkidle", timeout=DEFAULT_TIMEOUT)
                page.wait_for_timeout(2000)
                return True
        except Exception:
            continue

    return False


def open_photo_gallery(page):
    photo_selectors = [
        "button[aria-label*='Photos']",
        "button[aria-label*='Foto']",
        "button[aria-label*='photos']",
        "button[aria-label*='foto']",
        "button:has-text('Photos')",
        "button:has-text('Foto')",
        "button:has-text('All')",
        "button:has-text('Semua')",
        "div[role='button'][aria-label*='Photos']",
        "div[role='button'][aria-label*='Foto']",
        "div[role='button']:has-text('Photos')",
        "div[role='button']:has-text('Foto')",
        "img[src*='googleusercontent.com']",
    ]

    if click_first_visible(page, photo_selectors):
        page.wait_for_timeout(3000)
        return True

    try:
        imgs = page.locator("img[src*='googleusercontent.com']")
        count = min(imgs.count(), 5)

        for index in range(count):
            img = imgs.nth(index)
            box = img.bounding_box()
            if box and box["width"] >= 120 and box["height"] >= 80:
                img.click(timeout=5000)
                page.wait_for_timeout(3000)
                return True
    except Exception:
        pass

    return False


def scroll_photo_panel(page):
    scrollable_selectors = [
        "div[role='main']",
        "div[aria-label*='Photos']",
        "div[aria-label*='Foto']",
        "div.m6QErb",
        "div.DxyBCb",
    ]

    for _ in range(8):
        scrolled = False

        for selector in scrollable_selectors:
            try:
                locator = page.locator(selector).last
                if locator.count() > 0:
                    locator.evaluate("(el) => el.scrollBy(0, 900)")
                    scrolled = True
                    break
            except Exception:
                continue

        if not scrolled:
            page.mouse.wheel(0, 900)

        page.wait_for_timeout(900)


def collect_image_urls(page, limit=MAX_IMAGES_PER_PLACE):
    urls = []

    def add_url(raw_url):
        url = normalize_google_image_url(raw_url)
        if url and url not in urls:
            urls.append(url)

    try:
        extracted = page.evaluate(
            """
            () => {
                const urls = [];
                const nodes = Array.from(document.querySelectorAll('img'));

                for (const img of nodes) {
                    const src = img.currentSrc || img.src || '';
                    const width = img.naturalWidth || img.width || 0;
                    const height = img.naturalHeight || img.height || 0;

                    if (
                        src.includes('googleusercontent.com') &&
                        width >= 120 &&
                        height >= 80
                    ) {
                        urls.push(src);
                    }
                }

                const bgNodes = Array.from(document.querySelectorAll('[style*="googleusercontent.com"]'));

                for (const node of bgNodes) {
                    const style = node.getAttribute('style') || '';
                    const matches = style.match(/https?:\\/\\/[^"'()\\s]+googleusercontent\\.com[^"'()\\s]+/g) || [];
                    for (const match of matches) {
                        urls.push(match);
                    }
                }

                return urls;
            }
            """
        )

        for raw_url in extracted:
            add_url(raw_url)
            if len(urls) >= limit:
                return urls[:limit]

    except Exception:
        pass

    try:
        img_locators = page.locator("img")
        count = img_locators.count()

        for index in range(count):
            raw_url = img_locators.nth(index).get_attribute("src")
            add_url(raw_url)

            if len(urls) >= limit:
                break

    except Exception:
        pass

    return urls[:limit]


def scrape_images_for_place(page, nama_tempat):
    search_url = f"https://www.google.com/maps/search/{quote_plus(nama_tempat)}"
    page.goto(search_url, wait_until="domcontentloaded", timeout=DEFAULT_TIMEOUT)
    accept_google_consent(page)

    try:
        page.wait_for_load_state("networkidle", timeout=DEFAULT_TIMEOUT)
    except PlaywrightTimeoutError:
        pass

    page.wait_for_timeout(3000)
    open_place_result_if_needed(page)
    open_photo_gallery(page)
    scroll_photo_panel(page)

    image_urls = collect_image_urls(page, MAX_IMAGES_PER_PLACE)

    if len(image_urls) < MAX_IMAGES_PER_PLACE:
        scroll_photo_panel(page)
        image_urls = collect_image_urls(page, MAX_IMAGES_PER_PLACE)

    return image_urls[:MAX_IMAGES_PER_PLACE]


def main():
    if sync_playwright is None:
        print("Package Playwright belum terpasang. Jalankan: python -m pip install playwright")
        return

    os.makedirs(IMG_DIR, exist_ok=True)

    if not os.path.exists(JSON_FILE):
        print(f"File {JSON_FILE} tidak ditemukan.")
        return

    with open(JSON_FILE, "r", encoding="utf-8") as f:
        data_list = json.load(f)

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=HEADLESS,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--disable-dev-shm-usage",
                "--no-sandbox",
            ],
        )

        context = browser.new_context(
            viewport={"width": 1280, "height": 800},
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
            locale="id-ID",
            timezone_id="Asia/Makassar",
        )

        page = context.new_page()
        page.set_default_timeout(DEFAULT_TIMEOUT)

        for index, item in enumerate(data_list, start=1):
            nama = item.get("nama_tempat")
            slug = safe_slug(item.get("slug") or nama)

            if not nama:
                print(f"[{index}/{len(data_list)}] Lewati item tanpa nama_tempat.")
                continue

            if has_existing_images(item):
                print(f"[{index}/{len(data_list)}] Lewati, images sudah ada: {nama}")
                continue

            print(f"[{index}/{len(data_list)}] Mencari foto untuk: {nama}")
            item["images"] = []

            try:
                image_urls = scrape_images_for_place(page, nama)
                downloaded_index = 1

                for img_url in image_urls:
                    file_name = f"{slug}_{downloaded_index}.webp"
                    local_path = os.path.join(IMG_DIR, file_name)
                    json_path = f"{JSON_IMAGE_PREFIX}/{file_name}"

                    if download_image(img_url, local_path, page=page):
                        item["images"].append(json_path)
                        downloaded_index += 1

                    if len(item["images"]) >= MAX_IMAGES_PER_PLACE:
                        break

                print(f"   Berhasil mengunduh {len(item['images'])} gambar.")

            except Exception as err:
                print(f"   Gagal memproses {nama}. Error: {err}")
                continue

            with open(JSON_FILE, "w", encoding="utf-8") as f:
                json.dump(data_list, f, indent=2, ensure_ascii=False)

        context.close()
        browser.close()

    with open(JSON_FILE, "w", encoding="utf-8") as f:
        json.dump(data_list, f, indent=2, ensure_ascii=False)

    print("Selesai. File JSON telah diperbarui.")


if __name__ == "__main__":
    main()
