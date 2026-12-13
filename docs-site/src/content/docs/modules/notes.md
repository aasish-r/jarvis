---
title: Notes
description: Keep reference material and ideas in named lists, with tags and comments.
sidebar:
  order: 5
covers:
  - frontend/src/pages/Notes.tsx
  - frontend/src/components/NotesView.tsx
  - frontend/src/components/NotesListSwitcher.tsx
  - frontend/src/components/NoteDetailModal.tsx
  - frontend/src/components/NoteEditor.tsx
  - frontend/src/components/CommentThread.tsx
  - frontend/src/viewComponents/NoteListView.tsx
  - backend/app/domains/notes/**
  - backend/app/domains/comments/**
  - backend/app/ai/capabilities/notes.py
  - backend/app/ai/capabilities/notes_comments.py
---

Notes holds reference material and ideas you might act on, such as recipes, books to read or places to visit. Each note is one item, and it lives in one named list. You can tag notes, star favorites, link a list to a task and comment on a note as you try things.

## Where to find it

Planner, then **Notes**, at `/notes`. On desktop the conversation opens on the left with the page beside it. The chevron in its header folds it into a slim strip, and Ctrl+. toggles it. On mobile, open the conversation from the menu in the top bar.

## What you can do

- **Pick a list** with the list name in the page title, which is a button. It opens the picker, showing each list's note count and linked tasks. Create one with **+ New list** at the bottom. Give it a name and an optional description. Use the "⋯" button in the header to edit a list.
- **Add a note** with **+ New note**. Fields are Title, Body, Link (optional), List and Tags.
- **Filter** by favorites only (the star) and by tags.
- **Star a note** with its favorite control.
- **Open a note** to read it, edit it, delete it or add comments. **Delete note** removes it at once and shows an **Undo** toast that brings it back, with its comments.
- **Unsaved edits.** Press Escape, or click outside, and the draft stays open with a message to save or choose Cancel. Nothing is thrown away.
- **Tags.** A tag can be up to 50 characters. A longer one is stopped, with a message that says the limit.
- **Link a list to a task.** The selected list's linked task shows next to the subtitle. Under "Linked to", search for a task and pick it. You can unlink it later.
- **Comment on a note.** Use comments for a thought, something to try or progress. Notes can carry photo comments.

## Ask Jarvis

- "Save this recipe to my cooking list."
- "What's in my reading list?"
- "Tag the lentil soup as tried."
- "Link my Japan trip list to the Japan planning task."
- "I tried the sourdough today, it was too dense."

The last example adds a comment to the note. Saving, tagging and commenting apply straight away with an **Undo** button. Deleting a note or a whole list through Jarvis shows a **Confirm** card first, and it cannot be undone. A note you delete on its own screen can be brought back with **Undo**; a deleted list cannot. Removing a task link can't be undone either. See [How Jarvis asks before acting](/start/trust-and-privacy/).

See [everything the assistant can do](/assistant/capabilities/).

## Words you'll see

- **Note**: one item or piece of reference material, in exactly one list.
- **List**: a named container for notes, with a description and optional task links.
- **Tag**: a free-form label. By convention people use them for state, like "tried" or "dropped".
- **Comment**: an annotation on a note (or a task). It isn't a note itself.
