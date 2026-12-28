.. :changelog:

Release History
===============

3.0.0b8
+++++++++++++++
Unreleased.

* Fix Draft-07 validation errors for declared inputs and shared-only workload
  fields, preserving required-input and forbidden-property checks.
* Preserve nested values during parameter editing, add structured object controls,
  and allow cleared optional objects to be unset.
* Add support for Draft-07 conditional schema validation in the HTML editor
  using a standard JSON Schema SDK and read separate schema files when
  present, preserving backward compatibility.

3.0.0b7
+++++++++++++++
* Support inline conditional input rules in runbook and execution parameter
  editors: const-based conditions select required inputs and exclude fields
  marked false from controls, validation, and saved parameters.
* Fix removal of workload overrides to preserve non-editable service-set values
  and handle conditionally hidden inputs.
* Show step approval confirmation only after the approval request succeeds.
* Provide the command to reopen the live execution view when monitoring stops.
* Show expandable error details for execution steps, workloads, and attempts.

3.0.0b6
+++++++++++++++
* Add ``az migrate runbook`` command group to author, configure, and run
  Azure Migrate wave runbooks. Supported operations:

  * Runbook lifecycle: generate, view, update, regenerate, delete, and wait.
  * Definition authoring: view/visualize a runbook and edit its steps and
    step groups.
  * Parameter configuration: download, configure, and upload runbook and
    execution parameters.
  * Execution management: start, monitor/visualize, pause, resume, and
    cancel a run, plus per-step approve, retry, and complete.

3.0.0b5
+++++++++++++++
* Change migrate command parameter name.

3.0.0b4
+++++++++++++++
* Fix edge case bugs in az migrate local replication init & new commands.

3.0.0b3
+++++++++++++++
* Fix edge case bugs with az migrate get-discovered-server.

3.0.0b2
+++++++++++++++
* Added replication list, get and start migration commands.

3.0.0b1
+++++++++++++++
* Refactor codebase for improved readability and maintainability.

2.0.0
+++++++++++++++
* New version.

2.0.1b1
+++++++++++++++
* Switch to experimental version.

1.0.0
+++++++++++++++
* Initial release.
