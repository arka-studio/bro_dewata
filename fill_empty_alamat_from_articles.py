import json
import os
import re
import zipfile
import xml.etree.ElementTree as ET


JSON_FILE = "activity_list.json"
SUPPORTED_EXTENSIONS = (".docx", ".txt", ".md")


KABUPATEN_BY_FOLDER = {
    "BADUNG": "Badung",
    "TABANAN": "Tabanan",
    "GIANYAR": "Gianyar",
    "KLUNGKUNG": "Klungkung",
    "KARANGASEM": "Karangasem",
    "BULELENG": "Buleleng",
    "DENPASAR": "Denpasar",
    "BANGLI": "Bangli",
    "JEMBRANA": "Jembrana",
}


KECAMATAN_KEYWORDS = [
    "Abang",
    "Banjar",
    "Bangli",
    "Baturiti",
    "Bebandem",
    "Blahbatuh",
    "Buleleng",
    "Dawan",
    "Denpasar Barat",
    "Denpasar Selatan",
    "Denpasar Timur",
    "Denpasar Utara",
    "Gerokgak",
    "Gianyar",
    "Kediri",
    "Kintamani",
    "Klungkung",
    "Kuta",
    "Kuta Selatan",
    "Kuta Utara",
    "Mengwi",
    "Mendoyo",
    "Marga",
    "Nusa Penida",
    "Pekutatan",
    "Penebel",
    "Petang",
    "Sawan",
    "Selemadeg",
    "Selemadeg Barat",
    "Selemadeg Timur",
    "Seririt",
    "Sidemen",
    "Sukawati",
    "Susut",
    "Tabanan",
    "Tegallalang",
    "Tembuku",
    "Ubud",
]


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
    if not any(clean_text(alamat.get(field)) for field in checked_fields):
        return True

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
    alamat_lengkap = re.sub(r"[^a-z0-9]+", " ", alamat_lengkap).strip()
    has_location_admin = bool(clean_text(alamat.get("kecamatan")) or clean_text(alamat.get("kabupaten")))

    return not has_location_admin and (
        detail_jalan in generic_values or alamat_lengkap in generic_values
    )


def get_folder_kabupaten(item):
    folder_name = ((item.get("source") or {}).get("folder_name") or "").upper()

    for keyword, kabupaten in KABUPATEN_BY_FOLDER.items():
        if keyword in folder_name:
            return kabupaten

    return ""


def find_first(patterns, text):
    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE | re.MULTILINE | re.DOTALL)
        if match:
            return clean_text(match.group(1))
    return ""


def extract_explicit_address(text):
    return find_first(
        [
            r"\bAlamat\s*:\s*(.*?)(?=\n(?:Estimasi|Waktu Tempuh|Akses|Fasilitas|FAQ|📍)|$)",
            r"\bLokasi\s*:\s*(.*?)(?=\n(?:Estimasi|Waktu Tempuh|Akses|Fasilitas|FAQ|📍)|$)",
        ],
        text,
    )


def extract_location_sentence(text):
    patterns = [
        r"(?:terletak|berlokasi|berada)\s+(?:di|tepat di)\s+((?:Jl\.|Jalan|Banjar|Desa|Kelurahan|Kawasan)\s+.*?(?:Bali|Kabupaten\s+[A-Za-z\s]+|Kota\s+Denpasar)\.?)",
        r"(?:[\w\s()\"'-]+?)\s+(?:terletak|berlokasi|berada)\s+(?:di|tepat di)\s+((?:Jl\.|Jalan|Banjar|Desa|Kelurahan|Kawasan)\s+.*?(?:Bali|Kabupaten\s+[A-Za-z\s]+|Kota\s+Denpasar)\.?)",
        r"((?:Jl\.|Jalan|Banjar|Desa|Kelurahan|Kawasan)\s+.*?(?:Bali|Kabupaten\s+[A-Za-z\s]+|Kota\s+Denpasar)\.?)",
    ]
    return find_first(patterns, text)


def extract_kecamatan(text):
    kecamatan = find_first(
        [
            r"\bKec\.\s*([^,\n.]+)",
            r"\bKecamatan\s+([^,\n.]+)",
        ],
        text,
    )

    if kecamatan:
        return kecamatan

    for keyword in sorted(KECAMATAN_KEYWORDS, key=len, reverse=True):
        if re.search(rf"\b{re.escape(keyword)}\b", text, re.IGNORECASE):
            return keyword

    return ""


