# kit/fonts

The kit's own typefaces, all under the SIL Open Font License 1.1 (texts in `LICENCES/`):

- IBM Plex Sans and IBM Plex Mono: IBM's own unmodified `complete` woff2 files, from the npm packages `@ibm/plex-sans`
  and `@ibm/plex-mono` 1.1.0. "Plex" is a Reserved Font Name, so do not subset or convert these and keep the name.
- Newsreader: the variable Latin subset served by Google Fonts (version 1.003). The 500 and 600 files are the same file.

`*.woff2` and `fonts.css` are used in the compositions (`@font-face` is inlined per file, as HyperFrames lint
requires). `ttf/` holds the SemiBold cut that libass uses to burn the captions (`finish.py`). Sources and hashes are in
`../../fonts/manifest.json`; `python3 fonts.py check` verifies them.
