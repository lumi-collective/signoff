# A round of choices you already made

Read this when you went ahead on a choice you would have asked about, because it is cheap to undo and waiting
would stall the work.

- Use it only for a choice you already made that is cheap to undo. A gate and every other open decision still go
  where SKILL.md says, before you act.
- Put the choices of one step on one round, in a topic folder of its own, before you build much on them, so that
  no folder run takes it in. Run that round alone in the background. If you are writing a round for other
  decisions now anyway, put them on it as a group of their own, such as "Already done", instead.
- On a round of their own, `notice` says that these are done already and that changing an answer undoes one,
  such as "Already done. Change an answer and I will undo it."
- For each item, `recommended` is what you did, and the other options are what you would do instead.
  `description` says what you did, what now depends on it and how to undo it, so that a session that never read
  this file can act on the answer. `cost` says what undoing it takes. Leave out `blocking`.
- Then go on with the work.
- Exit code 0: an item left as recommended stands. A choice that differs is a veto: undo what you did, do the
  chosen option, and tell the user. Then go on as SKILL.md says.
- Exit code 2 (the page sat idle): what you did stands, unless stdout lists the round with a choice that differs;
  then ask the user about that item. Tell the user in one line, and reopen the round only if they ask.