def extract_kabupaten(text, fallback=""):
    kabupaten = find_first(
        [
            r"\bKabupaten\s+([^,\n.]+)",
            r"\bKab\.\s*([^,\n.]+)",
            r"\bKota\s+(Denpasar)",
        ],
        text,
    )

    if kabupaten:
        return kabupaten

    for keyword, value in KABUPATEN_BY_FOLDER.items():
        if re.search(rf"\b{re.escape(value)}\b", text, re.IGNORECASE):
            return value

    return fallback


def extract_kode_pos(text):
    return find_first([r"\b(\d{5})\b"], text)


def build_detail_jalan(raw_address, kecamatan, kabupaten):
    detail = raw_address
    detail = re.sub(r"\bKec\.\s*[^,\n.]+", "", detail, flags=re.IGNORECASE)
    detail = re.sub(r"\bKecamatan\s+[^,\n.]+", "", detail, flags=re.IGNORECASE)
    detail = re.sub(r"\bKabupaten\s+[^,\n.]+", "", detail, flags=re.IGNORECASE)
    detail = re.sub(r"\bKab\.\s*[^,\n.]+", "", detail, flags=re.IGNORECASE)
    detail = re.sub(r"\bKota\s+Denpasar\b", "", detail, flags=re.IGNORECASE)
    detail = re.sub(r"\bBali\b", "", detail, flags=re.IGNORECASE)
    detail = re.sub(r"\b\d{5}\b", "", detail)

    for value in [kecamatan, kabupaten]:
        if value:
            detail = re.sub(rf"\b{re.escape(value)}\b", "", detail, flags=re.IGNORECASE)

    detail = re.sub(r"\s*,\s*,+", ", ", detail)
    return clean_text(detail)


def infer_alamat(item, article_text):
    content = item.get("konten_halaman_website") or ""
    text = f"{article_text}\n{content}\n{item.get('nama_tempat') or ''}\n{item.get('slug') or ''}"

    raw_address = extract_explicit_address(text) or extract_location_sentence(text)
    fallback_kabupaten = get_folder_kabupaten(item)
    kecamatan = extract_kecamatan(text)
    kabupaten = extract_kabupaten(text, fallback=fallback_kabupaten)
    kode_pos = extract_kode_pos(text)

    if not raw_address and (kecamatan or kabupaten):
        parts = []
        if kecamatan:
            parts.append(f"Kecamatan {kecamatan}")
        if kabupaten:
            parts.append(f"Kabupaten {kabupaten}" if kabupaten != "Denpasar" else "Kota Denpasar")
        parts.append("Bali")
        raw_address = ", ".join(parts)

    detail_jalan = build_detail_jalan(raw_address, kecamatan, kabupaten)

    return {
        "detail_jalan": detail_jalan,
        "kecamatan": clean_text(kecamatan),
        "kabupaten": clean_text(kabupaten),
        "provinsi": "Bali",
        "kode_pos": clean_text(kode_pos),
        "alamat_lengkap": clean_text(raw_address),
    }


def has_useful_alamat(alamat):
    return bool(alamat.get("alamat_lengkap") or alamat.get("kecamatan") or alamat.get("kabupaten"))


def main():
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
    updated = 0
    skipped = 0
    not_found = 0

    for item in data_list:
        if not is_alamat_empty(item):
            skipped += 1
            continue

        source = item.get("source") or {}
        filename = source.get("filename")
        filepath = files_by_name.get(filename)
        article_text = ""

        if filepath:
            try:
                article_text = read_text_file(filepath)
            except Exception as error:
                print(f"Gagal membaca {filename}: {error}")

        alamat = infer_alamat(item, article_text)

        if has_useful_alamat(alamat):
            item["alamat"] = alamat
            updated += 1
        else:
            not_found += 1

    with open(JSON_FILE, "w", encoding="utf-8") as file:
        json.dump(data_list, file, indent=2, ensure_ascii=False)

    print("Selesai mengisi alamat kosong dari artikel lokal.")
    print(f"Updated: {updated}")
    print(f"Skipped karena sudah punya alamat: {skipped}")
    print(f"Tetap kosong: {not_found}")


if __name__ == "__main__":
    main()
