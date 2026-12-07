"""Pydantic response models for every API route (#39).

They describe the JSON the routes already return; they never reshape it. Routes set
`response_model_exclude_unset=True` so a key a handler leaves out stays out of the body.
`openapi.json` at the repo root is generated from these models (see tests/test_openapi_snapshot.py).
"""
