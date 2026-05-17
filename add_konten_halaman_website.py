import json
import os
import re
import zipfile
import xml.etree.ElementTree as ET


JSON_FILE = "activity_list.json"
TARGET_FIELD = "konten_halaman_website"
SUPPORTED_EXTENSIONS = (".docx", ".txt", ".md")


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


def build_source_file_index(root_folder):
    files_by_name = {}

    for dirpath, _, filenames in os.walk(root_folder):
        for filename in filenames:
            if filename.lower().endswith(SUPPORTED_EXTENSIONS):
                files_by_name[filename] = os.path.join(dirpath, filename)

    return files_by_name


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
    empty = 0
    missing = 0

    for item in data_list:
        source = item.get("source") or {}
        filename = source.get("filename")
        filepath = files_by_name.get(filename)

        if not filepath:
            item.setdefault(TARGET_FIELD, "")
            missing += 1
            continue

        try:
            text = read_text_file(filepath)
            content = parse_konten_halaman_website(text)
            item[TARGET_FIELD] = content

            if content:
                updated += 1
            else:
                empty += 1
        except Exception as error:
            item.setdefault(TARGET_FIELD, "")
            empty += 1
            print(f"Gagal membaca {filename}: {error}")

    with open(JSON_FILE, "w", encoding="utf-8") as file:
        json.dump(data_list, file, indent=2, ensure_ascii=False)

    print(f"Selesai update {TARGET_FIELD}.")
    print(f"Terisi: {updated}")
    print(f"Kosong: {empty}")
    print(f"File sumber tidak ditemukan: {missing}")


if __name__ == "__main__":
    main()
