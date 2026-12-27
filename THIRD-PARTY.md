# Software and fonts from others

These files come with the program. All of them stand in `page/`.

| What | Files | Licence |
|---|---|---|
| [Archivo](https://github.com/Omnibus-Type/Archivo), the font of the page | `page/fonts/archivo-latin-wdth-normal.woff2` | SIL Open Font License 1.1, text in `page/fonts/LICENSE-archivo` |
| [Geist Mono](https://github.com/vercel/geist-font), the font for code, by Vercel | `page/fonts/geist-mono-latin-wght-normal.woff2` | SIL Open Font License 1.1, text in `page/fonts/LICENSE-geist` |
| [Tree-sitter](https://github.com/tree-sitter/tree-sitter), which reads code | `page/code/vendor/` | MIT, text in `page/code/vendor/LICENSES` |
| Tree-sitter parsers for single languages | `page/code/vendor/` | MIT, text in `page/code/vendor/LICENSES` |

The program itself uses only the standard library of Python.
The tools for tests and pictures in `tools/` load [Playwright](https://github.com/microsoft/playwright) (Apache License 2.0). It is not part of the program.
