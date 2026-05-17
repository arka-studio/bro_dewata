
import os
import json
import re
import zipfile
import xml.etree.ElementTree as ET


DEFAULT_COORDINATES = [115.1724843, -8.5418425]


def clean_text(value):
    if not value:
        return ""
    return re.sub(r"\s+", " ", value).strip()


def regex_search(pattern, text, flags=re.IGNORECASE | re.MULTILINE | re.DOTALL, default=""):
    match = re.search(pattern, text, flags)
    return clean_text(match.group(1)) if match else default


def clean_nama_tempat(filename):
    name = os.path.splitext(os.path.basename(filename))[0]
    name = re.sub(r"^\s*\d+[\s._-]+", "", name)
    name = re.sub(r"[_-]+", " ", name)
    return clean_text(name)


def clean_slug(raw_slug):
    slug = clean_text(raw_slug)
    slug = re.sub(r"^https?://[^/]+", "", slug, flags=re.IGNORECASE)
    slug = re.sub(r"^/(wisata-bali|activity|aktivitas|destinasi|tempat-wisata)/", "", slug, flags=re.IGNORECASE)
    slug = slug.strip("/")
    return slug


def parse_alamat(raw_alamat):
    alamat = clean_text(raw_alamat)

    kecamatan = regex_search(r"\bKec\.\s*([^,]+)", alamat)
    kabupaten = regex_search(r"\bKab(?:upaten|\.)\s*([^,]+)", alamat)
    kode_pos = regex_search(r"\b(\d{5})\b(?:\D*)$", alamat)
    provinsi = "Bali"

    detail_jalan = alamat

    if kecamatan:
        detail_jalan = re.split(r"\bKec\.\s*" + re.escape(kecamatan), detail_jalan, flags=re.IGNORECASE)[0]

    detail_jalan = re.sub(r"\bKab(?:upaten|\.)\s*[^,]+", "", detail_jalan, flags=re.IGNORECASE)
    detail_jalan = re.sub(r"\bBali\b", "", detail_jalan, flags=re.IGNORECASE)
    detail_jalan = re.sub(r"\b\d{5}\b", "", detail_jalan)
    detail_jalan = re.sub(r"\s*,\s*,+", ", ", detail_jalan)
    detail_jalan = detail_jalan.strip(" ,")

    return {
        "detail_jalan": clean_text(detail_jalan),
        "kecamatan": clean_text(kecamatan),
        "kabupaten": clean_text(kabupaten),
        "provinsi": provinsi,
        "kode_pos": clean_text(kode_pos),
        "alamat_lengkap": alamat,
    }


def parse_koordinat(text):
    matches = re.findall(r"(-?\d{1,2}\.\d+)\s*,\s*(-?\d{2,3}\.\d+)", text)

    for first, second in matches:
        first_float = float(first)
        second_float = float(second)

        if -9.5 <= first_float <= -7.5 and 114.0 <= second_float <= 116.0:
            return {
                "type": "Point",
                "coordinates": [second_float, first_float],
            }

        if 114.0 <= first_float <= 116.0 and -9.5 <= second_float <= -7.5:
            return {
                "type": "Point",
                "coordinates": [first_float, second_float],
            }

    return {
        "type": "Point",
        "coordinates": DEFAULT_COORDINATES,
    }


def detect_tipe_produk(folder_name):
    folder_upper = folder_name.upper()

    if "ACTIVITY" in folder_upper or "ADVENTURE" in folder_upper:
        return "aktivitas_pks", True

    return "destinasi_publik", False


def detect_jalur_wisata(text):
    normalized = text.lower()

    rules = [
        (r"\b(bedugul|mengwi|tabanan|baturiti|jatiluwih|pancasari|candikuning)\b", "Jalur Bedugul"),
        (r"\b(kuta|uluwatu|canggu|badung|seminyak|legian|jimbaran|nusa dua|pecatu|ungasan)\b", "Jalur Selatan"),
        (r"\b(ubud|gianyar|tegallalang|tampaksiring|sukawati|payangan)\b", "Jalur Ubud"),
        (r"\b(sanur|denpasar|renon|serangan)\b", "Jalur Denpasar"),
        (r"\b(karangasem|amed|candidasa|sidemen|tulamben|besakih|tirta gangga)\b", "Jalur Timur"),
        (r"\b(kintamani|bangli|batur|penglipuran)\b", "Jalur Kintamani"),
        (r"\b(lovina|buleleng|singaraja|munduk|banjar|pemuteran)\b", "Jalur Utara"),
        (r"\b(nusa penida|nusa lembongan|nusa ceningan|klungkung)\b", "Jalur Kepulauan"),
        (r"\b(jembrana|gilimanuk|negara|medewi)\b", "Jalur Barat"),
    ]

    for pattern, jalur in rules:
        if re.search(pattern, normalized, re.IGNORECASE):
            return jalur

    return "Jalur Umum"


