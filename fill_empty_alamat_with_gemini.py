import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
import xml.etree.ElementTree as ET


JSON_FILE = "activity_list.json"
SUPPORTED_EXTENSIONS = (".docx", ".txt", ".md")
DEFAULT_MODEL = "gemini-2.5-flash"


def load_env_file(filepath=".env"):
    if not os.path.exists(filepath):
        return

    with open(filepath, "r", encoding="utf-8", errors="ignore") as file:
        for line in file:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue

            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")

            if key and key not in os.environ:
                os.environ[key] = value


load_env_file()

GEMINI_MODEL = os.getenv("GEMINI_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL
GEMINI_API_KEY = (os.getenv("GEMINI_API_KEY") or os.getenv("GENAI_API_KEY") or "").strip()
REQUEST_DELAY_SECONDS = float(os.getenv("GEMINI_REQUEST_DELAY", "0.75"))
MAX_ITEMS = int(os.getenv("GEMINI_MAX_ITEMS", "0") or "0")


def clean_text(value):
    if not value:
        return ""
    return re.sub(r"\s+", " ", str(value)).strip(" .,")


def read_docx_file(filepath):
    paragraphs = []
    namespace = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}

    with zipfile.ZipFile(filepath) as docx:
        xml_content = docx.read("word/document.xml")

    root = ET.fromstring(xml_content)

    for paragraph in root.findall(".//w:p", namespace):
        parts = []

        for node in paragraph.iter():
            if node.tag == f"{{{namespace['w']}}}t" and node.text:
                parts.append(node.text)
            elif node.tag == f"{{{namespace['w']}}}tab":
                parts.append("\t")
            elif node.tag == f"{{{namespace['w']}}}br":
                parts.append("\n")

        paragraph_text = "".join(parts).strip()
        if paragraph_text:
            paragraphs.append(paragraph_text)

    return "\n".join(paragraphs)


def read_text_file(filepath):
    if filepath.lower().endswith(".docx"):
        return read_docx_file(filepath)

    encodings = ["utf-8", "utf-8-sig", "cp1252", "latin-1"]

    for encoding in encodings:
        try:
            with open(filepath, "r", encoding=encoding) as file:
                return file.read()
        except UnicodeDecodeError:
            continue

    with open(filepath, "r", encoding="utf-8", errors="ignore") as file:
        return file.read()


def build_source_file_index(root_folder):
    files_by_name = {}

    for dirpath, _, filenames in os.walk(root_folder):
        for filename in filenames:
            if filename.lower().endswith(SUPPORTED_EXTENSIONS):
                files_by_name[filename] = os.path.join(dirpath, filename)

    return files_by_name


def is_alamat_empty(item):
    alamat = item.get("alamat") or {}
    checked_fields = ["detail_jalan", "kecamatan", "kabupaten", "kode_pos", "alamat_lengkap"]
    return not any(clean_text(alamat.get(field)) for field in checked_fields)


def is_generic_alamat(item):
    alamat = item.get("alamat") or {}
    generic_values = {
        "bali",
        "indonesia",
        "bali indonesia",
        "pedesaan bali",
        "pedesaan bali bali",
        "kawasan wisata",
        "kawasan wisata bali",
        "tepi pantai",
        "desa",
        "jalan",
        "-",
    }

    detail_jalan = clean_text(alamat.get("detail_jalan")).lower()
    alamat_lengkap = clean_text(alamat.get("alamat_lengkap")).lower()
    alamat_lengkap_normalized = re.sub(r"[^a-z0-9]+", " ", alamat_lengkap).strip()

    has_location_admin = bool(
        clean_text(alamat.get("kecamatan")) or clean_text(alamat.get("kabupaten"))
    )

    if has_location_admin:
        return False

    if detail_jalan in generic_values:
        return True

    if alamat_lengkap_normalized in generic_values:
        return True

    return False


