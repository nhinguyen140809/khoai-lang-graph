<!-- The description of the tool that lists the current items of one kind, a page at a time. -->

List the current items of one kind, such as `stakeholder_observation`, in the order of their keys, at most {{ read_tools_max_keys }} on one page. With `concise`, each item is one line with its key, its kind and its title; with `detailed`, each item is one JSON object with its key, its content and its links. When more items follow, the last line says so: call again with the key of the last item in `after_key` to read the next page.
