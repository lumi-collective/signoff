# Withdraw a round

To withdraw a waiting round, first write its outcome file, `<round>.outcome.json` beside the round, with a `line`
that starts with `Withdrawn: `, such as `{"log": "chat", "line": "Withdrawn: answered in chat", "date": "YYYY-MM-DD"}`.
Then stop the background task that runs it, because an outcome file does not end a run. A run you stopped is no
failure and needs nothing more. If no task runs it any more, the outcome file is enough. Tell the user in one
line. If that run had other open rounds, run each of them again alone, never as a folder run.