def parse_faqs(text):
    faq_match = re.search(
        r"FAQ\s*\(Frequently Asked Questions\)(.*)$",
        text,
        re.IGNORECASE | re.MULTILINE | re.DOTALL,
    )

    if not faq_match:
        return []

    faq_text = faq_match.group(1).strip()
    faq_text = re.split(
        r"\n\s*(?:Kesimpulan|Penutup|Conclusion|Tags?|Kategori)\s*:?\s*\n",
        faq_text,
        maxsplit=1,
        flags=re.IGNORECASE,
    )[0]

    pattern = re.compile(
        r"(?:^|\n)\s*(?:\d+[\).]|Q\s*\d*[:.)-])\s*(?P<question>.*?\?)\s*"
        r"(?P<answer>.*?)(?=\n\s*(?:\d+[\).]|Q\s*\d*[:.)-])\s*.*?\?|$)",
        re.IGNORECASE | re.MULTILINE | re.DOTALL,
    )

    faqs = []
    for match in pattern.finditer(faq_text):
        question = clean_text(match.group("question"))
        answer = clean_text(match.group("answer"))
        answer = re.sub(r"^(?:A\s*\d*[:.)-]|Jawaban\s*:)\s*", "", answer, flags=re.IGNORECASE).strip()

        if question and answer:
            faqs.append({
                "question": question,
                "answer": answer,
            })

    return faqs


def parse_konten_halaman_website(text):
    match = re.search(
        r"Konten Halaman Website\s*(.*?)(?:\s*📍?\s*(?:Klik di Sini untuk Navigasi Google Maps|https?://(?:maps\.app\.goo\.gl|goo\.gl/maps|www\.google\.com/maps)[^\s]*|\[URL yang tidak valid dihapus\]))",
        text,
        re.IGNORECASE | re.MULTILINE | re.DOTALL,
    )

    if not match:
        return ""

    content = match.group(1).strip()
    content = re.sub(r"\n{3,}", "\n\n", content)
    return content


def parse_file_konten(text, filename, folder_name):
    nama_tempat = clean_nama_tempat(filename)

    raw_slug = regex_search(r"Slug:\s*(.*)", text, flags=re.IGNORECASE)
    slug = clean_slug(raw_slug)

    meta_title = regex_search(
        r"Meta Title:\s*(.*?)(?=Meta Description:|$)",
        text,
    )

    meta_description = regex_search(
        r"Meta Description:\s*(.*?)(?=Slug:|$)",
        text,
    )

    raw_alamat = regex_search(
        r"Alamat:\s*(.*?)(?=Estimasi|📍|$)",
        text,
    )

    tipe_produk, mandatory_lock = detect_tipe_produk(folder_name)

    return {
        "nama_tempat": nama_tempat,
        "slug": slug,
        "meta_data": {
            "title": meta_title,
            "description": meta_description,
        },
        "alamat": parse_alamat(raw_alamat),
        "koordinat": parse_koordinat(text),
        "tipe_produk": tipe_produk,
        "mandatory_lock": mandatory_lock,
        "jalur_wisata": detect_jalur_wisata(f"{folder_name}\n{raw_alamat}\n{text}"),
        "faqs": parse_faqs(text),
        "konten_halaman_website": parse_konten_halaman_website(text),
        "source": {
            "filename": os.path.basename(filename),
            "folder_name": folder_name,
        },
    }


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


def main():
    root_folder = input("Masukkan path folder root: ").strip().strip('"')
    results = []

    for dirpath, _, filenames in os.walk(root_folder):
        folder_name = os.path.basename(dirpath)

        for filename in filenames:
            if not filename.lower().endswith((".txt", ".md", ".docx")):
                continue

            filepath = os.path.join(dirpath, filename)

            try:
                text = read_text_file(filepath)
                parsed_data = parse_file_konten(text, filename, folder_name)
                results.append(parsed_data)
            except Exception as error:
                results.append({
                    "nama_tempat": clean_nama_tempat(filename),
                    "source": {
                        "filename": filename,
                        "folder_name": folder_name,
                        "filepath": filepath,
                    },
                    "error": str(error),
                })

    output_path = os.path.join(os.getcwd(), "activity_list.json")

    with open(output_path, "w", encoding="utf-8") as output_file:
        json.dump(results, output_file, ensure_ascii=False, indent=2)

    print(f"Berhasil menyimpan {len(results)} data ke {output_path}")


if __name__ == "__main__":
    main()