def is_alamat_incomplete(item):
    alamat = item.get("alamat") or {}
    required_fields = ["kecamatan", "kabupaten", "kode_pos", "alamat_lengkap"]
    if any(not clean_text(alamat.get(field)) for field in required_fields):
        return True

    kode_pos = clean_text(alamat.get("kode_pos"))
    return not re.fullmatch(r"\d{5}", kode_pos)


def should_process_item(item):
    mode = os.getenv("GEMINI_FILL_MODE", "needs_fix").strip().lower()

    if mode == "empty":
        return is_alamat_empty(item) or is_generic_alamat(item)

    if mode == "incomplete":
        return is_alamat_incomplete(item)

    return is_alamat_empty(item) or is_generic_alamat(item) or is_alamat_incomplete(item)


def compact_article_context(text, max_chars=8000):
    if not text:
        return ""

    markers = [
        "Alamat:",
        "Lokasi:",
        "Konten Halaman Website",
        "Lokasi dan Fasilitas",
        "Fasilitas dan Akses",
        "Akses Lokasi",
        "terletak",
        "berlokasi",
    ]

    chunks = []
    lowered = text.lower()

    for marker in markers:
        index = lowered.find(marker.lower())
        if index != -1:
            chunks.append(text[index : index + 1600])

    if not chunks:
        chunks.append(text[:max_chars])

    context = "\n\n---\n\n".join(chunks)
    return context[:max_chars]


def extract_json_object(raw_text):
    if not raw_text:
        return {}

    raw_text = raw_text.strip()
    raw_text = re.sub(r"^```(?:json)?", "", raw_text, flags=re.IGNORECASE).strip()
    raw_text = re.sub(r"```$", "", raw_text).strip()

    match = re.search(r"\{.*\}", raw_text, re.DOTALL)
    if not match:
        return {}

    try:
        return json.loads(match.group(0))
    except json.JSONDecodeError:
        return {}


def build_prompt(item, article_context):
    existing_alamat = item.get("alamat") or {}

    return f"""
Kamu adalah data researcher untuk database destinasi wisata Bali.
Isi alamat destinasi berikut dalam JSON valid.

Aturan:
- Jawab HANYA JSON object valid.
- Gunakan konteks artikel dan pengetahuan umum jika konteks belum cukup.
- kode_pos wajib diisi dengan 5 digit kode pos Indonesia yang paling tepat untuk desa/kecamatan lokasi tersebut.
- Jika destinasi tidak memiliki kode pos spesifik, gunakan kode pos wilayah administrasi terdekat.
- Provinsi selalu "Bali".
- alamat_lengkap harus natural, ringkas, dan cocok untuk database.
- detail_jalan boleh berupa nama jalan, desa, kawasan, pura, pantai, atau landmark spesifik jika jalan tidak diketahui.
- Jangan isi field dengan teks generik seperti "Bali", "Indonesia", "kawasan wisata", atau "-".

Schema wajib:
{{
  "detail_jalan": "",
  "kecamatan": "",
  "kabupaten": "",
  "provinsi": "Bali",
  "kode_pos": "",
  "alamat_lengkap": ""
}}

Data item:
nama_tempat: {item.get("nama_tempat") or ""}
slug: {item.get("slug") or ""}
folder_source: {(item.get("source") or {}).get("folder_name") or ""}
alamat_existing: {json.dumps(existing_alamat, ensure_ascii=False)}

Konteks artikel:
{article_context}
""".strip()


