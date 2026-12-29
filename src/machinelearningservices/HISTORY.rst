.. :changelog:

Release History
===============

Unreleased
++++++++++
* ``az ml job connect-ssh`` and ``az ml compute connect-ssh`` now only connect to ``wss://`` SSH proxy endpoints on the Azure Machine Learning domains of the current cloud (for example ``*.nodes.azureml.ms`` and ``*.instances.azureml.ms`` in the public cloud), because the connection sends your Azure credentials. To connect to the Azure Machine Learning test environments through the public cloud, set the environment variable ``AZUREML_ALLOW_TEST_ENVIRONMENT_URLS=true``.

2.46.0
++++++
* Update the Azure Machine Learning SDK dependency to 1.36.0.

2.45.1
++++++
* Improve SSH connection argument handling and endpoint validation for jobs and compute instances.
* Honor repeatable ``az ml job connect-ssh --ssh-args`` options.

2.39.0
++++++
* Fix a bug compute update which caused Enable SSO property to reset.
* Fix proxy endpoint path

2.38.0
++++++
* Fix a bug compute update which caused Enable SSO property to reset.