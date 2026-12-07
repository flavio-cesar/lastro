"""The graph page of a notebook: `lastro graph`.

    layout.py     where every node sits (a pure function the loader calls)
    export.py     checks the graph-data and writes the folder that opens from disk
    demo_data.py  invented data: the demo notebook and a 10 000-node giant
    bundle.py     joins the page's ES modules into one script for file://
    assets/       the page itself: main.js (mountGraph) and its modules, graph.css, index.html
"""
