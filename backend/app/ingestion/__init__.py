"""Pure domain module: parse, validate and normalise transaction files.

Responsibility: turn raw uploaded rows into validated transaction records (M2).
Allowed imports: standard library, polars. Must NOT import FastAPI, SQLAlchemy or other app layers.
"""
