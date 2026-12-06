# fsearch developer guide

## Architecture

fsearch is a portable Windows file finder. The application is a single [Python script](../fsearch.pyw) using the standard library and Tkinter. It builds its own index and searches it in memory. Keeping the index separate from the live filesystem makes typing responsive even when the indexed folders are on a network drive. The index contains paths and entry types. File contents are never scanned.

| Code | Responsibility |
|---|---|
| Constants at the top of the script | Defaults, version, INI example, German guide, embedded GPL v3 and About text |
| Configuration helpers | Read and save the INI, resolve and validate search paths |
| `scan_paths`, `iter_index_lines`, `write_index`, `rebuild_cache` | Traverse directories, serialize and compress records, validate and publish the index |
| `load_cache`, `SearchQuery`, `search_cache`, `match_ranges` | Load search data, interpret queries and map matches to ranges in the original text |
| `SearchApp` | Startup, Tkinter widgets, result actions and worker integration |

Use English for identifiers, comments and docstrings. Keep user-facing text in German. The full guide and licence are embedded so the script can be distributed as one application file.

## Files and configuration

The script derives companion filenames from its own location and basename. Renaming or copying it to another folder gives it a separate configuration and index. For example, `archive.pyw` uses `archive.ini`, `archive.cache` and, during a rebuild, `archive.cache.tmp`. The process working directory is irrelevant.

| INI key | Behavior |
|---|---|
| `[index]` → `include1`, `include2`, … | Search roots, read in numeric order. Gaps are allowed. |
| `[index]` → `exclude1`, `exclude2`, … | Exclude the exact normalized directory and its descendants. Excluding `Private` leaves `Private-old` searchable. An explicit include inside an excluded tree is skipped as well. |
| `[config]` → `max_age_days` | Positive integer, default `5`. The startup reminder appears when the index is older than this many local calendar days. |
| `[config]` → `max_results` | Positive integer, default `500`. Caps rendering. The total still counts every match. |

Include and exclude values accept absolute Windows paths, paths relative to the script directory, and Windows-style `%VARIABLE%` substitutions. `./` means the script directory. Drive-relative paths such as `C:Archive` are rejected because their base depends on process state. INI interpolation is disabled. A whitespace-prefixed semicolon introduces an inline comment unless the value is a quoted path.

The search-path dialog edits includes only. Saving creates a commented example and the active `[index]` values, preserving existing exclusions and settings. Optional defaults stay implicit for fresh configurations. Older profiles may store `max_results` in `[search]` or `max_age_days` in `[index]`. Reads accept those as fallbacks. Saving moves them to `[config]`, whose explicit values take precedence.

## Index format and rebuild

The `.cache` file uses gzip level 9 without a stored filename or timestamp in the gzip header. Its payload is UTF-8 text with one path per line. A trailing `\` or `/` marks a directory, including empty directories. Records from absolute search roots stay absolute. Records from relative roots stay relative to the script directory so a project and its index can be moved together. The loader reads the type marker before normalization, resolves relative records and deduplicates entries by normalized path and type.

The rebuild validates every configured include and exclude before opening a temporary file. An invalid configured path or an unreadable search root stops the build. While walking a readable root, individual entries that vanish or return a permission error are skipped. The traversal uses an explicit stack and can list directory symlinks and Windows reparse points without descending through them. The destination index and its temporary file are excluded from the scan.

Any leftover `.cache.tmp` is removed before writing. Failure to remove it is reported to the user and leaves the current index available. A new temporary file is created exclusively. The worker writes and re-reads the gzip data before replacing `.cache` with `os.replace`. A failed scan, validation or replacement keeps the previous index and attempts to remove the temporary file.

The index contains readable path names after decompression. Keep each index accessible only to users who may see its filenames. A shared index reflects the permissions of whoever rebuilt it. Deploy user-local copies when users have different access to network folders.

## Search and desktop behavior

- Terms without a prefix match the final file or directory name. `+` requires a match anywhere in the full path. `-` excludes matches anywhere in the full path. Required terms must all match. Double quotes group phrases, backslashes are literal and an unfinished quote is accepted while typing.
- Search uses Unicode case folding. It uses precomputed names and folds full paths only when the query needs them. A short debounce coalesces typing. Results retain index order. Highlights use name and path scopes and map folded Unicode text back to the original characters.
- The result view uses selectable text, with one stored entry per display line. Directory rows are styled separately. A double-click uses the same primary open action as the context menu. File actions include selecting the file in Explorer. Copy actions use the stored path or name.
- With no search roots, startup opens the setup dialog. Configured roots with a missing index trigger a rebuild after a notice. A valid older index offers to refresh or skip. The age comes from the cache file's filesystem timestamp in local calendar days.
- The rebuild runs on a worker thread. Only the Tkinter thread changes widgets. Progress and the final result travel through a queue. During a rebuild, the menus, their shortcuts and result-opening actions are disabled. The status shows the running file count about every 2.5 seconds while files are being recorded. Search can continue using an already loaded index, and the active query is reapplied when the new index is installed.

## Verification

Run the supported automated suite from the repository root. It uses temporary trees and simulated failures and does not require a graphical display, a drive mapping or administrator permissions.

```text
python -B -m unittest discover -s .dev/tests -v
```

| Area | Regression coverage |
|---|---|
| Configuration | Defaults, legacy migration, INI template, relative paths, environment variables, exact exclusions and validation before scanning |
| Rebuild and recovery | File and directory records, gzip header, relocated index, denied entries or roots, reparse-point traversal, failed validation or replacement, and stale or locked temporary files |
| Search | Name/path scopes, exclusions, quoting, match counts and limits, no filesystem access during filtering, and highlight placement |
| GUI logic | Context menu contents, first launch and stale-index prompts, progress and shortcut locking |

## Project history

The original [specification](https://github.com/butschek/fsearch/blob/96303f3929c8a904cf8073f389d08e61ff5494a0/.dev/SPEZIFIKATION.md) and [migration plan](https://github.com/butschek/fsearch/blob/96303f3929c8a904cf8073f389d08e61ff5494a0/.dev/UMBAUPLAN.md) are preserved in Git history. Use this guide for the current implementation.
