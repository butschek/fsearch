"""Exercise fsearch.pyw with temporary files and simulated access failures."""

import gzip
import importlib.machinery
import importlib.util
import os
import stat
import sys
import tempfile
import unittest
from contextlib import ExitStack, nullcontext
from datetime import date, datetime
from pathlib import Path
from queue import Queue
from types import SimpleNamespace
from unittest.mock import Mock, patch


# Load the .pyw module without starting its GUI.
PROGRAM = Path(__file__).resolve().parents[2] / "fsearch.pyw"
loader = importlib.machinery.SourceFileLoader("fsearch_test", str(PROGRAM))
spec = importlib.util.spec_from_loader(loader.name, loader)
fsearch = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = fsearch
loader.exec_module(fsearch)


def search(cache, query, limit):
    return fsearch.search_cache(cache, fsearch.parse_query(query), limit)


class SearchTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.base = Path(workspace.name)
        self.project = self.base / "projekt"
        self.data = self.project / "Dateien %"
        self.data.mkdir(parents=True)
        for folder in ("leer", "privat", "privat-alt", "gesperrt"):
            directory = self.data / folder
            directory.mkdir()
            if folder != "leer":
                (directory / "Vertrag Ä.pdf").touch()
        self.external = self.base / "extern"
        self.external.mkdir()
        (self.external / "Angebot.txt").touch()
        self.cache = self.project / "archiv.cache"
        self.ini = self.project / "archiv.ini"
        self.ini.write_text(
            f"[index]\ninclude3 = ./Dateien %\ninclude10 = {self.external}\n"
            "exclude8 = ./Dateien %/privat\n[search]\nmax_results = 2\n",
            encoding="utf-8",
        )

    def rebuild(self):
        return fsearch.rebuild_cache(self.cache, fsearch.read_config(self.ini))

    def test_cache_paths_types_exact_exclusion_and_relocation(self):
        cache = self.rebuild()
        self.assertIn(fsearch.IndexEntry(str(self.data / "leer"), True), cache.entries)
        self.assertNotIn(fsearch.IndexEntry(str(self.data / "privat"), True), cache.entries)
        self.assertIn(fsearch.IndexEntry(str(self.data / "privat-alt"), True), cache.entries)
        lines = gzip.decompress(self.cache.read_bytes()).decode("utf-8").splitlines()
        self.assertIn(str(Path("Dateien %") / "leer") + os.sep, lines)
        self.assertIn(str(self.external / "Angebot.txt"), lines)

        moved = self.base / "verschoben"
        self.project.rename(moved)
        cache = fsearch.load_cache(moved / self.cache.name)
        path = moved / "Dateien %" / "privat-alt" / "Vertrag Ä.pdf"
        self.assertIn(fsearch.IndexEntry(str(path), False), cache.entries)
        self.assertIn(fsearch.IndexEntry(str(self.external / "Angebot.txt"), False), cache.entries)

    def test_cache_gzip_header_has_no_optional_fields_or_timestamp(self):
        self.rebuild()
        compressed = self.cache.read_bytes()
        self.assertEqual(compressed[:3], b"\x1f\x8b\x08")
        # The flag byte and the four MTIME bytes are zero.
        self.assertEqual(compressed[3:8], b"\0" * 5)
        self.assertIn(b"Angebot.txt", gzip.decompress(compressed))

    def test_missing_include_and_exclude_stop_before_scan(self):
        self.rebuild()
        previous = self.cache.read_bytes()
        config = fsearch.read_config(self.ini)
        config["index"]["include4"] = "./fehlt"
        config["index"]["exclude9"] = "./fehlt-ebenfalls"
        with patch.object(fsearch.os, "scandir") as scan:
            with self.assertRaises(ValueError) as error:
                fsearch.rebuild_cache(self.cache, config)
        scan.assert_not_called()
        self.assertIn("include4 = ./fehlt", str(error.exception))
        self.assertIn("exclude9 = ./fehlt-ebenfalls", str(error.exception))
        self.assertEqual(self.cache.read_bytes(), previous)

    def test_inaccessible_subdirectory_is_skipped(self):
        real_scan = os.scandir

        def scan(path):
            if path == self.data / "gesperrt":
                raise PermissionError("Test: access to subdirectory denied")
            return real_scan(path)

        with patch.object(fsearch.os, "scandir", side_effect=scan):
            cache = self.rebuild()
        self.assertFalse(any("gesperrt" in entry.path for entry in cache.entries))
        self.assertIn(fsearch.IndexEntry(str(self.data / "leer"), True), cache.entries)

    def test_directory_reparse_point_is_listed_without_descending(self):
        junction = self.data / "Junction"
        junction.mkdir()
        nested_file = junction / "Hidden.txt"
        nested_file.touch()
        real_scan = os.scandir
        junction_info = SimpleNamespace(
            st_mode=stat.S_IFDIR,
            st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT,
        )

        def scan(path):
            if path != self.data:
                return real_scan(path)
            with real_scan(path) as iterator:
                entries = [
                    SimpleNamespace(path=entry.path, stat=Mock(return_value=junction_info))
                    if Path(entry.path) == junction else entry
                    for entry in iterator
                ]
            return nullcontext(entries)

        with patch.object(fsearch.os, "scandir", side_effect=scan):
            cache = self.rebuild()
        self.assertIn(fsearch.IndexEntry(str(junction), True), cache.entries)
        self.assertNotIn(fsearch.IndexEntry(str(nested_file), False), cache.entries)

    def test_inaccessible_search_root_preserves_old_cache(self):
        self.rebuild()
        previous = self.cache.read_bytes()
        real_scan = os.scandir

        def scan(path):
            if path == self.external:
                raise PermissionError("Test: access to search root denied")
            return real_scan(path)

        with patch.object(fsearch.os, "scandir", side_effect=scan):
            with self.assertRaises(PermissionError):
                self.rebuild()
        self.assertEqual(self.cache.read_bytes(), previous)
        self.assertFalse(self.cache.with_suffix(".cache.tmp").exists())

    def test_failed_replace_keeps_current_index(self):
        self.rebuild()
        previous = self.cache.read_bytes()
        temporary = self.cache.with_suffix(".cache.tmp")
        with patch.object(fsearch.os, "replace", side_effect=PermissionError("Test: file locked")):
            with self.assertRaises(PermissionError):
                self.rebuild()
        self.assertEqual(self.cache.read_bytes(), previous)
        self.assertFalse(temporary.exists())

    def test_failed_validation_keeps_current_index(self):
        self.rebuild()
        previous = self.cache.read_bytes()
        temporary = self.cache.with_suffix(".cache.tmp")
        with patch.object(fsearch, "read_cache_stream", side_effect=EOFError("Incomplete gzip data")):
            with self.assertRaises(EOFError):
                self.rebuild()
        self.assertEqual(self.cache.read_bytes(), previous)
        self.assertFalse(temporary.exists())

    def test_stale_temporary_index_is_replaced_automatically(self):
        self.rebuild()
        temporary = self.cache.with_suffix(".cache.tmp")
        temporary.write_bytes(b"abandoned index")
        new_file = self.external / "Neu.txt"
        new_file.touch()
        cache = self.rebuild()
        self.assertIn(fsearch.IndexEntry(str(new_file), False), cache.entries)
        self.assertFalse(temporary.exists())

    def test_locked_temporary_index_shows_an_error_and_keeps_current_index(self):
        self.rebuild()
        previous = self.cache.read_bytes()
        temporary = self.cache.with_suffix(".cache.tmp")
        temporary.write_bytes(b"locked index")
        app = fsearch.SearchApp.__new__(fsearch.SearchApp)
        app.config_path, app.cache_path = self.ini, self.cache
        app.update_running = True
        app.update_messages = Queue()
        app.root, app.menu, app.perform_search = Mock(), Mock(), Mock()
        with ExitStack() as patches:
            patches.enter_context(patch.object(Path, "unlink", side_effect=PermissionError("Test: locked file")))
            scan = patches.enter_context(patch.object(fsearch, "scan_paths"))
            show_error = patches.enter_context(patch.object(fsearch.messagebox, "showerror"))
            app.update_worker()
            app.poll_update()
        scan.assert_not_called()
        show_error.assert_called_once()
        self.assertIn("temporäre Indexdatei konnte nicht gelöscht werden", show_error.call_args.args[1])
        self.assertFalse(app.update_running)
        self.assertEqual(temporary.read_bytes(), b"locked index")
        self.assertEqual(self.cache.read_bytes(), previous)

    def test_saving_includes_preserves_other_settings(self):
        fsearch.save_includes(self.ini, ["./Dateien %"])
        self.assertTrue(self.ini.read_text(encoding="utf-8").startswith(fsearch.INI_HEADER))
        config = fsearch.read_config(self.ini)
        self.assertEqual(fsearch.path_options(config, "include"), [("include1", "./Dateien %")])
        self.assertEqual(fsearch.path_options(config, "exclude"), [("exclude8", "./Dateien %/privat")])
        self.assertEqual(fsearch.result_limit(config), 2)
        self.assertEqual(config.getint("config", "max_results"), 2)
        self.assertFalse(config.has_section("search"))

    def test_new_ini_has_only_the_example_header_and_selected_folders(self):
        self.ini.unlink()
        fsearch.save_includes(self.ini, ["./Dateien %"])
        self.assertTrue(self.ini.read_text(encoding="utf-8").startswith(fsearch.INI_HEADER))
        config = fsearch.read_config(self.ini)
        self.assertEqual(config.sections(), ["index"])
        self.assertEqual(dict(config["index"]), {"include1": "./Dateien %"})
        self.assertEqual(fsearch.result_limit(config), 500)
        self.assertEqual(fsearch.cache_age_limit(config), 5)

    def test_ini_supports_windows_environment_variables_and_inline_comments(self):
        self.ini.write_text(
            "[index]\ninclude1 = %FSEARCH_TEST_ROOT% ; source\n"
            "[config]\nmax_results = 42  ; maximum\nmax_age_days = 7 ; reminder\n",
            encoding="utf-8",
        )
        config = fsearch.read_config(self.ini)
        self.assertEqual(fsearch.result_limit(config), 42)
        self.assertEqual(fsearch.cache_age_limit(config), 7)
        with patch.dict(os.environ, {"FSEARCH_TEST_ROOT": str(self.external)}):
            cache = fsearch.rebuild_cache(self.cache, config)
        self.assertIn(fsearch.IndexEntry(str(self.external / "Angebot.txt"), False), cache.entries)

    def test_context_menu_matches_the_entry_type(self):
        app = fsearch.SearchApp.__new__(fsearch.SearchApp)
        app.context_menu = Mock()
        app.primary_action_font = Mock()
        directory = fsearch.IndexEntry(str(self.data), True)
        file = fsearch.IndexEntry(str(self.external / "Angebot.txt"), False)

        for entry, labels in [
            (directory, ["Ordner öffnen", "Pfad kopieren"]),
            (file, ["Datei öffnen", "Im Explorer markieren", "Dateiname kopieren", "Pfad kopieren"]),
        ]:
            with self.subTest(entry=entry):
                app.context_menu.reset_mock()
                app.build_context_menu(entry)
                commands = app.context_menu.add_command.call_args_list
                self.assertEqual([call.kwargs["label"] for call in commands], labels)
                self.assertIs(commands[0].kwargs["font"], app.primary_action_font)

    def test_search_counts_all_matches_and_respects_display_limit(self):
        cache = self.rebuild()
        with patch.object(fsearch.os, "stat", side_effect=AssertionError("Search accessed the filesystem")):
            results, total = search(cache, "vertrag", 1)
            self.assertEqual(total, 2)
            self.assertEqual(len(results), 1)
            self.assertEqual(search(cache, '  "" - ', 1), ([], 0))

    def test_search_matches_names_without_matching_parent_directories(self):
        folder = self.data / "Abrechnung"
        folder.mkdir()
        (folder / "Beleg.pdf").touch()
        (folder / "Abrechnung Dezember.pdf").touch()
        excluded = folder / "Bedarfsverkehr"
        excluded.mkdir()
        (excluded / "Abrechnung Januar.pdf").touch()
        cache = self.rebuild()
        expected = {
            fsearch.IndexEntry(str(folder), True),
            fsearch.IndexEntry(str(folder / "Abrechnung Dezember.pdf"), False),
        }
        entries, total = search(cache, "abrechnung -bedarfsverkehr", 10)
        self.assertEqual(set(entries), expected)
        self.assertEqual(total, 2)
        self.assertEqual(
            search(cache, "beleg -abrechnung", 10),
            ([], 0),
        )

    def test_search_combines_name_path_and_exclusions(self):
        matching = self.data / "Abrechnung Krankenfahrt" / "Oktober"
        rejected = self.data / "Abrechnung Bedarfsverkehr" / "Oktober"
        for folder in (matching, rejected, self.data / "Oktober"):
            folder.mkdir(parents=True)
            (folder / "Beleg.pdf").touch()
        cache = self.rebuild()
        expected = [fsearch.IndexEntry(str(matching), True)]
        for query in ("Oktober +Abrechnung -Bedarfsverkehr", 'Oktober +"Abrechnung Krankenfahrt"'):
            with self.subTest(query=query):
                self.assertEqual(search(cache, query, 10), (expected, 1))
        self.assertEqual(search(cache, "Oktober +Abrechnung +fehlend", 10), ([], 0))
        self.assertEqual(search(cache, "+Krankenfahrt", 10)[1], 3)
        self.assertEqual(search(cache, "+", 10), ([], 0))

    def test_result_text_highlights_matches_only_in_the_name(self):
        app = fsearch.SearchApp.__new__(fsearch.SearchApp)
        app.results = Mock()
        directory = fsearch.IndexEntry(str(self.data / "Abrechnung"), True)
        file = fsearch.IndexEntry(str(Path(directory.path) / "Abrechnung.pdf"), False)
        app.render_results([file, directory], ("abrechnung",))
        args = app.results.insert.call_args.args[1:]
        segments = list(zip(args[::2], args[1::2]))
        self.assertEqual("".join(value for value, _ in segments), f"{file.path}\n{directory.path}{os.sep}")
        self.assertEqual(
            [(value, tags) for value, tags in segments if "match" in tags],
            [("Abrechnung", ("match",)), ("Abrechnung", ("directory", "match"))],
        )
        self.assertEqual(fsearch.match_ranges("Straße", ("ss", "sse")), [(4, 6)])

    def test_result_text_highlights_plus_terms_in_parent_directories(self):
        app = fsearch.SearchApp.__new__(fsearch.SearchApp)
        app.results = Mock()
        entry = fsearch.IndexEntry(str(self.data / "Abrechnung Oktober" / "Oktober.pdf"), False)
        app.render_results([entry], ("oktober",), ("abrechnung",))
        args = app.results.insert.call_args.args[1:]
        segments = list(zip(args[::2], args[1::2]))
        self.assertEqual("".join(value for value, _ in segments), entry.path)
        self.assertEqual([value for value, tags in segments if "match" in tags], ["Abrechnung", "Oktober"])

    def test_cache_age_is_based_on_local_calendar_dates(self):
        config = fsearch.read_config(self.ini)
        self.assertEqual(fsearch.cache_age_limit(config), 5)
        config["index"]["max_age_days"] = "2"
        self.assertEqual(fsearch.cache_age_limit(config), 2)
        for hour in (0, 23):
            modified = datetime(2026, 12, 1, hour, 59).timestamp()
            self.assertFalse(fsearch.cache_needs_refresh(modified, date(2026, 12, 6), 5))
            self.assertTrue(fsearch.cache_needs_refresh(modified, date(2026, 12, 7), 5))
            self.assertTrue(fsearch.cache_needs_refresh(modified, date(2026, 12, 4), 2))

    def test_first_start_opens_the_search_folder_dialog(self):
        self.ini.unlink()
        app = fsearch.SearchApp.__new__(fsearch.SearchApp)
        app.root, app.entry, app.status = Mock(), Mock(), Mock()
        app.config_path, app.cache_path = self.ini, self.cache
        app.show_paths, app.show_refresh_reminder = Mock(), Mock()
        with patch.object(fsearch.messagebox, "showinfo") as info:
            app.initial_load()
        info.assert_called_once()
        app.show_paths.assert_called_once_with(first_run=True)
        app.show_refresh_reminder.assert_not_called()

    def test_startup_offers_to_refresh_an_old_cache(self):
        self.rebuild()
        old = datetime(2000, 1, 1).timestamp()
        os.utime(self.cache, (old, old))
        app = fsearch.SearchApp.__new__(fsearch.SearchApp)
        app.root, app.entry, app.status = Mock(), Mock(), Mock()
        app.config_path, app.cache_path = self.ini, self.cache
        app.cache = None
        app.install_cache = lambda cache: setattr(app, "cache", cache)
        app.show_paths, app.show_refresh_reminder = Mock(), Mock()
        app.initial_load()
        app.show_paths.assert_not_called()
        app.show_refresh_reminder.assert_called_once_with()

    def test_startup_builds_missing_index_when_paths_are_configured(self):
        app = fsearch.SearchApp.__new__(fsearch.SearchApp)
        app.root, app.entry, app.status = Mock(), Mock(), Mock()
        app.config_path, app.cache_path = self.ini, self.cache
        app.show_paths, app.start_update = Mock(), Mock()
        with patch.object(fsearch.messagebox, "showinfo") as info:
            app.initial_load()
        info.assert_called_once()
        app.show_paths.assert_not_called()
        app.start_update.assert_called_once_with()

    def test_index_progress_reports_files_after_the_interval_and_at_the_end(self):
        config = fsearch.read_config(self.ini)
        report = Mock()
        with patch.object(fsearch, "monotonic", side_effect=[0, 1, 2.5, 2.6]):
            cache = fsearch.rebuild_cache(self.cache, config, report_progress=report)
        self.assertEqual(cache.file_count, 3)
        self.assertEqual([call.args for call in report.call_args_list], [(2,), (3,)])

    def test_index_progress_locks_menus_until_the_scan_finishes(self):
        app = fsearch.SearchApp.__new__(fsearch.SearchApp)
        app.root, app.menu, app.status, app.update_notice = Mock(), Mock(), Mock(), Mock()
        app.update_running = False
        app.update_messages = Queue()
        app.install_cache = Mock()
        with patch.object(fsearch.threading, "Thread") as thread:
            app.start_update()
            app.start_update()
        thread.assert_called_once()
        self.assertTrue(app.update_running)
        self.assertEqual(app.status.set.call_args.args, ("Index wird erstellt … 0 Dateien erfasst",))

        app.update_messages.put(("progress", 1234))
        app.poll_update()
        self.assertTrue(app.update_running)
        self.assertEqual(app.status.set.call_args.args, ("Index wird erstellt … 1.234 Dateien erfasst",))

        cache = self.rebuild()
        app.update_messages.put(("done", (cache, 500)))
        app.poll_update()
        self.assertFalse(app.update_running)
        app.install_cache.assert_called_once_with(cache)
        self.assertEqual(
            [(call.args[0], call.kwargs["state"]) for call in app.menu.entryconfig.call_args_list],
            [("Menü", "disabled"), ("Hilfe", "disabled"), ("Menü", "normal"), ("Hilfe", "normal")],
        )

    def test_menu_shortcuts_are_inactive_during_indexing(self):
        app = fsearch.SearchApp.__new__(fsearch.SearchApp)
        app.root, app.entry, app.results = Mock(), Mock(), Mock()
        app.show_paths, app.show_help, app.show_about = Mock(), Mock(), Mock()
        app.bind_shortcuts()
        bindings = dict(call.args for call in app.root.bind.call_args_list)

        for key, action in (
            ("<Control-comma>", app.show_paths),
            ("<F1>", app.show_help),
            ("<Shift-F1>", app.show_about),
        ):
            with self.subTest(key=key):
                app.update_running = True
                self.assertEqual(bindings[key](None), "break")
                action.assert_not_called()
                app.update_running = False
                self.assertEqual(bindings[key](None), "break")
                action.assert_called_once_with()

    def test_search_treats_backslashes_literally_and_accepts_unfinished_quotes(self):
        positive, path_terms, negative = fsearch.parse_query(
            r'"C:\Dateien\Ablage" +"Private Ablage" -archiv "Ältere Briefe'
        )
        self.assertEqual(positive, (r"c:\dateien\ablage", "ältere briefe"))
        self.assertEqual(path_terms, ("private ablage",))
        self.assertEqual(negative, ("archiv",))
        self.assertEqual(fsearch.parse_query('" +x" "+y" c++'), ((" +x", "+y", "c++"), (), ()))

    def test_exclusion_from_selected_text(self):
        self.assertEqual(fsearch.exclusion_token(" alte vorlagen "), '-"alte vorlagen"')
        for value in ("erste\nzweite Zeile", 'mit "Anführungszeichen"'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                fsearch.exclusion_token(value)


if __name__ == "__main__":
    unittest.main()
