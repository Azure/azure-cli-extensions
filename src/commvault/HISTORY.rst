.. :changelog:

Release History
===============

1.0.0b1
+++++++
* Initial release. Adds the ``az commvault`` command groups for managing Commvault Cloud cloud accounts, plans, storages, protection groups, protected items and role mappings (API version 2026-09-30).
* Every command except ``cloud-account create`` sends the signed-in user's Commvault user-context token in the ``x-ms-liftr-cv-user-context-token`` header, including the requests that poll a long-running operation. Protection group and protected item commands require a user login.