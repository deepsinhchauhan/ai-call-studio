# Interface design

AI Call Studio uses a light framed layout, a muted teal communication palette and self-hosted IBM Plex Sans. Conversation identity and content lead; statistics provide quiet context.

Screens include sign-in with password visibility, overview, searchable history, live transcript, summary/details, settings and outgoing-call instructions. Phone navigation folds into a drawer and conversation list/detail use one pane at a time. Controls support keyboard focus, tab arrows, Escape and accessible modal focus handling.

The header shows Asterisk endpoint connection status instead of the previous auto-update label. Known connected/disconnected states have both text and color. An unconfigured or failed monitor remains explicitly unknown rather than displaying stale online status. The badge updates independently of the call pane and unsaved settings.

The isolated demo uses the same views with fictional in-memory records and a browser policy that blocks API connections. A demo label remains visible and exported demo text is labeled fictional.
