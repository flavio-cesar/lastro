"""Reading packs: the single file a reader model receives.

    render.py   the text of a pack (header, file markers, numbered lines)
    split.py    a file larger than its piece, cut at Markdown headings
    plan.py     which file goes in which pack, for which platform, within each model's budget
    retry.py    retry packs with only what the verifier found missing

`python -m lastro audit --help` runs the planner.
"""
