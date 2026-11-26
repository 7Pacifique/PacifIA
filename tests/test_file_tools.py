import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from docx import Document

from tools.files import delete_file, open_file, search_files
from tools.reading import read_text_file
from tools.writing import create_notepad_file


class FileToolTests(unittest.TestCase):
    def test_search_finds_exact_stem_and_reports_folder_without_full_path(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            documents = root / "Documents"
            documents.mkdir()
            (documents / "Compte rendu.docx").touch()

            result = search_files("Compte rendu", str(root))

        self.assertIn("Compte rendu.docx", result)
        self.assertIn("dossier Documents", result)
        self.assertNotIn(str(root), result)

    def test_open_file_resolves_name_without_extension(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "notes.txt"
            target.touch()
            with patch("tools.files.os.startfile", create=True) as startfile:
                result = open_file(str(target.with_suffix("")))

        self.assertIn("a été ouvert", result)
        startfile.assert_called_once_with(str(target))

    def test_open_file_uses_folder_hint_to_resolve_duplicate_names(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            documents = root / "Documents"
            downloads = root / "Downloads"
            documents.mkdir()
            downloads.mkdir()
            document_file = documents / "rapport.docx"
            download_file = downloads / "rapport.docx"
            download_file.touch()
            document_file.touch()
            with patch(
                "tools.files.find_files_by_exact_name",
                return_value=[document_file, download_file],
            ), patch("tools.files.os.startfile", create=True) as startfile:
                result = open_file("rapport", folder=str(documents))

        self.assertIn("a été ouvert", result)
        startfile.assert_called_once_with(str(document_file))

    def test_read_docx_by_stem_extracts_paragraph_and_table_text(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "rapport.docx"
            document = Document()
            document.add_paragraph("Résumé du projet")
            table = document.add_table(rows=1, cols=2)
            table.cell(0, 0).text = "Statut"
            table.cell(0, 1).text = "Terminé"
            document.save(target)

            result = read_text_file(str(target.with_suffix("")))

        self.assertIn("Résumé du projet", result)
        self.assertIn("Statut | Terminé", result)

    def test_read_text_file_decodes_windows_1252_when_not_utf8(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "notes.txt"
            target.write_bytes(b"caf\xe9")
            with patch("tools.reading._resolve_exact_files", return_value=[target]):
                result = read_text_file(target.name)

        self.assertIn("café", result)
        self.assertNotIn("�", result)

    def test_create_notepad_file_writes_utf8_without_overwriting_and_opens_it(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            content = "Texte français à conserver."
            with patch("tools.writing.Path.home", return_value=root), patch(
                "tools.writing.subprocess.Popen"
            ) as popen:
                first_result = create_notepad_file("Copie de notes", content)
                second_result = create_notepad_file("Copie de notes", "Autre texte")

            first = root / "Documents" / "Copie de notes.txt"
            second = root / "Documents" / "Copie de notes (2).txt"
            self.assertIn("ouvert dans Bloc-notes", first_result)
            self.assertIn("Copie de notes (2).txt", second_result)
            self.assertEqual(first.read_text(encoding="utf-8"), content)
            self.assertEqual(second.read_text(encoding="utf-8"), "Autre texte")
            self.assertEqual(popen.call_count, 2)

    def test_delete_file_still_requires_explicit_confirmation(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "keep.txt"
            target.touch()

            result = delete_file(str(target))

            self.assertIn("confirmation requise", result)
            self.assertTrue(target.exists())


if __name__ == "__main__":
    unittest.main()
