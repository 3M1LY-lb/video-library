# Build `Library` as a demand-driven object

Date: 2026-11-24
Status: Accepted

## Context

A plan derives many facts from one set of inputs: the rule of each file,
its new path, its row, its open case, and the `INFO.yaml` text of each
folder. Most of these facts depend on other facts of the same plan.

## Decision

`Library` stores its inputs and gives each derived fact as a property
that computes on read. No method runs the steps of a plan in a fixed
order.

## Options considered

### A demand-driven object (chosen)

- The order of the steps follows from the reads. [pro]
- A unit test sets the inputs or one cached value and reads one
  property. [pro]
- The class grows large: 109 properties at commit 04407e82. [con]

The sources record no other option.

## Rationale

The demand-driven shape lets a unit test set one value and read one
property, and each reader of an input takes the same shape: it stores
its lines and computes on read (inferred from the code and the README).

## Consequences

- A new fact of a plan is a new property, not a new step.
- The readers of the inputs follow the same shape.
- Evidence: a5ad4325; `library.py` at commit 04407e82.
