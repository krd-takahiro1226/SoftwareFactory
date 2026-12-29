Feature: Only verified work can be delivered
  Scenario Outline: Delivery decisions are observable in the task report
    Given a task with <condition>
    When the factory processes the task
    Then its status is <status> after <attempts> attempts
    And its evidence shows <evidence>

    Examples:
      | condition      | status    | attempts | evidence     |
      | correct        | COMPLETED | 1        | passed       |
      | repair         | COMPLETED | 2        | feedback     |
      | false-success  | FAILED    | 1        | rejected     |
      | skipped        | BLOCKED   | 1        | missing      |
      | exhausted      | FAILED    | 2        | rejected     |
      | timeout        | FAILED    | 1        | timeout      |
      | crash          | FAILED    | 1        | crashed      |
      | test-tamper    | BLOCKED   | 1        | protected    |
      | scope          | BLOCKED   | 1        | forbidden    |
      | restart        | COMPLETED | 2        | feedback     |
      | cancel         | CANCELLED | 1        | stopped      |
      | duplicate      | COMPLETED | 1        | unique       |

  Scenario Outline: Step 2 enforces review and evidence boundaries
    Given a workflow case <case>
    Then the workflow enforces <outcome>

    Examples:
      | case         | outcome       |
      | pending      | no-development |
      | edited       | superseded    |
      | rejected     | revision      |
      | agent        | forbidden     |
      | dependencies | ordered       |
      | weakened     | harness       |
      | implicit     | behavior      |
      | payment      | review        |
      | routine      | automatic     |
      | graph        | invalid       |
      | diff         | evidence      |

  Scenario Outline: Policy changes require an explicit decision
    Given a workflow case <case>
    Then the workflow enforces <outcome>

    Examples:
      | case        | outcome      |
      | permissions | harness      |
      | gates       | harness      |
      | api         | architecture |
      | replay      | forbidden    |
      | candidate   | superseded   |

  Scenario Outline: Recovery and unavailable agents preserve evidence
    Given a task with <condition>
    When the factory processes the task
    Then its status is <status> after <attempts> attempts
    And its evidence shows <evidence>

    Examples:
      | condition | status    | attempts | evidence |
      | twice     | COMPLETED | 3        | twice    |
      | network   | FAILED    | 1        | network  |
      | quota     | FAILED    | 1        | quota    |
      | denied    | BLOCKED   | 1        | denied   |
      | absent    | BLOCKED   | 1        | absent   |

  Scenario Outline: Release requires complete evidence for the approved revision
    Given a workflow case <case>
    Then the workflow enforces <outcome>

    Examples:
      | case       | outcome    |
      | partial    | blocked    |
      | missing    | blocked    |
      | revision   | rereview   |
      | phase      | blocked    |
      | false-red  | blocked    |
