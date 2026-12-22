"""The versions of the API.

The major version is the path segment after the root of the API. Only that segment says the
version: a change that breaks clients adds a router of the next version beside the current one,
which keeps serving until its clients have moved.
"""

API_ROOT = "/api"
V1_PREFIX = f"{API_ROOT}/v1"
