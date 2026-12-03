# Before the first run

In a repository other people share, when the decisions folder is inside it, check whether the folder would be
committed: `git check-ignore -q "<folder>"`. Exit 1 means it is not ignored: tell the user and suggest the line
`<decisions folder>/` for the project's `.gitignore`; do not add it yourself. Any other non-zero exit: skip this.

In an SSH session with no `BROWSER` set, Signoff opens no browser and prints the link on stderr. The port is
random unless the user set `SIGNOFF_PORT`, so tell the user which port to forward. Add `--no-open` on any other
machine with no browser.
