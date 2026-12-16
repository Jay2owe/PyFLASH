# ObjectColocalizationSuite release

Follow the [shared checks](../DEPLOY_CONTRACT.md). Build only this directory with python -m build. Check both distributions with Twine. Install the wheel outside the checkout and run python -m ObjectColocalizationSuite.agent_cli run demo. Confirm replay, refusal to replace an existing directory, and installed context. Publish from the master branch through objectcolocalizationsuite.yml in the pypi environment. Check both file hashes on PyPI before releasing consumers.
