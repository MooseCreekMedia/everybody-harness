# Security policy

## Scope, stated plainly

everybody-harness executes commands a model issues (`bash`, `read_file`,
`write_file`) inside a task container. That is the design, not a bug:
**run it only inside a container or environment you control and are
willing to discard.** Do not point it at a host you care about.

## Reporting a vulnerability

Email **moosecreekmedia@gmail.com** with "everybody-harness security"
in the subject. Include what you ran, what happened, and the smallest
reproduction you can manage. This is a one-person project with no
support commitment; reports are read and genuine problems are fixed
in the open, but no response time is promised.

## Supported versions

Only the latest release is maintained. Fixes land on `main` and ship
in the next tagged release.