def call_gemini(prompt, retries=3):
    if not GEMINI_API_KEY:
        return {}

    model = urllib.parse.quote(GEMINI_MODEL, safe="")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={GEMINI_API_KEY}"
    payload = {
        "contents": [
            {
                "role": "user",
                "parts": [{"text": prompt}],
            }
        ],
        "generationConfig": {
            "temperature": 0.1,
            "responseMimeType": "application/json",
        },
    }

    body = json.dumps(payload).encode("utf-8")

    for attempt in range(1, retries + 1):
        request = urllib.request.Request(
            url,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                result = json.loads(response.read().decode("utf-8"))
                parts = (
                    result.get("candidates", [{}])[0]
                    .get("content", {})
                    .get("parts", [])
                )
                text = "".join(part.get("text", "") for part in parts)
                return extract_json_object(text)
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", errors="ignore")
            print(f"  Gemini HTTP error attempt {attempt}: {error.code} {detail[:250]}")
        except Exception as error:
            print(f"  Gemini error attempt {attempt}: {error}")

        time.sleep(2 * attempt)

    return {}


def normalize_alamat(raw):
    if not isinstance(raw, dict):
        raw = {}

    return {
        "detail_jalan": clean_text(raw.get("detail_jalan")),
        "kecamatan": clean_text(raw.get("kecamatan")),
        "kabupaten": clean_text(raw.get("kabupaten")),
        "provinsi": "Bali",
        "kode_pos": clean_text(raw.get("kode_pos")),
        "alamat_lengkap": clean_text(raw.get("alamat_lengkap")),
    }


def has_useful_alamat(alamat):
    bad_values = {"", "-", "bali", "indonesia", "kawasan wisata"}
    values = [
        alamat.get("alamat_lengkap", "").lower(),
        alamat.get("kecamatan", "").lower(),
        alamat.get("kabupaten", "").lower(),
    ]
    has_basic_location = any(value and value not in bad_values for value in values)
    has_valid_kode_pos = bool(re.fullmatch(r"\d{5}", alamat.get("kode_pos", "")))
    return has_basic_location and has_valid_kode_pos


def save_json(data_list):
    with open(JSON_FILE, "w", encoding="utf-8") as file:
        json.dump(data_list, file, indent=2, ensure_ascii=False)


def main():
    if not GEMINI_API_KEY:
        print("GEMINI_API_KEY/GENAI_API_KEY belum ditemukan.")
        print("Pastikan .env berisi GENAI_API_KEY=... atau set env GEMINI_API_KEY.")
        return

    root_folder = input("Masukkan path folder root tour_list: ").strip().strip('"')

    if not os.path.isdir(root_folder):
        print(f"Folder tidak ditemukan: {root_folder}")
        return

    if not os.path.exists(JSON_FILE):
        print(f"File {JSON_FILE} tidak ditemukan.")
        return

    with open(JSON_FILE, "r", encoding="utf-8") as file:
        data_list = json.load(file)

    files_by_name = build_source_file_index(root_folder)
    targets = [item for item in data_list if should_process_item(item)]

    if MAX_ITEMS > 0:
        targets = targets[:MAX_ITEMS]

    print(f"Model: {GEMINI_MODEL}")
    print(f"Target item: {len(targets)}")

    updated = 0
    failed = 0

    for target_index, item in enumerate(targets, start=1):
        nama = item.get("nama_tempat") or item.get("slug") or f"item-{target_index}"
        source = item.get("source") or {}
        filename = source.get("filename")
        filepath = files_by_name.get(filename)
        article_text = ""

        if filepath:
            try:
                article_text = read_text_file(filepath)
            except Exception as error:
                print(f"[{target_index}/{len(targets)}] Gagal baca artikel {filename}: {error}")

        article_context = compact_article_context(
            f"{article_text}\n\n{item.get('konten_halaman_website') or ''}"
        )

        print(f"[{target_index}/{len(targets)}] Isi alamat: {nama}")
        raw_alamat = call_gemini(build_prompt(item, article_context))
        alamat = normalize_alamat(raw_alamat)

        if has_useful_alamat(alamat):
            item["alamat"] = alamat
            updated += 1
            save_json(data_list)
            print(f"  OK: {alamat['alamat_lengkap']}")
        else:
            failed += 1
            print("  Gagal: response tidak usable.")

        time.sleep(REQUEST_DELAY_SECONDS)

    save_json(data_list)
    print("Selesai.")
    print(f"Updated: {updated}")
    print(f"Failed: {failed}")
    print(f"Skipped: {len(data_list) - len(targets)}")


if __name__ == "__main__":
    main()
