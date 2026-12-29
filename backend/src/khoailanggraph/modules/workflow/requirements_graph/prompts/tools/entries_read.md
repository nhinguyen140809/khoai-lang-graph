<!-- The description of the tool that reads items by key. -->

Read items of the project by key, such as `RR-003` or `PER-001`. Each item comes back as one JSON object with its key, its content and its links, which name the keys of the items it points to. A key that names no item you may read is listed at the end. Ask for at most {{ read_tools_max_keys }} keys in one call; read more in further calls of the same turn.
