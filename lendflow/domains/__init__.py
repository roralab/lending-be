"""Domain modules of the modular monolith: customer, banker, loan, lab.

Each domain owns its routers, schemas and services, and leans on ``lendflow.core`` for the shared
platform concerns (auth, errors, events, storage, money, dates). Domains communicate through
events via the outbox, never by importing one another's internals.
"""
