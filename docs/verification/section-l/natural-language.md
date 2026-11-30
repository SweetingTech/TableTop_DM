# Natural-language campaign operator verification

The [loopback provider test](../../../tests/unit/kernel/test_operator_planning.py) exercises
OpenAI-compatible role messages and validates the operator's distinct plan contract.

The [durable provider tests](../../../tests/integration/test_operator_planning.py) submit a
manager's instruction with no prepared steps. They freeze the tool plan before a world effect,
restart the service with planning disabled, and complete the saved plan. Player dialogue
creates no task and never enters the operator plan context. The private request and receipts
remain inaccessible to the player. Another test covers a material ambiguity, an authorized
version-bound answer, and rejection of an ungranted rewind tool.
