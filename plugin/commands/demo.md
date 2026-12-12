---
description: Try Signoff with a small synthetic round in a temporary folder
disable-model-invocation: true
---

Show the user what Signoff looks like with the synthetic round this plugin ships. Load the `signoff` skill first
and write no round yourself:

1. Make a new temporary folder with `mktemp -d`. Never write into the user's project.
2. Copy the contents of `${CLAUDE_PLUGIN_ROOT}/demo` into it, files and the `mockups` folder, not the `demo` folder
   itself (`cp -R "${CLAUDE_PLUGIN_ROOT}/demo/." <the folder>/`).
3. Run Signoff on that folder in the background, as the skill says.
4. Tell the user in two lines that this is a demo and nothing in it is real. Tell them that the folder can be
   removed with `rm -r <the folder>` when they are done. Give the exact command with the real path, and do not run
   it. If stderr says the inbox is open, say instead that the round waits in the Signoff inbox, under the folder's
   name, outside any project. After Done, read the answers and tell the user in two lines what they chose. Write
   nothing else: no decision log, no outcome file, nothing in the project, nothing in memory.
