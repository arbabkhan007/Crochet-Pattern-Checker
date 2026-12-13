# Learning pairs

Each folder has three files:

- `wrong.txt` is the broken pattern.
- `corrected.txt` is the same pattern after the fix.
- `lesson.txt` says what changed, in one paragraph.

Write both files in the checker's dialect. Use `(sc, inc) x 6`, not `[sc 1, inc] 6 times`. The checker does not yet prove short-row topology, shell frills, or assembly sentences that are not written as `previous body, worked, skipped, limb held`.

Do not replace the old files in `learning_samples`. Those stay broken on purpose.

## Add a new pair

1. Make the next numbered folder, for example `learning_pairs/09_my_case/`.
2. Put the broken pattern in `wrong.txt` and the fix in `corrected.txt`.
3. Write one paragraph in `lesson.txt`.
4. From the repo root, run:

```bash
PYTHONPATH=src python3 scripts/check_learning_pairs.py
```

`wrong.txt` must not pass cleanly. `corrected.txt` must pass with no errors and no warnings. If the checker cannot see the mistake, do not add that pair yet.

## Commit

```bash
git add learning_pairs scripts/check_learning_pairs.py
git diff --cached --stat
git commit -m "Add wrong and corrected learning pairs."
git push -u origin HEAD
```

Do not use `git add .`.
