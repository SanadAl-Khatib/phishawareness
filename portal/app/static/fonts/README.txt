The portal page's fonts (Phase 8, item 3), served by the portal itself - no font is fetched from another site.

From the npm registry's Fontsource packages, version 5.3.0:
  @fontsource/ibm-plex-sans   5.3.0   weights 400, 500, 600   text
  @fontsource/ibm-plex-mono   5.3.0   weights 400, 500        codes and numbers
  @fontsource/space-grotesk   5.3.0   weights 500, 600        headings
Each weight in two files, the packages' "latin" and "latin-ext" subsets; the file names are the packages' own.
css/portal.css declares one @font-face per file, with its subset's unicode-range.

Licence: the SIL Open Font License, Version 1.1 - each family's text is beside the fonts, LICENSE-<family>.txt.
