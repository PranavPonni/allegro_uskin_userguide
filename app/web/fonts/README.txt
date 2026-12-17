Typefaces of the GUI
====================

What the GUI uses, out of the box
---------------------------------
Two open typefaces ship with the GUI in the folder  bundled/  (SIL Open Font
License 1.1, the licence texts are next to the files):

  Overused Grotesk    all text
  Geist Mono          numbers, paths and read-outs

Nothing is loaded from the internet.  bundled/README.txt says where the two
files come from.


Neue Haas Grotesk (optional)
----------------------------
Overused Grotesk is an open relative of Neue Haas Grotesk.  Neue Haas Grotesk
itself is a commercial typeface (Linotype / Monotype): there is no free, legal
download, so its font files are NOT part of this folder and the GUI never
downloads them.

If the lab has a licence, the GUI uses the typeface for the text by itself as
soon as ONE of these is true:

  1. It is installed on this PC.
     Copy the licensed font files into  ~/.local/share/fonts/  , run
         fc-cache -f
     and restart the browser.  Any installed family whose name contains
     "Neue Haas" is found (check with:  fc-list | grep -i haas ).

  2. Its font files are copied into THIS folder (app/web/fonts/).
     .otf  .ttf  .woff  .woff2  are accepted.  Reload the GUI page - no
     restart is needed.  Weight and italic are read from each file; files with
     "Display" / "Disp" / "DS" in their name are used for the large titles and
     numbers, all others for the normal text.  The Roman (55) and Bold (75)
     cuts are enough; Medium (65) is used too when it is there.

The Settings page of the GUI (System -> Settings, card "Typeface") says which
typeface is in use right now.

File names may contain letters, digits, spaces and  _ . ( ) + -  only.
Font files placed in this folder are not added to git (see .gitignore).
