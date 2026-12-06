# fsearch

**Find files and folders on Windows as you type.**

![Open source](https://img.shields.io/badge/Open%20Source-2E7D32?style=flat-square)
![License: GNU GPL v3](https://img.shields.io/badge/License-GNU%20GPL%20v3-7950A2?style=flat-square)
![Python 3](https://img.shields.io/badge/Python-3-3776AB?style=flat-square&logo=python&logoColor=white)
![Platform: Windows](https://img.shields.io/badge/Platform-Windows-0078D4?style=flat-square)

[![Download fsearch](https://img.shields.io/badge/Download-fsearch-0078D4?style=for-the-badge)](https://github.com/butschek/fsearch/releases)

[Quick start](#quick-start) · [Search examples](#search-examples) · [Windows Start menu](#add-fsearch-to-the-windows-start-menu) · [Developer guide](.dev/DEVELOPMENT.md)

fsearch is a portable desktop tool for finding files and folders on local drives and network shares. Choose the folders you want to search, build an index, and start typing. Reading the index from memory lets fsearch show results without rescanning your drives on every keystroke.

![fsearch on Windows with highlighted demo search results, the About dialog, and the search folder settings](screenshot.png)

<!-- [RELEASE ZIP FILENAME] Once the first release ZIP is uploaded, point the download badge at https://github.com/butschek/fsearch/releases/latest/download/fsearch.zip (proposed asset name: fsearch.zip). -->

## Highlights

- **Search as you type.** Find files and folders by name, or narrow your results using the full path.
- **See what matched.** Search terms are highlighted in yellow, and folders stand out in blue.
- **Open results directly.** Double-click to open a file or folder. Right-click to copy its path or locate a file in Explorer.
- **Keep it portable.** The app fits in a single `.pyw` file. Its configuration and index are created beside it.

## Quick start

**Requirements:** Windows and Python 3 with Tkinter. No extra Python packages are needed. The app interface and built-in guide are in German.

1. Download the ZIP from [GitHub Releases](https://github.com/butschek/fsearch/releases) and extract it to a folder where you can save files.
2. Double-click `fsearch.pyw`.
3. On first launch, choose the folders or drives you want to search, then save them to create the index.
4. Type in the search box. Press **F1** for the built-in guide.

Press **F5** to rebuild the index after adding, moving, renaming or deleting files, or after changing your search folders.

## Search examples

| Search | What it finds |
|---|---|
| `invoice` | Finds files and folders with `invoice` in their name. |
| `+invoice` | Finds items with `invoice` anywhere in the full path, including in a parent folder. |
| `+invoice -draft` | Requires `invoice` somewhere in the path and excludes any path containing `draft`. |
| `+invoice rockstr -2025` | Requires `rockstr` in the item name and `invoice` somewhere in the path. Excludes paths containing `2025`. |
| `+invoice "openai api"` | Requires the phrase `openai api` in the item name and `invoice` somewhere in the path. |
| `+invoice "OpenAI API"` | Gives the same results as the previous example. Capitalization does not affect the search. |
| `+invoice +"openai api"` | Requires `invoice` and the phrase `openai api` somewhere in the full path. They can appear in different folders or in the item name. |
| `+invoice +"openai api" -draft` | Requires `invoice` and the phrase `openai api` somewhere in the path, and excludes any path containing `draft`. |
| `invoice october` | Files and folders with both words in their name, in any order. |
| `october +"Invoices 2026" -draft` | Files and folders with `october` in their name and `Invoices 2026` anywhere in the path. Paths containing `draft` are excluded. |

Search is case-insensitive. Plain terms match the name. Use `+` to require a term anywhere in the path, `-` to exclude it, and quotes to keep a phrase together. fsearch searches names and paths, so the contents of documents are outside its scope.

## Add fsearch to the Windows Start menu

Press **Win+R**, enter `shell:programs`, then create a shortcut to `fsearch.pyw` in the folder that opens. Name it **fsearch**. Search for it in Start, right-click the result and select **Pin to Start**.

## License

[GNU General Public License v3](https://www.gnu.org/licenses/gpl-3.0.html). The full license is included in the script and in the built-in guide.

© 2026 Michael Butschek
