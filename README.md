# Dutch – Nederlands in gang practice app

A personal, offline practice app (PWA) for the book *Nederlands in gang* (4th edition):
sentence review with spaced repetition, dialogues with repeat-after-me and role-play,
questions & answers with the book's audio, and short grammar practice.

- `gh-pages` branch: the built app (all book content is encrypted; it needs the password).
- `app/`: the app's code. `tools/`: build scripts (extract text, cut audio, build, test).
- `private/src.bin`: encrypted sources (book text, translations, grammar). Restore with
  `python3 tools/private.py unpack private/src.bin DEST PASSWORD SALT` (salt in `private/meta.json`).

The book's text and audio are © Boom / Coutinho and are not published in readable form here.
