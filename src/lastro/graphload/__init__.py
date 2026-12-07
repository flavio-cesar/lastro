"""B6a: the notebook vaults, loaded from a checked round, weighed and queried.

    inputs.py    read inventory, boot chains, verified claims, cards, pairs and resolutions;
                 skip and explain what breaks the contract
    plan.py      route each claim to its vault and plan the nodes and links of one vault (pure)
    weights.py   the weight of a claim and the sentence that explains it (pure)
    vault.py     open a vault: require_vault, the vault lock, one transaction, check_link
                 before every link, flush with retries; or open it read-only
    load.py      `lastro load-graph`: one transaction per vault, the routing queue, the report
    queries.py   `lastro query --vault`: the 13 named queries in queries/v2/
    export.py    `lastro export-graph`: the graph-data contract for the graph page
    synthetic.py a made-up notebook of any size, to measure a load
"""
