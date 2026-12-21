# Working in this repo

This repository is open source. It is a tool for other people to run on their own machines, not a record of how one organization runs its hosts.

## Only what others can use

- Before you add a file or a line, ask: can someone without our machines use this? If not, it does not go here.
- Never add a specific deployment: host or server names, scale-set names or labels of one organization, addresses, account or user names, per-host migrations, cutovers or operator steps.
- Make the tool take those values from config the user provides, with an example file that holds placeholders. A deployment's own values and procedures belong in that deployment's private repo.
- Some existing files still name one deployment's hosts. Do not add to them.
- The private-value scan in `tools/release-check` finds secret values only. It does not catch a deployment reference; you must.
