The console's fonts (Phase 8, S4)

From the npm registry's Fontsource packages (checksums proven when they were fetched, 28 Nov 2026):
- @fontsource/ibm-plex-sans 5.3.0 - weights 400, 500, 600: the text
- @fontsource/ibm-plex-mono 5.3.0 - weights 400, 500: numbers and codes
- @fontsource/space-grotesk 5.3.0 - weights 500, 600: the headings

Each weight in two subsets, latin and latin-ext, under the package's own file names. Each @font-face in
src/styles.css carries the package's own unicode-range (its unicode.json), so a browser fetches a latin-ext file
only for a page that has such a letter. Served from this folder (/fonts/) - never from another site.

Licence: the SIL Open Font License, Version 1.1 - LICENSE-<family>.txt beside the files.
