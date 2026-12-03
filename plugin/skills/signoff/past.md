# Past decisions

When the user wants to look back at earlier rounds, or asks what was decided before, run this in the
background and tell the user the page is open:

```
signoff --history "<project root>" --folder "<decisions folder>"
```

If `signoff` is not found, run the `python3` command from SKILL.md with these arguments instead.

It lists the folder's rounds, read only, with outcomes and warnings.
Add `--since YYYY-MM-DD` for a long history. It writes nothing and has no Done: it ends on Ctrl+C or
the idle timeout, with nothing on stdout. To answer the question yourself, read the answers
and outcome files directly instead. A round withdrawn with an outcome file shows its `Withdrawn: ` line there.
