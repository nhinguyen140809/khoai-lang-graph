"""Test files that another test file imports, as `importer -> imported`, and test doubles with
another name than `Fake*` or `InMemory*`."""

TEST_IMPORTS: set[str] = {
    "test_new_fields -> test_workflow",
    "test_run_machinery -> test_api_executor",
    "test_user_input_takes_effect -> test_api_executor",
}

TEST_DOUBLES: set[str] = set()
